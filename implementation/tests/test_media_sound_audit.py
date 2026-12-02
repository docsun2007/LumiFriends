"""Deterministic media/audio acceptance fixtures; no device or real audio is opened."""
import asyncio
import io
import math
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import struct
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
import wave

from PySide6.QtWidgets import QApplication

from lumi_friends.media import Energy, Media, DEVICE_REFRESH_SECONDS
from lumi_friends.sound import Chime


class LoopStop:
    def __init__(self,maximum,step=None):
        self.maximum,self.step,self.count,self.stopped=maximum,step,0,False
    def is_set(self):
        return self.stopped
    def set(self):
        self.stopped=True
    def wait(self,delay):
        self.count+=1
        if self.step:
            self.step(self.count)
        if self.count>=self.maximum:
            self.stopped=True
        return self.stopped


class MediaSoundAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_energy_tracks_fast_slow_pulses_and_returns_to_silence(self):
        silent=struct.pack('<480h',*([0]*480))
        pulse=struct.pack('<480h',*([13000,-13000]*240))
        def sample(period):
            detector=Energy()
            onsets=[]
            levels=[]
            for n in range(180):
                level,onset=detector.read(pulse if n%period==0 and n else silent,n/23)
                levels.append(level)
                if onset:onsets.append(n)
            for n in range(50):level,onset=detector.read(silent,10+n/23)
            self.assertEqual((level,onset),(0.,False))
            return onsets,levels,detector
        fast,levels,detector=sample(10)
        slow,_,_=sample(46)
        self.assertGreater(len(fast),len(slow)*2)
        self.assertGreater(max(levels),.5)
        self.assertLessEqual(len(detector.recent),22)
        self.assertEqual(Energy().read(b'',0),(0.,False))

    def test_media_switch_disable_and_queued_restart_never_open_audio(self):
        media=Media()
        began=threading.Event()
        def fake_run(generation,mode,stop):
            began.set()
            stop.wait(1)
        media._run=fake_run
        with patch('lumi_friends.media.WINDOWS',True):
            media.configure('playback_state')
            self.assertTrue(began.wait(.5))
            worker=media.worker
            media.configure('off')
            worker.join(1)
            self.assertFalse(worker.is_alive())
            media._start()
            self.assertIs(media.worker,worker)
            self.assertFalse(media.retry.isActive())
            media.configure('invalid-imported-mode')
            self.assertEqual(media.mode,'off')
            self.assertIn('模式无效',media.status)
            self.assertFalse(media.retry.isActive())
        before=(media.status,media.playing,media.energy)
        media._update(media.generation-1,'stale private title',True,1,True,'stale')
        self.assertEqual((media.status,media.playing,media.energy),before)
        media.close()
        media.deleteLater()

    def test_playback_state_play_pause_switch_and_no_session(self):
        states=[('曲目甲','作者甲',True),('曲目甲','作者甲',False),('曲目乙','作者乙',True),None]
        index=[0]
        class Session:
            def get_playback_info(self):
                return SimpleNamespace(playback_status=1 if states[index[0]][2] else 0)
            async def try_get_media_properties_async(self):
                return SimpleNamespace(title=states[index[0]][0],artist=states[index[0]][1])
        class Manager:
            @staticmethod
            async def request_async():return Manager()
            def get_current_session(self):return Session() if states[index[0]] else None
        module=SimpleNamespace(GlobalSystemMediaTransportControlsSessionManager=Manager,
                               GlobalSystemMediaTransportControlsSessionPlaybackStatus=SimpleNamespace(PLAYING=1))
        media=Media()
        outcomes=[]
        media.changed.connect(lambda:outcomes.append((media.title,media.playing,media.energy,media.status)))
        stop=LoopStop(4,lambda count:index.__setitem__(0,min(count,3)))
        with patch.dict(sys.modules,{'winrt.windows.media.control':module}):
            media._run(media.generation,'playback_state',stop)
        self.assertEqual([row[:2] for row in outcomes],[('曲目甲 · 作者甲',True),('曲目甲 · 作者甲',False),('曲目乙 · 作者乙',True),('',False)])
        self.assertTrue(all(row[2]==0 for row in outcomes))
        self.assertIn('跟随播放状态',outcomes[0][3])
        media.deleteLater()

    def test_unavailable_playback_reports_failure_without_fake_sync(self):
        class Manager:
            @staticmethod
            async def request_async():raise OSError('device is unavailable')
        module=SimpleNamespace(GlobalSystemMediaTransportControlsSessionManager=Manager,
                               GlobalSystemMediaTransportControlsSessionPlaybackStatus=SimpleNamespace(PLAYING=1))
        media=Media()
        with patch.dict(sys.modules,{'winrt.windows.media.control':module}):
            media._run(media.generation,'playback_state',LoopStop(1))
        self.assertFalse(media.playing)
        self.assertEqual(media.title,'')
        self.assertIn('不可用',media.status)
        media.deleteLater()

    def test_loopback_uses_output_device_reenumerates_and_releases_every_stream(self):
        media=Media()
        instances=[]
        clock=[0.]
        def monotonic():
            clock[0]+=3
            return clock[0]
        class Stream:
            def __init__(self,callback):self.callback,self.closed=callback,False
            def is_active(self):
                self.callback(b'\x00\x00'*480,480,{},0)
                return True
            def close(self):self.closed=True
        class Audio:
            def __init__(self):
                self.terminated=False
                self.stream=None
                self.index=100+len(instances)
                instances.append(self)
            def get_default_wasapi_loopback(self):
                return dict(maxInputChannels=2,defaultSampleRate=48000,index=self.index,isLoopbackDevice=True)
            def open(self,**kwargs):
                if kwargs['input_device_index']!=self.index:raise AssertionError('wrong device')
                if not kwargs['input'] or kwargs.get('output'):raise AssertionError('wrong direction')
                self.stream=Stream(kwargs['stream_callback'])
                return self.stream
            def terminate(self):self.terminated=True
        audio_module=SimpleNamespace(PyAudio=Audio,paInt16=8,paContinue=0,paComplete=1,paAbort=2)
        with patch.dict(sys.modules,{'pyaudiowpatch':audio_module}),patch('lumi_friends.media.time',SimpleNamespace(monotonic=monotonic)):
            media._run(media.generation,'loopback_energy_rhythm',LoopStop(12))
        self.assertLessEqual(DEVICE_REFRESH_SECONDS,10)
        self.assertGreaterEqual(len(instances),2)
        self.assertTrue(all(instance.terminated and instance.stream.closed for instance in instances))
        self.assertEqual(media.energy,0)
        self.assertFalse(media.playing)
        self.assertIn('静音',media.status)
        media.deleteLater()

    def test_loopback_failure_falls_back_to_explicit_state_mode(self):
        class BrokenAudio:
            def get_default_wasapi_loopback(self):raise OSError('unsupported output')
            def terminate(self):pass
        class Manager:
            @staticmethod
            async def request_async():return Manager()
            def get_current_session(self):
                return SimpleNamespace(get_playback_info=lambda:SimpleNamespace(playback_status=1),
                    try_get_media_properties_async=lambda:asyncio.sleep(0,result=SimpleNamespace(title='fixture',artist='')))
        modules={'pyaudiowpatch':SimpleNamespace(PyAudio=BrokenAudio),
                 'winrt.windows.media.control':SimpleNamespace(GlobalSystemMediaTransportControlsSessionManager=Manager,
                    GlobalSystemMediaTransportControlsSessionPlaybackStatus=SimpleNamespace(PLAYING=1))}
        media=Media()
        with patch.dict(sys.modules,modules):
            media._run(media.generation,'loopback_energy_rhythm',LoopStop(1))
        self.assertTrue(media.playing)
        self.assertEqual(media.energy,0)
        self.assertIn('输出回环不可用',media.status)
        self.assertIn('跟随播放状态',media.status)
        media.deleteLater()

    def test_chime_volume_clamp_mute_and_device_or_file_errors_do_not_escape(self):
        backend=SimpleNamespace(PlaySound=Mock(),SND_FILENAME=1,SND_ASYNC=2,SND_NODEFAULT=4)
        with tempfile.TemporaryDirectory() as temp,patch('lumi_friends.sound.os',SimpleNamespace(name='nt')),patch('lumi_friends.sound.winsound',backend):
            sound=Chime(Path(temp))
            sound.play(10000)
            self.assertEqual(sound.volume,1)
            with wave.open(str(sound.path),'rb') as source:
                self.assertEqual(source.getnframes(),2200)
                samples=struct.unpack('<2200h',source.readframes(2200))
                self.assertLess(max(abs(v) for v in samples),6000)
            sound.play(0)
            self.assertEqual(backend.PlaySound.call_args.args,(None,0))
            sound.play(float('nan'))
            sound.play('invalid')
            backend.PlaySound.side_effect=RuntimeError('no audio device')
            sound.play(.5)
            sound.stop()
            with patch('lumi_friends.sound.wave.open',side_effect=PermissionError('readonly')):
                sound.play(.25)


if __name__=='__main__':unittest.main()
