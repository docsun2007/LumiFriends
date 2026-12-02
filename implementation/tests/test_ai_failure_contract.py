"""Real Qt networking against a local fault server; never a live model test."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import threading
import time
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from lumi_friends.chat import Chat
from lumi_friends.data import default_settings
from lumi_friends.weather import Http


class FaultServer(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length', 0)))
        mode = self.path.split('/')[1]
        code = {'denied':401, 'limited':429, 'server':503}.get(mode, 200)
        if mode == 'slow':
            time.sleep(.4)
        if mode == 'broken-stream':
            body = 'data: {"choices":[{"delta":{"content":"未完成的回复"}}]}\n\n'.encode()
        elif mode == 'malformed':
            body = b'{not-json'
        elif code != 200:
            body = b'{"error":{"message":"fixture-details-must-not-appear-as-reply"}}'
        else:
            body = json.dumps({'choices':[{'message':{'content':'Local fixture response'}}]}).encode()
        self.send_response(code)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Content-Type', 'text/event-stream' if mode == 'broken-stream' else 'application/json')
        if code == 429:
            self.send_header('Retry-After', '2')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


class ShortTimeoutHttp(Http):
    def request(self, key, url, complete, **kwargs):
        kwargs['timeout'] = .1
        return super().request(key, url, complete, **kwargs)


class AiFailureContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), FaultServer)
        cls.server.daemon_threads = True
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def run_case(self, mode, stream=False, http_class=Http, port=None):
        http = http_class()
        settings = default_settings()
        settings['ai'].update(enabled=True, provider='local', model='fixture', stream=stream,
                              base_url=f'http://127.0.0.1:{port or self.server.server_port}/{mode}')
        chat = Chat(http, settings, SimpleNamespace(session=''))
        statuses, completed = [], []
        chat.status_changed.connect(statuses.append)
        chat.completed.connect(lambda *args: completed.append(args))
        chat.request('Local fixture request', 'lumi')
        limit = time.monotonic()+3
        while chat.busy and time.monotonic() < limit:
            QTest.qWait(10)
        try:
            self.assertFalse(chat.busy, 'Network failure must settle the UI state')
            self.assertEqual(completed, [])
            self.assertNotIn('fixture-details-must-not-appear-as-reply', str(chat.history))
            return statuses[-1], list(chat.history)
        finally:
            chat.cancel()
            http.close()
            chat.deleteLater()
            http.deleteLater()

    def test_auth_rate_limit_server_and_bad_json_are_visible_not_fake_replies(self):
        for mode, expected in [('denied','HTTP 401'), ('limited','HTTP 429'),
                               ('server','HTTP 503'), ('malformed','无法识别')]:
            with self.subTest(mode=mode):
                status, history = self.run_case(mode)
                self.assertIn(expected, status)
                self.assertEqual([entry['role'] for entry in history], ['user'])

    def test_real_timeout_settles_without_assistant_reply(self):
        status, history = self.run_case('slow', http_class=ShortTimeoutHttp)
        self.assertIn('超时', status)
        self.assertEqual(len(history), 1)

    def test_truncated_sse_preserves_partial_as_interrupted(self):
        status, history = self.run_case('broken-stream', stream=True)
        self.assertIn('提前断开', status)
        self.assertEqual(history[-1]['status'], 'interrupted')
        self.assertEqual(history[-1]['content'], '未完成的回复')

    def test_unreachable_endpoint_returns_offline_state_without_reply(self):
        with socket.socket() as closed_endpoint:
            closed_endpoint.bind(('127.0.0.1', 0))
            # A bound socket that never listens provides deterministic refusal.
            status, history = self.run_case('offline', port=closed_endpoint.getsockname()[1])
        self.assertIn('无法连接', status)
        self.assertEqual(len(history), 1)


if __name__ == '__main__':
    unittest.main()
