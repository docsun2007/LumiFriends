"""Opt-in microphone transcription and reply playback through compatible audio APIs.

Microphone bytes stay in memory and are uploaded only after an explicit recording.
Transcription is returned for review, never submitted to Chat by this module.
"""
from copy import deepcopy
from array import array
import io
import json
import math
from pathlib import Path
import threading
import time
import sys
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4
import wave

from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Qt, Signal
from PySide6.QtNetwork import QNetworkRequest
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .data import atomic_json, local_time, quiet_hours
from .weather import Http
from .windows import Credential, WINDOWS

MAX_SECONDS = 60
MAX_AUDIO_BYTES = 24 * 1024 * 1024
MAX_RESPONSE_BYTES = 32 * 1024 * 1024
DEFAULTS = dict(enabled=False, auto_read=False, base_url='https://api.openai.com/v1',
                stt_model='whisper-1', tts_model='tts-1',
                voices=dict(penguin='nova', otter='alloy', dragon='echo', lumi='shimmer'))
ROLE_NAMES = dict(penguin='Nori', otter='Milo', dragon='Sora', lumi='Lumi')


def voice_settings(settings):
    current = settings.setdefault('voice', {})
    for key, value in DEFAULTS.items():
        current.setdefault(key, deepcopy(value))
    for character, voice in DEFAULTS['voices'].items():
        current['voices'].setdefault(character, voice)
    return current


def audio_endpoint(base, kind):
    if kind not in ('transcriptions', 'speech'):
        raise ValueError('不支持的语音接口')
    try:
        parts = urlsplit(base.strip())
        _ = parts.port
    except (ValueError, AttributeError):
        raise ValueError('请填写有效的语音服务 API 基础地址') from None
    if (parts.scheme not in ('http', 'https') or not parts.hostname or parts.username
            or parts.password or parts.query or parts.fragment
            or any(c.isspace() for c in base)):
        raise ValueError('请填写有效的语音服务 API 基础地址')
    if parts.scheme == 'http' and parts.hostname not in ('localhost', '127.0.0.1', '::1'):
        raise ValueError('语音远程服务需要 HTTPS，本机服务可使用 HTTP')
    path = parts.path.rstrip('/') or '/v1'
    for suffix in ('/audio/transcriptions', '/audio/speech'):
        if path.endswith(suffix):
            path = path[:-len(suffix)]
            break
    return urlunsplit(parts._replace(path=path + '/audio/' + kind))


def model_id(value, description):
    if not isinstance(value, str) or not value.strip() or len(value) > 256 or any(c in value for c in '\r\n\x00'):
        raise ValueError(f'请填写有效的{description}')
    return value.strip()


def wav_info(raw):
    if not isinstance(raw, bytes) or not 44 <= len(raw) <= MAX_RESPONSE_BYTES:
        raise ValueError('语音服务未返回可播放的 WAV 音频')
    try:
        with wave.open(io.BytesIO(raw), 'rb') as source:
            channels, width, rate, frames = (source.getnchannels(), source.getsampwidth(),
                                            source.getframerate(), source.getnframes())
            if (channels not in (1, 2) or width not in (1, 2, 3, 4) or not 8000 <= rate <= 192000
                    or not frames or frames * channels * width > MAX_RESPONSE_BYTES
                    or frames / rate > 600 or source.getcomptype() != 'NONE'):
                raise ValueError('WAV 音频格式不受支持')
            if len(source.readframes(frames)) != frames * channels * width:
                raise ValueError('WAV 音频不完整')
            return channels, width, rate, frames
    except (wave.Error, EOFError, OSError):
        raise ValueError('语音服务未返回可播放的 WAV 音频') from None


def transcription_body(raw, model):
    if len(raw) > MAX_AUDIO_BYTES:
        raise ValueError('录音超过大小限制，请缩短录音')
    _, _, rate, frames = wav_info(raw)
    if frames / rate > MAX_SECONDS + .05:
        raise ValueError('录音超过 60 秒限制，请缩短录音')
    model = model_id(model, '转写模型 ID')
    boundary = 'LumiVoice' + uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n{model}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="response_format"\r\n\r\njson\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="recording.wav"\r\n'
            'Content-Type: audio/wav\r\n\r\n').encode() + raw + f'\r\n--{boundary}--\r\n'.encode()
    return body, 'multipart/form-data; boundary=' + boundary


def capture_microphone(stop, ready):
    """Run in a worker; only the default microphone, never WASAPI loopback."""
    if not WINDOWS:
        raise OSError('麦克风录音需要 Windows 和可用的输入设备')
    import pyaudiowpatch as pyaudio
    audio, stream = pyaudio.PyAudio(), None
    frames = []
    try:
        device = audio.get_default_input_device_info()
        channels = min(2, int(device.get('maxInputChannels', 0)))
        rate = int(device.get('defaultSampleRate', 16000))
        if channels < 1 or not 8000 <= rate <= 96000:
            raise OSError('默认麦克风不支持当前录音格式')
        frame_size = max(256, int(rate / 25))
        max_frames = min(int(rate * MAX_SECONDS), MAX_AUDIO_BYTES // (channels * 2))
        captured = 0
        finished = threading.Event()
        def incoming(data, count, timing, flags):
            nonlocal captured
            if stop.is_set():
                finished.set()
                return None, pyaudio.paComplete
            take = min(count, max_frames - captured)
            if data and take > 0:
                frames.append(data[:take * channels * 2])
                captured += take
            if captured >= max_frames:
                finished.set()
                return None, pyaudio.paComplete
            return None, pyaudio.paContinue
        stream = audio.open(format=pyaudio.paInt16, channels=channels, rate=rate,
                            input=True, input_device_index=int(device['index']),
                            frames_per_buffer=frame_size, stream_callback=incoming)
        ready()
        deadline = time.monotonic() + MAX_SECONDS
        while not stop.wait(.04) and not finished.is_set():
            if time.monotonic() >= deadline or not stream.is_active():
                break
        stream.stop_stream()
        if captured < rate / 5:
            raise ValueError('录音太短，请按住麦克风按钮说话后再松开')
        output = io.BytesIO()
        with wave.open(output, 'wb') as target:
            target.setnchannels(channels)
            target.setsampwidth(2)
            target.setframerate(rate)
            target.writeframes(b''.join(frames))
        return output.getvalue()
    finally:
        if stream is not None:
            try:
                stream.close()
            except (OSError, RuntimeError):
                pass
        audio.terminate()


def scale_pcm(raw, width, gain):
    """Scale bounded integer PCM without changing its sample rate or duration."""
    if gain >= 1:
        return raw
    if width == 1:
        return bytes(round((sample-128)*gain)+128 for sample in raw)
    if width in (2,4):
        values = array('h' if width == 2 else 'i')
        values.frombytes(raw)
        if sys.byteorder != 'little':
            values.byteswap()
        values = array(values.typecode,(round(sample*gain) for sample in values))
        if sys.byteorder != 'little':
            values.byteswap()
        return values.tobytes()
    return b''.join(round(int.from_bytes(raw[i:i+3],'little',signed=True)*gain).to_bytes(3,'little',signed=True)
                    for i in range(0,len(raw),3))


def play_wav(raw, stop, volume=1.):
    """Playback in a worker, cancellable between short audio blocks."""
    if not WINDOWS:
        raise OSError('语音播放需要 Windows 和可用的输出设备')
    import pyaudiowpatch as pyaudio
    channels, width, rate, _ = wav_info(raw)
    audio, stream = pyaudio.PyAudio(), None
    try:
        stream = audio.open(format=audio.get_format_from_width(width), channels=channels,
                            rate=rate, output=True, frames_per_buffer=max(256, rate // 25))
        with wave.open(io.BytesIO(raw), 'rb') as source:
            while not stop.is_set():
                block = source.readframes(max(256, rate // 25))
                if not block:
                    break
                gain = volume() if callable(volume) else volume
                if gain <= 0:
                    break
                stream.write(scale_pcm(block,width,max(0.,min(1.,gain))))
    finally:
        if stream is not None:
            try:
                stream.stop_stream()
                stream.close()
            except (OSError, RuntimeError):
                pass
        audio.terminate()


class VoiceTransport(QObject):
    """Raw Qt POST transport: TLS checking, bounded bodies, no redirects."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.http = Http(self)
        self.reply = None

    def request(self, url, body, content_type, token, complete, *, timeout=90):
        self.cancel()
        request = QNetworkRequest(QUrl(url))
        request.setSslConfiguration(self.http.ssl)
        request.setTransferTimeout(int(timeout * 1000))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, content_type)
        request.setRawHeader(b'Accept', b'application/json, audio/wav')
        request.setRawHeader(b'User-Agent', b'LumiFriends/voice')
        if token:
            request.setRawHeader(b'Authorization', ('Bearer ' + token).encode())
        reply = self.http.network.post(request, QByteArray(body))
        self.reply = reply
        timer = QTimer(reply)
        timer.setSingleShot(True)
        data = bytearray()
        issue = ''
        def read():
            nonlocal issue
            if reply.bytesAvailable() <= 0:
                return
            raw = bytes(reply.readAll())
            if len(data) + len(raw) > MAX_RESPONSE_BYTES:
                issue = '语音服务响应超过大小限制'
                reply.abort()
            else:
                data.extend(raw)
        def expired():
            nonlocal issue
            issue = '语音请求超时'
            reply.abort()
        def finished():
            try:
                if self.reply is not reply:
                    return
                read()
                self.reply = None
                timer.stop()
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
                error = issue
                if not error and 300 <= status < 400:
                    error = '语音服务返回重定向，请填写最终 API 地址；未转发密钥'
                elif not error and status and not 200 <= status < 300:
                    error = f'语音服务返回 HTTP {status}'
                elif not error and reply.error().value:
                    error = '语音服务连接失败，请检查网络、证书和服务状态'
                complete(bytes(data), status, error)
            finally:
                reply.deleteLater()
        reply.readyRead.connect(read)
        reply.finished.connect(finished)
        timer.timeout.connect(expired)
        timer.start(int(timeout * 1000))
        return reply

    def cancel(self):
        reply, self.reply = self.reply, None
        if reply is not None:
            reply.abort()

    def close(self):
        self.cancel()
        self.http.close()


class Voice(QObject):
    transcribed = Signal(str)
    status_changed = Signal(str)
    changed = Signal()
    _captured = Signal(int, bytes, str)
    _capture_ready = Signal(int)
    _played = Signal(int, str)

    def __init__(self, settings, directory, parent=None, *, transport=None, capture=None, player=None):
        super().__init__(parent)
        self.settings = settings
        voice_settings(settings)
        private = Path(directory) / 'voice'
        private.mkdir(parents=True, exist_ok=True)
        self.credential = Credential(private)
        self._origin_file = private / 'key-origin.json'
        self._credential_origin = ''
        if self._origin_file.exists():
            try:
                value = json.loads(self._origin_file.read_text(encoding='utf-8'))
                if isinstance(value, str):
                    self._credential_origin = value
            except (OSError, ValueError):
                pass
        self.transport = transport if transport is not None else VoiceTransport(self)
        self._capture = capture or capture_microphone
        self._player = player or (lambda raw,stop:play_wav(raw,stop,self._output_volume))
        self._generation = 0
        self._stop = threading.Event()
        self._workers = []
        self._capture_worker = None
        self._phase = 'idle'
        self.status = '语音未启用' if not self.config['enabled'] else '按住麦克风说话，松开后转写'
        self._captured.connect(self._recorded)
        self._capture_ready.connect(self._ready)
        self._played.connect(self._play_finished)

    @property
    def config(self):
        return voice_settings(self.settings)

    @property
    def recording(self):
        return self._phase == 'recording'

    @property
    def busy(self):
        return self._phase != 'idle'

    def _state(self, phase, status):
        self._phase, self.status = phase, status
        self.status_changed.emit(status)
        self.changed.emit()

    def _output_volume(self):
        if self.settings.get('quiet'):
            return 0.
        reminders = self.settings.get('reminders',{})
        if reminders.get('dnd_enabled'):
            schedule = reminders.get('dnd_schedule',{})
            try:
                if quiet_hours(local_time(self.settings),schedule.get('start','22:00'),schedule.get('end','08:00')):
                    return 0.
            except (KeyError,TypeError,ValueError):
                return 0.
        try:
            volume = float(self.settings.get('sound_volume',100))/100
            return max(0.,min(1.,volume)) if math.isfinite(volume) else 0.
        except (TypeError,ValueError):
            return 0.

    def _origin(self, base):
        parts = urlsplit(audio_endpoint(base, 'speech'))
        return f'{parts.scheme}://{parts.hostname}:{parts.port or (443 if parts.scheme == "https" else 80)}'

    def save_key(self, token, persistent):
        if not isinstance(token, str) or not token.strip() or len(token) > 8192 or any(c in token for c in '\r\n\x00'):
            raise ValueError('请填写完整的语音 API Key')
        origin = self._origin(self.config['base_url'])
        self.cancel(quiet=True)
        if not persistent:
            self.credential.delete()
            self._origin_file.unlink(missing_ok=True)
        self.credential.set(token.strip(), persistent)
        self._credential_origin = origin
        if persistent:
            atomic_json(self._origin_file, origin)

    def delete_key(self):
        self.cancel(quiet=True)
        self.credential.delete()
        self._origin_file.unlink(missing_ok=True)
        self._credential_origin = ''

    def _connection(self, kind):
        if not self.config['enabled']:
            raise ValueError('请先在语音设置中启用语音并配置服务')
        url = audio_endpoint(self.config['base_url'], kind)
        model = model_id(self.config['stt_model' if kind == 'transcriptions' else 'tts_model'],
                         '转写模型 ID' if kind == 'transcriptions' else '朗读模型 ID')
        local = urlsplit(url).hostname in ('localhost', '127.0.0.1', '::1')
        if not local and not self.credential.session:
            raise ValueError('请先保存此语音服务的独立 API Key')
        same_origin = self._credential_origin == self._origin(self.config['base_url'])
        if not local and not same_origin:
            raise ValueError('语音服务地址已变化，请重新保存对应服务的独立 API Key')
        return url, model, self.credential.session if same_origin else ''

    def _worker(self, operation):
        self._workers = [worker for worker in self._workers if worker.is_alive()]
        worker = threading.Thread(target=operation, daemon=True, name='lumi-voice')
        self._workers.append(worker)
        worker.start()
        return worker

    def start_recording(self):
        try:
            self._connection('transcriptions')
        except ValueError as error:
            self.cancel(quiet=True)
            self._state('idle', str(error))
            return False
        if self.recording:
            return False
        if self._capture_worker is not None and self._capture_worker.is_alive():
            self.cancel(quiet=True)
            self._state('idle', '上一段录音正在结束，请稍后重新按住录音')
            return False
        self.cancel(quiet=True)
        generation = self._generation
        self._stop = threading.Event()
        stop = self._stop
        self._state('recording', '正在打开麦克风…最多录制 60 秒')
        def work():
            try:
                raw = self._capture(stop, lambda:self._capture_ready.emit(generation))
                self._captured.emit(generation, raw, '')
            except Exception as error:
                message = str(error) if isinstance(error, ValueError) else '无法录音，请检查麦克风权限、默认输入设备和音频驱动'
                self._captured.emit(generation, b'', message)
        self._capture_worker = self._worker(work)
        return True

    def _ready(self, generation):
        if generation == self._generation and self.recording:
            self._state('recording', '正在录音 · 松开后转写，最多 60 秒；录音会发送给语音服务')

    def stop_recording(self):
        if self.recording:
            self._stop.set()
            self._state('transcribing', '录音结束，正在准备转写…')

    def _recorded(self, generation, raw, error):
        if generation != self._generation:
            return
        if error:
            self._state('idle', error)
            return
        try:
            url, model, token = self._connection('transcriptions')
            body, content_type = transcription_body(raw, model)
        except ValueError as problem:
            self._state('idle', str(problem))
            return
        self._state('transcribing', '正在转写…识别文字会先放入输入框供你检查')
        def completed(data, status, issue):
            if generation != self._generation:
                return
            if issue:
                self._state('idle', issue)
                return
            try:
                result = json.loads(data)
                text = result.get('text')
                if not isinstance(text, str) or not text.strip() or len(text) > 12000:
                    raise ValueError
            except (ValueError, TypeError, AttributeError):
                self._state('idle', '语音服务未返回有效文字，请检查转写模型和兼容接口')
                return
            self._state('idle', '转写完成，请检查输入框里的文字，再决定是否发送')
            self.transcribed.emit(text.strip())
        self.transport.request(url, body, content_type, token, completed, timeout=120)

    def speak(self, text, character='penguin'):
        if not isinstance(text, str) or not text.strip():
            return False
        if self._output_volume() <= 0:
            self.cancel(quiet=True)
            self._state('idle', '安静模式、勿扰时段或音量为 0，已停止朗读')
            return False
        try:
            url, model, token = self._connection('speech')
            voice = model_id(self.config['voices'].get(character, 'alloy'), '音色 ID')
        except ValueError as error:
            self.cancel(quiet=True)
            self._state('idle', str(error))
            return False
        self.cancel(quiet=True)
        generation = self._generation
        self._stop = threading.Event()
        stop = self._stop
        body = json.dumps(dict(model=model, input=text.strip()[:4000], voice=voice,
                               response_format='wav'), ensure_ascii=False).encode()
        self._state('synthesizing', '正在生成朗读…' + ('仅朗读前 4000 字' if len(text.strip()) > 4000 else ''))
        def completed(data, status, issue):
            if generation != self._generation:
                return
            if issue:
                self._state('idle', issue)
                return
            try:
                wav_info(data)
            except ValueError as problem:
                self._state('idle', str(problem))
                return
            self._state('playing', '正在朗读 · 可随时停止')
            def play():
                try:
                    self._player(data, stop)
                    self._played.emit(generation, '')
                except Exception:
                    self._played.emit(generation, '无法播放语音，请检查默认输出设备和音频驱动')
            self._worker(play)
        self.transport.request(url, body, 'application/json', token, completed, timeout=90)
        return True

    def read_reply(self, text, character='penguin'):
        if self.config['enabled'] and self.config['auto_read'] and not self.recording and not self._phase == 'transcribing':
            return self.speak(text, character)
        return False

    def _play_finished(self, generation, error):
        if generation == self._generation:
            self._state('idle', error or '朗读结束')

    def cancel(self, quiet=False):
        self._generation += 1
        self._stop.set()
        self.transport.cancel()
        self._state('idle', '语音已停止' if not quiet else self.status)

    def close(self):
        self.cancel()
        self.transport.close()


class VoiceSettingsDialog(QDialog):
    """Independent audio API configuration; inherits the application's fonts."""
    def __init__(self, c):
        super().__init__(getattr(c, 'center', None))
        self.c, self.voice = c, c.voice
        self.setWindowTitle('语音设置 · Lumi & Friends')
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.resize(570, 620)
        outer = QVBoxLayout(self)
        content = QWidget()
        layout = QVBoxLayout(content)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        intro = QLabel('按住说话，松开转成文字；检查后再发送。录音最多 60 秒。\n'
                       '语音使用独立的兼容服务配置：录音上传用于转写，回复文字上传用于朗读。')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        layout.addLayout(form)
        settings = self.voice.config
        self.enabled = QCheckBox('启用语音输入和朗读')
        self.enabled.setChecked(settings['enabled'])
        form.addRow(self.enabled)
        self.auto_read = QCheckBox('自动朗读 AI 回复（可能产生服务费用）')
        self.auto_read.setChecked(settings['auto_read'])
        form.addRow(self.auto_read)
        self.base = QLineEdit(settings['base_url'])
        self.stt = QLineEdit(settings['stt_model'])
        self.tts = QLineEdit(settings['tts_model'])
        form.addRow('语音 API 基础地址', self.base)
        form.addRow('转写模型 ID', self.stt)
        form.addRow('朗读模型 ID', self.tts)
        self.voices = {}
        for character, name in ROLE_NAMES.items():
            entry = QLineEdit(settings['voices'][character])
            self.voices[character] = entry
            form.addRow(name + ' 音色 ID', entry)
        hint = QLabel('服务需兼容 /audio/transcriptions 和 /audio/speech，并支持 WAV。\n'
                      '默认模型与音色为 OpenAI 兼容示例，其他服务请填写其实际支持的值。\n'
                      '朗读音量与「设置 → 提醒 → 音量」共用；安静和勿扰时段不朗读。')
        hint.setWordWrap(True)
        form.addRow(hint)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText('语音服务独立 Key；不会复用聊天密钥')
        form.addRow('新密钥', self.key)
        self.persist = QCheckBox('使用 Windows 当前用户加密保存')
        self.persist.setChecked(WINDOWS)
        self.persist.setEnabled(WINDOWS)
        form.addRow(self.persist)
        keys = QHBoxLayout()
        save_key = QPushButton('保存语音密钥')
        delete_key = QPushButton('删除语音密钥')
        save_key.clicked.connect(self.save_key)
        delete_key.clicked.connect(self.delete_key)
        keys.addWidget(save_key)
        keys.addWidget(delete_key)
        form.addRow(keys)
        actions = QHBoxLayout()
        self.record = QPushButton('按住试录音')
        self.record.pressed.connect(self.record_start)
        self.record.released.connect(self.voice.stop_recording)
        self.listen = QPushButton('试听当前角色')
        self.listen.clicked.connect(self.listen_test)
        cancel = QPushButton('停止语音')
        cancel.clicked.connect(lambda:self.voice.cancel())
        actions.addWidget(self.record)
        actions.addWidget(self.listen)
        actions.addWidget(cancel)
        layout.addLayout(actions)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(80)
        self.preview.setPlaceholderText('试录音的识别结果；不会自动发送聊天')
        layout.addWidget(self.preview)
        self.status = QLabel(self.voice.status)
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        self.voice.status_changed.connect(self.status.setText)
        self.voice.transcribed.connect(self.preview.setPlainText)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText('保存设置')
        buttons.button(QDialogButtonBox.StandardButton.Close).setText('关闭')
        buttons.button(QDialogButtonBox.StandardButton.Save).clicked.connect(self.save_settings)
        buttons.rejected.connect(self.close)
        outer.addWidget(buttons)
        screen = self.screen()
        if screen is not None:
            available = screen.availableGeometry()
            self.resize(min(570, available.width()-30), min(620, available.height()-60))

    def apply(self):
        values = dict(enabled=self.enabled.isChecked(), auto_read=self.auto_read.isChecked(),
                      base_url=self.base.text().strip(), stt_model=self.stt.text().strip(),
                      tts_model=self.tts.text().strip(), voices={k:v.text().strip() for k,v in self.voices.items()})
        try:
            audio_endpoint(values['base_url'], 'transcriptions')
            model_id(values['stt_model'], '转写模型 ID')
            model_id(values['tts_model'], '朗读模型 ID')
            for value in values['voices'].values():
                model_id(value, '音色 ID')
        except ValueError as problem:
            self.status.setText(str(problem))
            return False
        if values != self.voice.config:
            try:
                previous_origin = self.voice._origin(self.voice.config['base_url'])
            except ValueError:
                previous_origin = None
            if self.voice._origin(values['base_url']) != previous_origin:
                self.voice.delete_key()
            else:
                self.voice.cancel(quiet=True)
        self.c.s['voice'] = values
        self.c.store.save()
        return True

    def save_settings(self):
        if self.apply():
            self.status.setText('语音设置已保存；新密钥需要单独点击保存')

    def save_key(self):
        token = self.key.text().strip()
        if not token or any(c in token for c in '\r\n\x00'):
            self.status.setText('请填写完整的语音 API Key')
            return
        if not self.apply():
            return
        try:
            self.voice.save_key(token, self.persist.isChecked())
        except (OSError, ValueError):
            self.status.setText('语音密钥保存失败，请检查 Windows 用户加密权限')
            return
        self.key.clear()
        self.status.setText('语音密钥已加密保存' if self.persist.isChecked() else '语音密钥仅用于当前进程')

    def delete_key(self):
        try:
            self.voice.delete_key()
        except OSError:
            self.status.setText('无法删除已保存的语音密钥，请检查用户数据目录权限')
            return
        self.key.clear()
        self.status.setText('语音密钥已删除')

    def record_start(self):
        if self.apply():
            self.voice.start_recording()

    def listen_test(self):
        if self.apply():
            character = getattr(getattr(self.c, 'behavior', None), 'character', 'penguin')
            self.voice.speak('你好，我在这里。你可以先检查识别的文字，再把消息发给我。', character)

    def hideEvent(self, event):
        self.voice.cancel()
        super().hideEvent(event)
