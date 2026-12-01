"""Opt-in compatibility chat using the shared Qt HTTP client."""
import codecs
import json
from urllib.parse import urlsplit, urlunsplit

from PySide6.QtCore import QObject, Signal

PERSONAS = {
    'penguin': '你是友善的小企鹅 Nori，语气轻快，偶尔提起围巾或雪。',
    'otter': '你是温和的小水獭 Milo，语气随和，喜欢喝水和收集小石头。',
    'dragon': '你是安静好奇的小龙 Sora，语气耐心，喜欢读书。',
    'lumi': '你是北极狐 Lumi，语气轻柔，偶尔描述夜空或雪。',
}


def endpoint(url):
    parts = urlsplit(url.strip())
    if (parts.scheme not in ('https', 'http') or not parts.hostname or parts.username
            or parts.password or parts.query or parts.fragment):
        raise ValueError('请填写有效的兼容服务地址，例如 https://服务地址/v1')
    if parts.scheme == 'http' and parts.hostname not in ('localhost', '127.0.0.1', '::1'):
        raise ValueError('远程服务需要 HTTPS，本机服务可使用 HTTP')
    path = parts.path.rstrip('/')
    if not path:
        path = '/v1'
    if not path.endswith('/chat/completions'):
        path += '/chat/completions'
    return urlunsplit(parts._replace(path=path))


class Sse:
    def __init__(self, consume):
        self.decoder = codecs.getincrementaldecoder('utf-8')()
        self.buffer = ''
        self.lines = []
        self.consume = consume
        self.completed = False
        self.protocol_error = False

    def feed(self, raw):
        try:
            self.buffer += self.decoder.decode(raw)
            while '\n' in self.buffer:
                line, self.buffer = self.buffer.split('\n', 1)
                self.line(line.rstrip('\r'))
        except UnicodeError:
            self.protocol_error = True

    def line(self, line):
        if line.startswith('data:'):
            self.lines.append(line[5:].lstrip(' '))
        if line or not self.lines:
            return
        payload = '\n'.join(self.lines)
        self.lines.clear()
        if payload == '[DONE]':
            self.completed = True
            return
        try:
            data = json.loads(payload)
            if data.get('error'):
                self.protocol_error = True
            for choice in data.get('choices', []):
                delta = choice.get('delta', {}).get('content')
                if isinstance(delta, str):
                    self.consume(delta)
                if choice.get('finish_reason'):
                    self.completed = True
        except (ValueError, TypeError, AttributeError):
            self.protocol_error = True

    def finish(self):
        if self.buffer:
            self.line(self.buffer.rstrip('\r'))
        self.line('')


class Chat(QObject):
    changed = Signal()
    status_changed = Signal(str)
    chunk = Signal(str)

    def __init__(self, http, settings, credential, parent=None):
        super().__init__(parent)
        self.http, self.settings, self.credential = http, settings, credential
        self.history = []
        self.partial = ''
        self.busy = False
        self.testing = False

    def request(self, text, character, *, test=False, context=None):
        if self.busy:
            return
        settings = self.settings['ai']
        if not settings['enabled']:
            self.status_changed.emit('未连接。请在设置启用 AI 并填写服务地址与模型。')
            return
        if not settings['model'].strip():
            self.status_changed.emit('请先填写模型名称。')
            return
        try:
            url = endpoint(settings['base_url'])
        except ValueError as error:
            self.status_changed.emit(str(error))
            return
        if settings['provider'] != 'local' and not self.credential.session:
            self.status_changed.emit('未连接。请设置服务密钥，或选择本机兼容服务。')
            return
        streamer = None
        messages = []
        self.partial = ''
        self.busy, self.testing = True, test
        if not test:
            if settings.get('persona'):
                messages.append(dict(role='system', content=PERSONAS[character] + '请自然、简明地使用简体中文。'))
            if context:
                messages.append(dict(role='system', content='用户本次主动附带的资料：\n' + context))
            if settings['include_current_conversation']:
                messages.extend(self.history[-20:])
        entry = dict(role='user', content='请回复“连接成功”。' if test else text)
        messages.append(entry)
        if not test:
            self.history.append(entry)
        streaming = not test and settings['stream']
        if streaming:
            streamer = Sse(self._append)
        self.changed.emit()
        self.status_changed.emit('正在测试连接…' if test else '正在等待回复…')

        def finished(raw, code, error, retry):
            if not error:
                try:
                    if streamer and (self.partial or raw.lstrip().startswith(b'data:')):
                        streamer.finish()
                        if streamer.protocol_error or not streamer.completed:
                            error = '流式回复异常或提前断开。'
                    else:
                        content = json.loads(raw)['choices'][0]['message']['content']
                        if not isinstance(content, str) or not content.strip():
                            raise ValueError('Empty response')
                        self.partial = content
                except (ValueError, KeyError, IndexError, TypeError):
                    error = '服务返回了无法识别的对话数据。'
            if not test and self.partial.strip():
                self.history.append(dict(role='assistant', content=self.partial))
            self.partial = ''
            self.busy, self.testing = False, False
            self.status_changed.emit(error or ('真实服务连接成功' if test else '回复完成'))
            self.changed.emit()

        self.http.request('chat', url, finished,
                          body=dict(model=settings['model'].strip(), messages=messages, stream=streaming),
                          token=self.credential.session or None,
                          chunk=streamer.feed if streamer else None, timeout=110 if not test else 20)

    def _append(self, delta):
        self.partial += delta
        self.chunk.emit(delta)

    def cancel(self):
        self.http.cancel('chat')
        if self.busy:
            if self.partial and not self.testing:
                self.history.append(dict(role='assistant', content=self.partial))
            self.partial = ''
            self.busy, self.testing = False, False
            self.status_changed.emit('已停止生成')
            self.changed.emit()

    def clear(self):
        self.cancel()
        self.history.clear()
        self.status_changed.emit('会话已清空')
        self.changed.emit()
