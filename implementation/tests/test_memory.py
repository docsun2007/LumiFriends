"""Explicit memory consent, persistence, bounded context and review-dialog checks."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtGui import QFont
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication, QWidget

from lumi_friends.data import Store
from lumi_friends.memory import (MAX_CONTEXT, MAX_ITEMS, MAX_TEXT, MemoryDialog,
                                 MemoryManager, parse_request)


class ExplicitMemory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root/'source')
        self.manager = MemoryManager(self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_default_off_and_explicit_add_does_not_enable_upload(self):
        self.assertFalse(self.manager.enabled)
        self.assertEqual(self.manager.context(), '')
        self.manager.save('我喜欢简短的回答。')
        self.assertEqual(len(self.manager.rows()), 1)
        self.assertFalse(self.manager.enabled)
        self.assertEqual(self.manager.context(), '')
        self.manager.set_enabled(True)
        self.assertIn('我喜欢简短的回答。', self.manager.context())
        self.manager.set_enabled(False)
        self.assertEqual(self.manager.context(), '')
        self.assertEqual(len(self.manager.rows()), 1)

    def test_parser_only_prepares_explicit_colon_request(self):
        for prefix in ('记住：', '记住:', '请记住：', '帮我记住：', '请帮我记住：'):
            self.assertEqual(parse_request(prefix+' 我喜欢茶。 '), '我喜欢茶。')
        for ordinary in ('我喜欢茶。', '我该记住哪些事情？', '你能记住我吗？',
                         '有人说“记住：保持耐心”。', '请把下面内容记住', None):
            self.assertIsNone(parse_request(ordinary))
        for malformed in ('记住： ', '记住：'+'字'*(MAX_TEXT+1)):
            with self.assertRaises(ValueError):
                parse_request(malformed)
        self.assertEqual(self.manager.rows(), [])

    def test_selected_entries_edit_delete_and_restart(self):
        selected = self.manager.save('  喜欢清晰的步骤。  ')
        excluded = self.manager.save('私人草稿', included=False)
        self.manager.set_enabled(True)
        self.assertIn('喜欢清晰的步骤。', self.manager.context())
        self.assertNotIn('私人草稿', self.manager.context())
        self.manager.save('喜欢两三句话的回答。', selected, included=True)
        self.assertNotIn('喜欢清晰的步骤。', self.manager.context())
        self.manager.set_included(selected, False)
        self.assertEqual(self.manager.context(), '')
        self.manager.set_included(excluded, True)
        self.assertIn('私人草稿', self.manager.context())
        self.manager.delete(excluded)
        self.assertNotIn('私人草稿', self.manager.context())
        self.store.save()
        reopened = Store(self.root/'source')
        try:
            restored = MemoryManager(reopened)
            self.assertTrue(restored.enabled)
            self.assertEqual(len(restored.rows()), 1)
            self.assertEqual(restored.rows()[0]['text'], '喜欢两三句话的回答。')
            self.assertFalse(restored.rows()[0]['included'])
            self.assertEqual(restored.context(), '')
        finally:
            reopened.close()

    def test_limits_and_no_cross_kind_update_or_deletion(self):
        for value in ('', ' ', 'x'*(MAX_TEXT+1), 'null\x00text', 2):
            with self.assertRaises(ValueError):
                self.manager.save(value)
        with self.assertRaises(ValueError):
            self.manager.save('内容', included='yes')
        note = self.store.put('note', {'title': '便签', 'body': '保持不变'})
        with self.assertRaises(ValueError):
            self.manager.save('不能覆盖便签', item_id=note)
        with self.assertRaises(ValueError):
            self.manager.delete(note)
        self.assertEqual(self.store.rows('note')[0]['body'], '保持不变')
        texts = [f'{index:02}:'+'字'*(MAX_TEXT-3) for index in range(MAX_ITEMS)]
        for text in texts:
            self.manager.save(text)
        with self.assertRaises(ValueError):
            self.manager.save('超过条数上限')
        self.manager.set_enabled(True)
        context = self.manager.context()
        self.assertLessEqual(len(context), MAX_CONTEXT)
        self.assertIn(texts[-1], context)
        self.assertGreaterEqual(sum(text in context for text in texts), 1)
        self.assertEqual(len(self.manager.rows()), MAX_ITEMS)

    def test_chat_records_never_automatically_become_memory(self):
        self.store.put('chat_message', dict(role='user', content='我喜欢乌龙茶。',
                       character='penguin', at=datetime.now(timezone.utc).isoformat(),
                       message_kind='chat', status='complete'))
        self.manager.set_enabled(True)
        self.assertEqual(self.manager.rows(), [])
        self.assertEqual(self.manager.context(), '')

    def test_backup_roundtrip_preserves_items_without_implicit_opt_in(self):
        self.manager.save('我喜欢蓝色。')
        self.manager.save('暂不分享的条目。', included=False)
        self.manager.set_enabled(True)
        path = self.root/'backup.json'
        self.store.export(path)
        settings, entries = Store.read_backup(path)
        target = Store(self.root/'target')
        try:
            target.import_backup(settings, entries, False)
            restored = MemoryManager(target)
            self.assertEqual(len(restored.rows()), 2)
            self.assertFalse(restored.enabled)
            self.assertEqual(restored.context(), '')
            target.import_backup(settings, entries, True)
            self.assertTrue(restored.enabled)
            self.assertIn('我喜欢蓝色。', restored.context())
            self.assertNotIn('暂不分享', restored.context())
        finally:
            target.close()

    def test_backup_rejects_malformed_memory_records(self):
        self.manager.save('有效内容')
        path = self.root/'backup.json'
        self.store.export(path)
        original = json.loads(path.read_text(encoding='utf-8'))
        for field, value in [('text', ''), ('text', 'x'*(MAX_TEXT+1)), ('included', 'yes')]:
            data = json.loads(json.dumps(original))
            data['entries'][0][field] = value
            path.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(ValueError):
                Store.read_backup(path)

    def test_draft_dialog_requires_save_and_inherits_parent_font(self):
        parent = QWidget()
        parent.setFont(QFont('Sans Serif', 17))
        c = SimpleNamespace(memory=self.manager, center=parent, chat_window=None)
        dialog = MemoryDialog(c, draft='我希望用中文交流。')
        try:
            self.assertEqual(dialog.font().pointSize(), 17)
            self.assertEqual(self.manager.rows(), [])
            dialog.reject()
            self.assertEqual(self.manager.rows(), [])
        finally:
            dialog.deleteLater()
        dialog = MemoryDialog(c, draft='我希望用中文交流。')
        try:
            saved = QSignalSpy(dialog.saved)
            dialog.save_entry()
            self.assertEqual(saved.count(), 1)
            self.assertEqual(saved.at(0)[0], '我希望用中文交流。')
            self.assertEqual(self.manager.rows()[0]['text'], '我希望用中文交流。')
            self.assertFalse(self.manager.enabled)
            dialog.editor.setPlainText('改成更简短的表达。')
            dialog.included.setChecked(False)
            self.assertNotEqual(self.manager.rows()[0]['text'], '改成更简短的表达。')
            dialog.save_entry()
            self.assertEqual(len(self.manager.rows()), 1)
            self.assertEqual(self.manager.rows()[0]['text'], '改成更简短的表达。')
            self.assertFalse(self.manager.rows()[0]['included'])
        finally:
            dialog.deleteLater()
            parent.deleteLater()


if __name__ == '__main__':
    unittest.main()
