"""Provider-shaped request contracts against an in-process Qt reply fixture.

This suite deliberately makes no network calls and uses no real API keys. It
checks URL preservation, actual transport headers/body, and generic JSON/SSE
response handling; it is not a live service or account availability test.
"""
import json
import os
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QIODevice, QObject
from PySide6.QtNetwork import QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QApplication

from lumi_friends.chat import Chat, endpoint
from lumi_friends.data import default_settings
from lumi_friends.weather import Http


CASES = (
    ('OpenAI', 'https://api.openai.com/v1', 'https://api.openai.com/v1/chat/completions',
     'gpt-fixture-model', 'compatible'),
    ('Volcengine Ark', 'https://ark.cn-beijing.volces.com/api/v3',
     'https://ark.cn-beijing.volces.com/api/v3/chat/completions', 'ep-fixture-endpoint', 'compatible'),
    ('DeepSeek', 'https://api.deepseek.com/chat/completions',
     'https://api.deepseek.com/chat/completions', 'deepseek-fixture-model', 'compatible'),
    ('Local', 'http://127.0.0.1:1234/v1', 'http://127.0.0.1:1234/v1/chat/completions',
     'local-fixture-model', 'local'),
)
FAKE_KEY = 'fixture-credential-not-a-real-secret'


class FixtureReply(QNetworkReply):
    def __init__(self, request, parent):
        super().__init__(parent)
        self.setRequest(request)
        self.setUrl(request.url())
        self.setAttribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute, 200)
        self.open(QIODevice.OpenModeFlag.ReadOnly | QIODevice.OpenModeFlag.Unbuffered)
        self.buffer = bytearray()

    def abort(self):
        self.setError(QNetworkReply.NetworkError.OperationCanceledError, 'Fixture cancelled')
        self.setFinished(True)
        self.finished.emit()

    def bytesAvailable(self):
        return len(self.buffer) + super().bytesAvailable()

    def readData(self, maximum):
        data = bytes(self.buffer[:maximum])
        del self.buffer[:maximum]
        return data

    def deliver(self, data, final=True):
        self.buffer.extend(data)
        self.readyRead.emit()
        if final:
            self.setFinished(True)
            self.finished.emit()


class CapturingNetwork(QObject):
    def __init__(self, parent):
        super().__init__(parent)
        self.calls = []

    def post(self, request, body):
        reply = FixtureReply(request, self)
        self.calls.append((request, bytes(body), reply))
        return reply


class ChatProviderContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_chat(self, base, model, provider, stream=False):
        settings = default_settings()
        settings['ai'].update(enabled=True, base_url=base, model=model, provider=provider,
                              stream=stream, persona=True, include_current_conversation=True)
        http = Http()
        http.network = CapturingNetwork(http)
        credential = SimpleNamespace(session=FAKE_KEY if provider != 'local' else '')
        return Chat(http, settings, credential), http

    def test_base_and_complete_urls_preserve_provider_api_versions(self):
        for name, base, expected, _, _ in CASES:
            with self.subTest(provider=name):
                self.assertEqual(endpoint('  '+base+'/  '), expected)
                self.assertEqual(endpoint(expected), expected)
        self.assertEqual(endpoint('https://api.deepseek.com/v1'),
                         'https://api.deepseek.com/v1/chat/completions')
        self.assertEqual(endpoint('http://localhost:11434/v1'),
                         'http://localhost:11434/v1/chat/completions')

    def test_real_transport_contract_and_json_reply_for_each_provider(self):
        for index, (name, base, expected, model, provider) in enumerate(CASES):
            with self.subTest(provider=name):
                chat, http = self.make_chat(base, model, provider)
                role = ('penguin', 'otter', 'dragon', 'lumi')[index]
                try:
                    # Current conversation can be sent, but a local reminder and
                    # its metadata must not accidentally enter the wire payload.
                    chat.add_user_message('上一条消息', role, kind='chat')
                    chat.add_local_message('本机天气提醒', role)
                    chat.request('现在的问题', role, context='用户勾选附带的资料')
                    request, body, reply = http.network.calls[-1]
                    self.assertEqual(request.url().toString(), expected)
                    expected_auth = b'' if provider == 'local' else ('Bearer '+FAKE_KEY).encode()
                    self.assertEqual(bytes(request.rawHeader('Authorization')), expected_auth)
                    self.assertIn(b'application/json', bytes(request.rawHeader('Content-Type')))
                    self.assertEqual(request.attribute(QNetworkRequest.Attribute.RedirectPolicyAttribute),
                                     QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy)
                    payload = json.loads(body)
                    self.assertEqual(payload['model'], model)
                    self.assertIs(payload['stream'], False)
                    self.assertEqual(set(payload), {'model', 'messages', 'stream'})
                    self.assertTrue(all(set(m) == {'role', 'content'} for m in payload['messages']))
                    self.assertEqual([m['content'] for m in payload['messages'] if m['role'] == 'user'],
                                     ['上一条消息', '现在的问题'])
                    self.assertNotIn('本机天气提醒', body.decode())
                    self.assertIn('用户勾选附带的资料', body.decode())
                    reply.deliver(json.dumps({'choices':[{'message':{'content':'兼容回复'}}]}).encode())
                    self.assertFalse(chat.busy)
                    self.assertEqual(chat.history[-1]['content'], '兼容回复')
                    self.assertEqual(chat.history[-1]['character'], role)
                finally:
                    chat.cancel()
                    http.close()
                    chat.deleteLater()
                    http.deleteLater()

    def test_sse_reasoning_usage_and_fragmented_content_for_each_provider(self):
        wire = ('data: {"choices":[{"delta":{"reasoning_content":"内部推理夹具"}}]}\r\n\r\n'
                'data: {"choices":[{"delta":{"content":"你好，"}}]}\r\n\r\n'
                'data: {"choices":[{"delta":{"content":"一起聊聊。"}}]}\r\n\r\n'
                'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\r\n\r\n'
                'data: {"choices":[],"usage":{"total_tokens":8}}\r\n\r\n'
                'data: [DONE]\r\n\r\n').encode()
        for name, base, _, model, provider in CASES:
            with self.subTest(provider=name):
                chat, http = self.make_chat(base, model, provider, stream=True)
                completed = []
                chat.completed.connect(lambda text, role: completed.append((text, role)))
                try:
                    chat.request('你好', 'lumi')
                    _, body, reply = http.network.calls[-1]
                    self.assertIs(json.loads(body)['stream'], True)
                    for offset in range(0, len(wire), 7):
                        reply.deliver(wire[offset:offset+7], final=False)
                    reply.deliver(b'', final=True)
                    self.assertEqual(completed, [('你好，一起聊聊。', 'lumi')])
                    self.assertEqual(chat.history[-1]['content'], '你好，一起聊聊。')
                    self.assertNotIn('内部推理夹具', chat.history[-1]['content'])
                finally:
                    chat.cancel()
                    http.close()
                    chat.deleteLater()
                    http.deleteLater()


if __name__ == '__main__':
    unittest.main()
