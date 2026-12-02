"""Persistent transcript, request boundaries and character attribution regressions."""
from datetime import datetime
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

from lumi_friends.chat import Chat, HISTORY_LIMIT, PERSONAS
from lumi_friends.data import Store


class RecordingHttp:
    def __init__(self):
        self.calls = []
        self.cancelled = []

    def request(self, key, url, complete, **kwargs):
        self.calls.append(dict(key=key, url=url, complete=complete, **kwargs))

    def cancel(self, key):
        self.cancelled.append(key)

    def answer(self, content, index=-1):
        self.calls[index]['complete'](json.dumps({'choices':[{'message':{'content':content}}]}).encode(),
                                     200, '', None)


class ChatHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root/'source')
        self.store.settings['ai'].update(enabled=True, provider='local', base_url='http://127.0.0.1:1234/v1',
                                         model='fixture-model', stream=False, persona=True,
                                         include_current_conversation=True)
        self.http = RecordingHttp()
        self.chat = self.make_chat()

    def tearDown(self):
        self.chat.cancel()
        self.store.close()
        self.temp.cleanup()

    def make_chat(self):
        return Chat(self.http, self.store.settings, SimpleNamespace(session=''), store=self.store)

    def test_restart_restores_authors_times_but_does_not_send_old_session(self):
        self.chat.request('第一条私人消息', 'penguin')
        self.http.answer('我陪你从第一步开始。')
        self.chat.add_local_message('先把杯子放稳，慢慢来。', 'otter')
        restored = self.make_chat()
        self.assertEqual([r['character'] for r in restored.history], ['penguin', 'penguin', 'otter'])
        self.assertEqual(restored.history[2]['kind'], 'proactive')
        self.assertTrue(all(datetime.fromisoformat(r['at']).tzinfo for r in restored.history))
        restored.request('新会话你好', 'lumi')
        wire = self.http.calls[-1]['body']['messages']
        self.assertEqual([r['content'] for r in wire if r['role'] == 'user'], ['新会话你好'])
        self.assertNotIn('第一条私人消息', json.dumps(wire, ensure_ascii=False))
        restored.cancel()

    def test_metadata_never_sent_and_only_twenty_context_messages(self):
        for index in range(25):
            self.chat.request(f'问题 {index}', 'otter')
            self.http.answer(f'回答 {index}')
        self.chat.request('你好', 'dragon')
        wire = self.http.calls[-1]['body']['messages']
        self.assertEqual(len(wire), 22)
        self.assertEqual(wire[1]['content'], '问题 15')
        self.assertTrue(all(set(entry) == {'role', 'content'} for entry in wire))
        self.http.answer('我们先翻开这一页。')
        self.store.settings['ai']['include_current_conversation'] = False
        self.chat.request('不附带之前的消息', 'lumi')
        self.assertEqual(len(self.http.calls[-1]['body']['messages']), 2)

    def test_proactive_weather_stays_local_despite_conversation_context(self):
        local_weather = '你关注的城市正在下雨，体感 13 摄氏度。'
        self.chat.add_local_message(local_weather, 'lumi')
        self.chat.request('你好', 'lumi')
        wire = json.dumps(self.http.calls[-1]['body'], ensure_ascii=False)
        self.assertNotIn(local_weather, wire)
        self.assertEqual(self.chat.history[0]['content'], local_weather)
        self.assertEqual(len(self.http.calls[-1]['body']['messages']), 2)

    def test_local_file_request_and_result_do_not_enter_remote_context(self):
        self.chat.add_user_message('在桌面创建私人记录.txt，内容：个人资料', 'dragon')
        self.chat.add_local_message('已创建私人记录.txt', 'dragon', kind='task')
        self.assertEqual(len(self.http.calls), 0)
        self.chat.request('解释一下彩虹', 'dragon')
        wire = json.dumps(self.http.calls[-1]['body'], ensure_ascii=False)
        self.assertNotIn('私人记录', wire)
        self.assertEqual([entry['kind'] for entry in self.chat.history[:2]], ['task', 'task'])

    def test_stream_cancel_preserves_original_character_and_ignores_late_callback(self):
        self.store.settings['ai']['stream'] = True
        self.chat.request('讲个故事', 'lumi')
        reply = self.http.calls[-1]
        reply['chunk']('data: {"choices":[{"delta":{"content":"雪地里有一盏灯"}}]}\n\n'.encode())
        self.store.settings['character']['active_id'] = 'dragon'
        self.chat.cancel()
        self.assertEqual(self.chat.history[-1]['content'], '雪地里有一盏灯')
        self.assertEqual(self.chat.history[-1]['character'], 'lumi')
        self.assertEqual(self.chat.history[-1]['status'], 'interrupted')
        count = len(self.chat.history)
        self.http.answer('迟到的结果')
        self.assertEqual(len(self.chat.history), count)
        self.assertFalse(self.chat.busy)
        self.chat.request('继续', 'dragon')
        self.assertNotIn('雪地里有一盏灯', json.dumps(self.http.calls[-1]['body'], ensure_ascii=False))

    def test_complete_signal_and_connection_test_are_separate(self):
        completed = []
        self.chat.completed.connect(lambda text, character: completed.append((text, character)))
        self.chat.request('', 'penguin', test=True)
        self.http.answer('连接成功')
        self.assertEqual(self.chat.history, [])
        self.assertEqual(completed, [])
        self.chat.request('你好', 'otter')
        self.store.settings['character']['active_id'] = 'dragon'
        self.http.answer('喝口水，我们慢慢说。')
        self.assertEqual(completed, [('喝口水，我们慢慢说。', 'otter')])
        self.chat.add_local_message('我在这儿。', 'lumi')
        self.assertEqual(len(completed), 1)

    def test_history_bound_clear_and_backup_roundtrip(self):
        for index in range(HISTORY_LIMIT+3):
            self.chat.add_local_message(f'第 {index} 条', 'penguin')
        self.assertEqual(len(self.chat.history), HISTORY_LIMIT)
        self.assertEqual(len(self.store.rows('chat_message')), HISTORY_LIMIT)
        self.assertEqual(self.chat.history[0]['content'], '第 3 条')
        backup = self.root/'backup.json'
        self.store.export(backup)
        settings, entries = Store.read_backup(backup)
        target = Store(self.root/'target')
        try:
            self.assertEqual(target.import_backup(settings, entries, True), HISTORY_LIMIT)
            target_chat = Chat(RecordingHttp(), target.settings, SimpleNamespace(session=''), store=target)
            self.assertEqual(len(target_chat.history), HISTORY_LIMIT)
            self.assertEqual(target_chat.history[0]['content'], '第 3 条')
            target_chat.clear()
            self.assertEqual(target.rows('chat_message'), [])
            target_chat.reload_history()
            self.assertEqual(target_chat.history, [])
        finally:
            target.close()

    def test_backup_rejects_chat_metadata_that_cannot_be_rendered(self):
        self.chat.add_local_message('你好', 'penguin')
        backup = self.root/'backup.json'
        self.store.export(backup)
        data = json.loads(backup.read_text(encoding='utf-8'))
        data['entries'][0]['role'] = 'system'
        backup.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(ValueError):
            Store.read_backup(backup)

    def test_each_persona_and_toggle_are_applied_without_execution_claims(self):
        for role, expected in [('penguin','Nori'),('otter','Milo'),('dragon','Sora'),('lumi','Lumi')]:
            self.chat.request('你好', role)
            system = self.http.calls[-1]['body']['messages'][0]['content']
            self.assertIn(expected, system)
            self.assertIn('须由应用显示预览并得到用户确认', system)
            self.http.answer('你好')
        self.assertEqual(len(set(PERSONAS.values())), 4)
        self.store.settings['ai']['persona'] = False
        self.chat.request('你好', 'lumi')
        system = self.http.calls[-1]['body']['messages'][0]['content']
        self.assertNotIn('北极狐', system)
        self.assertIn('不得声称已经创建文件', system)


if __name__ == '__main__':
    unittest.main()
