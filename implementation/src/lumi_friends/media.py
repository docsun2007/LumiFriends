"""Optional Windows media state and WASAPI output analysis."""
import asyncio
from collections import deque
import math
import struct
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal

from .windows import WINDOWS

MODES = frozenset(('off','playback_state','loopback_energy_rhythm'))
DEVICE_REFRESH_SECONDS = 10


class Energy:
    def __init__(self):
        self.recent = deque(maxlen=22)
        self.envelope = 0.0
        self.last_onset = float('-inf')

    def read(self, block, now):
        count = len(block) // 2
        if not count:
            return 0.0, False
        samples = struct.unpack('<' + str(count) + 'h', block)
        rms = math.sqrt(sum(sample * sample for sample in samples) / count) / 32768
        baseline = sum(self.recent) / len(self.recent) if self.recent else rms
        onset = rms > max(.018, baseline * 1.65) and now - self.last_onset > .22
        if onset:
            self.last_onset = now
        self.recent.append(rms)
        self.envelope = max(0, self.envelope + (.62 if rms >= self.envelope else .23)
                            * (rms - self.envelope))
        if rms < .003 and self.envelope < .006:
            return 0.0, False
        return min(1., self.envelope * 4), onset


class Media(QObject):
    changed = Signal()
    _state = Signal(int, str, bool, float, bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.status = '音乐联动未启用'
        self.mode = 'off'
        self.title = ''
        self.playing = False
        self.energy = 0.
        self.onset = False
        self.onset_at = -1e9
        self.worker = None
        self.generation = 0
        self.stop = threading.Event()
        self._state.connect(self._update)
        self.retry = QTimer(self)
        self.retry.setInterval(200)
        self.retry.timeout.connect(self._start)

    def configure(self, mode):
        if mode not in MODES:
            self.configure('off')
            self.status = '音乐联动模式无效，请重新选择播放状态或输出节奏模式'
            self.changed.emit()
            return
        if mode == self.mode:
            return
        self.generation += 1
        self.stop.set()
        self.mode = mode
        self.title, self.playing, self.energy, self.onset = '', False, 0., False
        if mode == 'off':
            self.retry.stop()
            self.status = '音乐联动已停止'
        elif not WINDOWS:
            self.status = '此平台未提供 Windows 媒体会话或 WASAPI 回环'
        else:
            self.status = '正在检测播放设备…'
            self.retry.start()
            self._start()
        self.changed.emit()

    def _start(self):
        # A previously queued QTimer timeout must never reopen an audio stream
        # after hiding/disabling the feature.
        if self.mode == 'off' or not WINDOWS:
            self.retry.stop()
            return
        if self.worker and self.worker.is_alive():
            return
        self.retry.stop()
        generation, mode = self.generation, self.mode
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self._run, args=(generation, mode, self.stop),
                                       daemon=True, name='lumi-media')
        self.worker.start()

    def _update(self, generation, title, playing, energy, onset, status):
        if generation != self.generation:
            return
        self.title, self.playing, self.energy, self.onset, self.status = title, playing, energy, onset, status
        if onset:
            self.onset_at = time.monotonic()
        self.changed.emit()

    def _run(self, generation, mode, stop):
        def publish(title, playing, level, onset, status):
            if not stop.is_set():
                self._state.emit(generation, title, playing, level, onset, status)

        async def playback():
            try:
                from winrt.windows.media.control import (
                    GlobalSystemMediaTransportControlsSessionManager as Manager,
                    GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status)
                manager = await Manager.request_async()
            except (ImportError, OSError, RuntimeError):
                return None
            try:
                session = manager.get_current_session()
                if not session:
                    return '', False
                info = session.get_playback_info()
                properties = await session.try_get_media_properties_async()
                title = ' · '.join(x for x in (properties.title, properties.artist) if x) if properties else ''
                return title, bool(info and info.playback_status == Status.PLAYING)
            except (OSError, RuntimeError, AttributeError):
                return None

        def status_only(prefix=''):
            try:
                state = asyncio.run(asyncio.wait_for(playback(), timeout=2))
            except (TimeoutError, OSError, RuntimeError):
                state = None
            if state is None:
                publish('', False, 0., False, prefix + '系统媒体会话不可用')
            else:
                title, playing = state
                status = '跟随播放状态 · 正在播放' if playing else '未检测到正在播放的系统媒体会话'
                publish(title, playing, 0., False, prefix + status)

        if mode == 'playback_state':
            while not stop.is_set():
                status_only()
                stop.wait(1.5)
            return

        while not stop.is_set():
            audio, stream = None, None
            try:
                import pyaudiowpatch as pyaudio
                audio = pyaudio.PyAudio()
                device = audio.get_default_wasapi_loopback()
                channels = min(2, max(1, int(device['maxInputChannels'])))
                sample_rate = int(device['defaultSampleRate'])
                frames = max(256, int(sample_rate / 23))
                energy = Energy()
                last_audio = time.monotonic()

                def audio_frame(data, count, timing, flags):
                    nonlocal last_audio
                    if stop.is_set():
                        return None,pyaudio.paComplete
                    now = time.monotonic()
                    last_audio = now
                    try:
                        level,onset = energy.read(data or b'',now)
                        publish('',level > 0,level,onset,
                                '系统输出 · 实时能量和起音' if level else '系统输出 · 静音')
                    except (ValueError,struct.error):
                        return None,pyaudio.paAbort
                    return None,pyaudio.paContinue

                stream = audio.open(format=pyaudio.paInt16, channels=channels, rate=sample_rate,
                                    input=True, input_device_index=int(device['index']),
                                    frames_per_buffer=frames, stream_callback=audio_frame)
                # PortAudio caches its device list at initialization. Recreate
                # periodically so changing the default output cannot leave the
                # previous endpoint selected for a minute and a half.
                refresh_at = time.monotonic()+DEVICE_REFRESH_SECONDS
                while not stop.wait(.25):
                    now = time.monotonic()
                    if now >= refresh_at or not stream.is_active():
                        break
                    if now-last_audio > 3:
                        publish('',False,0.,False,'系统输出 · 等待声音')
                    if now-last_audio > 10:
                        break
            except (OSError, ValueError, ImportError, RuntimeError, KeyError, AttributeError):
                status_only('输出回环不可用。')
                stop.wait(3)
            finally:
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
                if audio is not None:
                    try:
                        audio.terminate()
                    except OSError:
                        pass
            stop.wait(.1)

    def close(self):
        self.configure('off')
        if self.worker:
            self.worker.join(timeout=3)
