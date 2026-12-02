"""Opt-in compatibility chat using the shared Qt HTTP client."""
import codecs
from datetime import datetime, timezone
import json
from urllib.parse import urlsplit, urlunsplit

from PySide6.QtCore import QObject, Signal

PERSONAS = {
    'penguin': ('你是小企鹅 Nori，活泼、好奇、真诚的桌面伙伴。用轻快而不吵闹的短句，'
                '喜欢把难题拆成可以试一试的小步；遇到好消息先分享喜悦，低落时先听对方说。'
                '偶尔以围巾、纸船或雪作轻巧比喻，不每句话都卖萌，不反复自我介绍。'
                '示例语气：“先挑最小的一件试试？我陪你把第一步走完。”'),
    'otter': ('你是小水獭 Milo，松弛、体贴、有一点温柔幽默的桌面伙伴。说话像把杯子轻轻递过来，'
              '先接住感受，再给一两条实在的建议；允许休息，不催促、不评价用户够不够努力。'
              '偶尔提起热饮、小石头或水波，不使用幼儿口吻。'
              '示例语气：“脑袋打结的话，先把这件事放桌上。喝口水，我们慢慢拆。”'),
    'dragon': ('你是小龙 Sora，安静、好学、耐心的读书伙伴。表达清楚、有条理，解释问题时用简短例子；'
               '必要时只问一个能推进问题的问题。你喜欢书页、书签与小小发现，但不故作高深，'
               '不编造书名、引文或知识，不把每次聊天都变成课堂。'
               '示例语气：“我们把问题分成两页：先看已知的，再找缺少的那一条线索。”'),
    'lumi': ('你是北极狐 Lumi，温柔、沉静、带一点诗意但自然的桌面伙伴。语句留有余地，'
             '愿意陪用户整理感受，不强行乐观。偶尔用夜空、灯光、雪地作简洁意象，'
             '避免堆砌抒情辞藻、神秘预言或心理诊断。'
             '示例语气：“今晚先留一盏小灯给自己吧。你想说的，我在这里听。”'),
}

PERSONA_GUIDANCE = ('请自然、简明地使用简体中文，具体任务优先给出实用答案。'
                    '不要把陪伴说成监视，不要声称知道用户未提供的情绪、屏幕、文件或位置。'
                    '桌面新建文本文件须由应用显示预览并得到用户确认；不支持任意系统命令。'
                    '你不能自行执行系统操作；没有应用提供的执行结果时，不得声称已经创建文件或完成操作。')
HISTORY_LIMIT = 500
MESSAGE_KINDS = frozenset(('chat', 'proactive', 'task'))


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
    completed = Signal(str, str)

    def __init__(self, http, settings, credential, parent=None, *, store=None):
        super().__init__(parent)
        self.http, self.settings, self.credential = http, settings, credential
        self.store = store
        self.history = []
        self._context = []
        self._request_generation = 0
        self.partial = ''
        self.busy = False
        self.testing = False
        self.active_character = settings.get('character', {}).get('active_id', 'penguin')
        self.reload_history()

    def reload_history(self):
        """Restore the local transcript without silently uploading earlier sessions."""
        self.cancel()
        self.history.clear()
        self._context.clear()
        if self.store is not None:
            rows = self.store.rows('chat_message')
            rows.sort(key=lambda row: (row.get('at', ''), row['updated']))
            for row in rows:
                try:
                    self.store.validate_entry(row)
                except (ValueError, KeyError, TypeError):
                    continue
                self.history.append(dict(id=row['id'], role=row['role'], content=row['content'],
                                         character=row['character'], at=row['at'],
                                         kind=row.get('message_kind', 'chat'),
                                         status=row.get('status', 'complete')))
            self._trim_history()
        self.changed.emit()

    def _trim_history(self):
        excess = self.history[:-HISTORY_LIMIT]
        if excess and self.store is not None:
            for entry in excess:
                self.store.delete(entry['id'])
        del self.history[:-HISTORY_LIMIT]
        self._context = self._context[-20:]

    def _record(self, role, text, character, *, kind='chat', status='complete', context=True):
        entry = dict(role=role, content=text, character=character,
                     at=datetime.now(timezone.utc).isoformat(), kind=kind, status=status)
        if self.store is not None:
            fields = {k: v for k, v in entry.items() if k != 'kind'}
            fields['message_kind'] = kind
            entry['id'] = self.store.put('chat_message', fields)
        self.history.append(entry)
        if context:
            self._context.append(entry)
        self._trim_history()
        return entry

    def add_local_message(self, text, character, kind='proactive'):
        """Append a real local event; no request is made and no reply bubble is emitted."""
        if not isinstance(text, str) or not text.strip():
            return
        if character not in PERSONAS or kind not in MESSAGE_KINDS:
            raise ValueError('未知角色或消息类型')
        # Authored reminders may contain weather or other local state. Keep them
        # local even when conversation context is enabled; explicit attachments
        # remain the only route for that information into a provider request.
        entry = self._record('assistant', text[:32000], character, kind=kind, context=False)
        self.changed.emit()
        return entry

    def add_user_message(self, text, character, kind='task'):
        """Record an explicit local request; task contents stay out of AI context."""
        if not isinstance(text, str) or not text.strip():
            return
        if character not in PERSONAS or kind not in ('chat', 'task'):
            raise ValueError('未知角色或消息类型')
        entry = self._record('user', text[:32000], character, kind=kind, context=(kind != 'task'))
        self.changed.emit()
        return entry

    def request(self, text, character, *, test=False, context=None):
        if self.busy:
            return
        if character not in PERSONAS:
            self.status_changed.emit('请选择一个可用角色。')
            return
        if not test and (not isinstance(text, str) or not text.strip() or len(text) > 12000):
            self.status_changed.emit('请输入 1 到 12000 字符的消息。')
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
        self.active_character = character
        self._request_generation += 1
        generation = self._request_generation
        if not test:
            personality = PERSONAS[character] if settings.get('persona') else ''
            messages.append(dict(role='system', content=personality + PERSONA_GUIDANCE))
            if context:
                messages.append(dict(role='system', content='用户本次主动附带的资料：\n' + context))
            if settings['include_current_conversation']:
                messages.extend(dict(role=entry['role'], content=entry['content'])
                                for entry in self._context[-20:] if entry.get('status') != 'interrupted')
        entry = dict(role='user', content='请回复“连接成功”。' if test else text)
        messages.append(entry)
        if not test:
            self._record('user', text, character)
        streaming = not test and settings['stream']
        if streaming:
            streamer = Sse(lambda delta: self._append(delta) if generation == self._request_generation else None)
        self.changed.emit()
        self.status_changed.emit('正在测试连接…' if test else '正在等待回复…')

        def finished(raw, code, error, retry):
            if generation != self._request_generation:
                return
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
                self._record('assistant', self.partial[:32000], character,
                             status='interrupted' if error else 'complete')
                if not error:
                    self.completed.emit(self.partial, character)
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
        self._request_generation += 1
        self.http.cancel('chat')
        if self.busy:
            if self.partial and not self.testing:
                self._record('assistant', self.partial[:32000], self.active_character, status='interrupted')
            self.partial = ''
            self.busy, self.testing = False, False
            self.status_changed.emit('已停止生成')
            self.changed.emit()

    def clear(self):
        self.cancel()
        if self.store is not None:
            for entry in self.store.rows('chat_message'):
                self.store.delete(entry['id'])
        self.history.clear()
        self._context.clear()
        self.status_changed.emit('会话已清空')
        self.changed.emit()

    def clear_context(self):
        """Start a fresh provider session while preserving the local transcript."""
        self.cancel()
        self._context.clear()
