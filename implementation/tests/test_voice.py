"""Voice contracts with in-memory WAV, mocked recording/HTTP/playback and no credentials."""
import io
import json
from datetime import datetime
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

from PySide6.QtCore import QObject, QByteArray, QTimer, Signal
from PySide6.QtNetwork import QHostAddress, QNetworkRequest, QTcpServer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from lumi_friends.voice import (Voice, VoiceSettingsDialog, VoiceTransport, audio_endpoint,
                                transcription_body, wav_info, scale_pcm, play_wav)


def wav_bytes(seconds=.3):
    result = io.BytesIO()
    with wave.open(result, 'wb') as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(16000)
        target.writeframes(b'\x01\x00' * int(16000 * seconds))
    return result.getvalue()


class FakeTransport:
    def __init__(self):
        self.requests = []
        self.cancelled = 0
        self.closed = False

    def request(self, url, body, content_type, token, complete, *, timeout=90):
        self.requests.append(SimpleNamespace(url=url,body=body,content_type=content_type,
                                             token=token,complete=complete,timeout=timeout))

    def cancel(self):
        self.cancelled += 1

    def close(self):
        self.closed = True


class FakeReply(QObject):
    readyRead = Signal()
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.raw = b''
        self.status = 200
        self.aborted = False

    def readAll(self):
        result, self.raw = self.raw, b''
        return QByteArray(result)

    def bytesAvailable(self):
        return len(self.raw)

    def attribute(self, key):
        return self.status

    def error(self):
        return SimpleNamespace(value=0)

    def abort(self):
        self.aborted = True
        self.finished.emit()


class VoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.settings = {'voice':{'enabled':True,'base_url':'http://127.0.0.1:9999/v1'}}
        self.transport = FakeTransport()
        self.captured = []
        self.played = []
        def capture(stop,ready):
            self.captured.append(True)
            ready()
            stop.wait(1)
            return wav_bytes()
        def player(raw,stop):
            self.played.append(raw)
            stop.wait(.1)
        self.voice = Voice(self.settings,Path(self.directory.name),transport=self.transport,
                           capture=capture,player=player)

    def tearDown(self):
        self.voice.close()
        for worker in self.voice._workers:
            worker.join(2)
        self.app.processEvents()
        self.voice.deleteLater()
        self.directory.cleanup()

    def until(self, condition):
        deadline = time.monotonic() + 2
        while not condition() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(condition())

    def test_url_policy_and_multipart_contains_wav_and_model(self):
        self.assertEqual(audio_endpoint('https://api.example/v3','transcriptions'),
                         'https://api.example/v3/audio/transcriptions')
        self.assertEqual(audio_endpoint('http://[::1]:8000/v1/audio/speech','transcriptions'),
                         'http://[::1]:8000/v1/audio/transcriptions')
        for base in ('http://remote.example/v1','https://user:pass@example/v1',
                     'https://example/v1?key=secret','file:///tmp/audio','https://example/#fragment',
                     'https://bad host/v1','https://example:bad/v1'):
            with self.subTest(base=base),self.assertRaises(ValueError):
                audio_endpoint(base,'speech')
        raw = wav_bytes()
        body,kind = transcription_body(raw,'test-transcription-model')
        self.assertIn(b'filename="recording.wav"',body)
        self.assertIn(b'Content-Type: audio/wav',body)
        self.assertIn(b'test-transcription-model',body)
        self.assertIn(raw,body)
        self.assertTrue(kind.startswith('multipart/form-data; boundary='))
        with self.assertRaises(ValueError):
            transcription_body(raw,'bad\r\nInjected: value')
        with self.assertRaises(ValueError):
            wav_info(b'{"error":"this is not audio"}')
        with self.assertRaises(ValueError):
            wav_info(raw[:-5])
        with self.assertRaises(ValueError):
            transcription_body(wav_bytes(61),'test-transcription-model')

    def test_press_release_transcribes_for_review_and_never_auto_sends(self):
        result = []
        self.voice.transcribed.connect(result.append)
        self.assertTrue(self.voice.start_recording())
        self.assertTrue(self.voice.recording)
        self.assertEqual(self.transport.requests,[])
        self.voice.stop_recording()
        self.until(lambda:len(self.transport.requests)==1)
        request = self.transport.requests[0]
        self.assertTrue(request.url.endswith('/audio/transcriptions'))
        self.assertEqual(request.token,'')
        self.assertEqual(request.timeout,120)
        request.complete(json.dumps({'text':'  请帮我整理今天的计划。  '}).encode(),200,'')
        self.assertEqual(result,['请帮我整理今天的计划。'])
        self.assertFalse(self.voice.busy)
        self.assertIn('检查输入框',self.voice.status)
        self.assertEqual(len(self.transport.requests),1)
        self.assertEqual(list(Path(self.directory.name).rglob('*.wav')),[])

    def test_cancel_recording_and_pending_request_ignore_late_results(self):
        received=[]
        self.voice.transcribed.connect(received.append)
        self.voice.start_recording()
        self.voice.cancel()
        self.until(lambda:all(not worker.is_alive() for worker in self.voice._workers))
        self.app.processEvents()
        self.assertEqual(self.transport.requests,[])
        self.voice.start_recording()
        self.voice.stop_recording()
        self.until(lambda:len(self.transport.requests)==1)
        old = self.transport.requests[-1]
        self.voice.cancel()
        old.complete(b'{"text":"late text"}',200,'')
        self.assertEqual(received,[])
        self.assertFalse(self.voice.busy)

    def test_invalid_configuration_does_not_open_microphone(self):
        self.settings['voice']['enabled']=False
        self.assertFalse(self.voice.start_recording())
        self.settings['voice']['enabled']=True
        self.settings['voice']['base_url']='https://voice.example/v1'
        self.assertFalse(self.voice.start_recording())
        self.assertIn('独立 API Key',self.voice.status)
        self.assertEqual(self.captured,[])
        self.assertEqual(self.transport.requests,[])
        self.assertEqual(self.voice.credential.file,Path(self.directory.name)/'voice'/'ai.dpapi')

    def test_invalid_configuration_stops_existing_capture(self):
        self.voice.start_recording()
        stop = self.voice._stop
        self.settings['voice']['enabled'] = False
        self.assertFalse(self.voice.speak('this request cannot start'))
        self.assertTrue(stop.is_set())
        self.until(lambda:all(not worker.is_alive() for worker in self.voice._workers))
        self.app.processEvents()
        self.assertFalse(self.voice.busy)
        self.assertEqual(self.transport.requests,[])

    def test_cancelling_does_not_open_second_mic_before_first_worker_exits(self):
        release = threading.Event()
        def slow_close(stop,ready):
            ready()
            stop.wait(1)
            release.wait(1)
            return wav_bytes()
        self.voice._capture = slow_close
        self.voice.start_recording()
        self.voice.cancel()
        self.assertFalse(self.voice.start_recording())
        self.assertIn('上一段录音',self.voice.status)
        self.assertEqual(len(self.voice._workers),1)
        release.set()
        self.until(lambda:all(not worker.is_alive() for worker in self.voice._workers))

    def test_credential_origin_blocks_sending_old_key_after_service_change(self):
        self.settings['voice']['base_url'] = 'https://first.example/v1'
        self.voice.save_key('TEST-ONLY-FIRST',False)
        self.assertTrue(self.voice.speak('你好'))
        self.assertEqual(self.transport.requests[-1].token,'TEST-ONLY-FIRST')
        self.voice.cancel()
        self.settings['voice']['base_url'] = 'https://second.example/v1'
        self.assertFalse(self.voice.speak('this must not leak the old key'))
        self.assertEqual(len(self.transport.requests),1)
        self.assertIn('重新保存',self.voice.status)
        self.voice.save_key('TEST-ONLY-SECOND',False)
        self.assertTrue(self.voice.speak('你好'))
        self.assertEqual(self.transport.requests[-1].token,'TEST-ONLY-SECOND')
        self.settings['voice']['base_url'] = 'http://127.0.0.1:9999/v1'
        self.assertTrue(self.voice.speak('本机模型'))
        self.assertEqual(self.transport.requests[-1].token,'')

    def test_speech_uses_role_voice_optional_auto_read_and_cancellable_playback(self):
        self.assertFalse(self.voice.read_reply('你好','lumi'))
        self.settings['voice']['auto_read']=True
        self.assertTrue(self.voice.read_reply('安静地陪你一会儿。','lumi'))
        request = self.transport.requests[-1]
        body = json.loads(request.body)
        self.assertEqual(body['voice'],'shimmer')
        self.assertEqual(body['response_format'],'wav')
        self.assertEqual(body['input'],'安静地陪你一会儿。')
        request.complete(wav_bytes(),200,'')
        self.until(lambda:bool(self.played))
        self.voice.cancel()
        self.until(lambda:all(not worker.is_alive() for worker in self.voice._workers))
        self.assertFalse(self.voice.busy)
        self.assertEqual(self.voice.status,'语音已停止')
        self.voice.speak('a'*4500,'dragon')
        self.assertEqual(len(json.loads(self.transport.requests[-1].body)['input']),4000)
        self.assertEqual(json.loads(self.transport.requests[-1].body)['voice'],'echo')
        self.assertIn('前 4000',self.voice.status)
        self.transport.requests[-1].complete(b'not wav',200,'')
        self.assertFalse(self.voice.busy)
        self.assertIn('WAV',self.voice.status)

    def test_remote_errors_do_not_expose_raw_provider_body(self):
        self.voice.speak('你好')
        self.transport.requests[-1].complete(b'{"secret":"private-provider-debug"}',401,'语音服务返回 HTTP 401')
        self.assertEqual(self.voice.status,'语音服务返回 HTTP 401')
        self.assertNotIn('private-provider',self.voice.status)

    def test_transport_forbids_redirect_and_aborts_without_callback(self):
        reply = FakeReply()
        captured=[]
        from PySide6.QtNetwork import QSslConfiguration
        network=SimpleNamespace(post=lambda request,body:(captured.append((request,bytes(body))) or reply))
        with patch('lumi_friends.voice.Http',return_value=SimpleNamespace(
                network=network,ssl=QSslConfiguration.defaultConfiguration(),close=lambda:None)):
            transport=VoiceTransport()
        result=[]
        transport.request('https://voice.example/v1/audio/speech',b'{}','application/json','TEST-ONLY',
                          lambda *args:result.append(args))
        request,body=captured[0]
        self.assertEqual(request.attribute(QNetworkRequest.Attribute.RedirectPolicyAttribute),
                         QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        self.assertEqual(bytes(request.rawHeader('Authorization')),b'Bearer TEST-ONLY')
        reply.status=302
        reply.finished.emit()
        self.assertIn('未转发密钥',result[-1][2])
        reply2=FakeReply()
        network.post=lambda request,body:reply2
        transport.request('https://voice.example/v1/audio/speech',b'{}','application/json','TEST-ONLY',
                          lambda *args:result.append(args))
        transport.cancel()
        self.assertTrue(reply2.aborted)
        self.assertEqual(len(result),1)
        transport.close()
        transport.deleteLater()

    def test_real_qt_local_fixture_http_errors_redirect_timeout_keep_ui_responsive(self):
        server=QTcpServer()
        self.assertTrue(server.listen(QHostAddress.SpecialAddress.LocalHost,0))
        base=f'http://127.0.0.1:{server.serverPort()}'
        paths=[]
        def accepted():
            socket=server.nextPendingConnection()
            buffer=bytearray()
            responded=[False]
            socket.disconnected.connect(socket.deleteLater)
            def read():
                buffer.extend(bytes(socket.readAll()))
                if responded[0] or b'\r\n\r\n' not in buffer:return
                responded[0]=True
                path=bytes(buffer).split(b' ',2)[1].decode()
                paths.append(path)
                def respond():
                    if path=='/redirect':
                        packet=f'HTTP/1.1 302 Found\r\nLocation: {base}/must-not-receive-key\r\nContent-Length: 0\r\nConnection: close\r\n\r\n'.encode()
                    else:
                        packet=b'HTTP/1.1 429 Too Many Requests\r\nContent-Length: 18\r\nConnection: close\r\n\r\nprivate-debug-body'
                    socket.write(packet)
                    socket.disconnectFromHost()
                if path=='/slow':QTimer.singleShot(200,socket,respond)
                else:respond()
            socket.readyRead.connect(read)
        server.newConnection.connect(accepted)
        transport=VoiceTransport()
        heartbeat=QTimer()
        heartbeat.setInterval(5)
        beats=[]
        heartbeat.timeout.connect(lambda:beats.append(True))
        heartbeat.start()
        try:
            for path,timeout,expected in (('/error',1,'HTTP 429'),('/redirect',1,'未转发密钥'),('/slow',.08,'超时')):
                result=[]
                transport.request(base+path,b'{}','application/json','TEST-ONLY',lambda *args:result.append(args),timeout=timeout)
                self.until(lambda:bool(result))
                self.assertIn(expected,result[0][2])
                self.assertNotIn('private-debug',result[0][2])
            self.assertNotIn('/must-not-receive-key',paths)
            self.assertGreaterEqual(len(beats),5)
        finally:
            heartbeat.stop()
            transport.close()
            server.close()
            transport.deleteLater()
            server.deleteLater()

    def test_settings_key_is_separate_and_dialog_closure_cancels(self):
        saved=[]
        controller=SimpleNamespace(voice=self.voice,s=self.settings,
                                   store=SimpleNamespace(save=lambda:saved.append(True)))
        dialog=VoiceSettingsDialog(controller)
        dialog.key.setText('TEST-ONLY-VOICE-TOKEN')
        dialog.persist.setChecked(False)
        dialog.save_key()
        self.assertEqual(self.voice.credential.session,'TEST-ONLY-VOICE-TOKEN')
        self.assertEqual(dialog.key.text(),'')
        self.assertNotIn('TEST-ONLY',json.dumps(self.settings))
        dialog.auto_read.setChecked(True)
        dialog.save_settings()
        self.assertTrue(self.settings['voice']['auto_read'])
        self.assertTrue(saved)
        dialog.show()
        self.voice.speak('试听')
        dialog.close()
        self.assertFalse(self.voice.busy)
        dialog.delete_key()
        self.assertEqual(self.voice.credential.session,'')
        dialog.deleteLater()

    def test_invalid_previous_url_can_be_repaired_without_leaking_key(self):
        self.settings['voice']['base_url']='old broken url'
        self.voice.credential.session='TEST-ONLY-OLD'
        controller=SimpleNamespace(voice=self.voice,s=self.settings,
                                   store=SimpleNamespace(save=lambda:None))
        dialog=VoiceSettingsDialog(controller)
        dialog.base.setText('http://127.0.0.1:9999/v1')
        self.assertTrue(dialog.apply())
        self.assertEqual(self.settings['voice']['base_url'],'http://127.0.0.1:9999/v1')
        self.assertEqual(self.voice.credential.session,'')
        dialog.deleteLater()

    def test_shared_volume_and_quiet_prevent_paid_tts_when_muted(self):
        self.settings['sound_volume']=25
        self.assertEqual(self.voice._output_volume(),.25)
        self.settings['sound_volume']=0
        self.assertFalse(self.voice.speak('muted'))
        self.assertEqual(self.transport.requests,[])
        self.settings['sound_volume']=100
        self.settings['quiet']=True
        self.assertFalse(self.voice.speak('quiet'))
        self.assertEqual(self.transport.requests,[])
        self.settings['quiet']=False
        self.settings['sound_volume']=float('nan')
        self.assertEqual(self.voice._output_volume(),0.)
        self.settings['sound_volume']=1000
        self.assertEqual(self.voice._output_volume(),1.)
        self.settings['reminders']={'dnd_enabled':True,'dnd_schedule':{'start':'22:00','end':'08:00'}}
        with patch('lumi_friends.voice.local_time',return_value=datetime(2026,12,2,23,0)):
            self.assertFalse(self.voice.speak('quiet hours'))
            self.assertEqual(self.transport.requests,[])
        with patch('lumi_friends.voice.local_time',return_value=datetime(2026,12,3,8,0)):
            self.assertEqual(self.voice._output_volume(),1.)

    def test_pcm_volume_all_widths_and_live_playback_mute(self):
        for width in (1,2,3,4):
            if width==1:
                raw=bytes([0,128,254])
                expected=bytes([64,128,191])
            else:
                raw=b''.join(value.to_bytes(width,'little',signed=True) for value in (-100,0,100))
                expected=b''.join(value.to_bytes(width,'little',signed=True) for value in (-50,0,50))
            self.assertEqual(scale_pcm(raw,width,.5),expected)
        writes=[]
        closed=[]
        class Stream:
            def write(self,data):writes.append(data)
            def stop_stream(self):closed.append('stopped')
            def close(self):closed.append('closed')
        class Audio:
            def get_format_from_width(self,width):return width
            def open(self,**kwargs):return Stream()
            def terminate(self):closed.append('terminated')
        gains=iter([.5,0.])
        with patch('lumi_friends.voice.WINDOWS',True),patch.dict('sys.modules',{'pyaudiowpatch':SimpleNamespace(PyAudio=Audio)}):
            play_wav(wav_bytes(),threading.Event(),lambda:next(gains))
        self.assertEqual(len(writes),1)
        self.assertEqual(closed,['stopped','closed','terminated'])


if __name__ == '__main__':
    unittest.main()
