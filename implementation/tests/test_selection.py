import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PySide6.QtCore import QMimeData

from lumi_friends.selection import (MAX_CLIPBOARD_BYTES, MAX_TEXT, SelectionCapture, SelectionDialog,
                                   mime_from_snapshot, restore_clipboard, snapshot_mime)


class Clipboard:
    def __init__(self, mime):
        self.mime = mime
        self.sequence = 1
        self.writes = 0
    def setMimeData(self, mime):
        self.mime = mime
        self.sequence += 1
        self.writes += 1


class SelectedText(unittest.TestCase):
    def test_rich_formats_restored_when_copy_still_current(self):
        original = QMimeData()
        original.setText('原来复制的文字')
        original.setHtml('<b>原来复制的文字</b>')
        original.setData('application/custom', b'\x00\x01\x02')
        saved = snapshot_mime(original)
        selected = QMimeData()
        selected.setText('这次选中的文字')
        clipboard = Clipboard(selected)
        self.assertTrue(restore_clipboard(clipboard, saved, 1, lambda: clipboard.sequence))
        self.assertEqual(clipboard.mime.text(), original.text())
        self.assertEqual(clipboard.mime.html(), original.html())
        self.assertEqual(bytes(clipboard.mime.data('application/custom')), b'\x00\x01\x02')

    def test_concurrent_user_copy_is_never_overwritten(self):
        copied = QMimeData()
        copied.setText('用户刚刚复制的新内容')
        clipboard = Clipboard(copied)
        clipboard.sequence = 4
        self.assertFalse(restore_clipboard(clipboard, {'text/plain': b'old'}, 3, lambda: clipboard.sequence))
        self.assertEqual(clipboard.mime.text(), '用户刚刚复制的新内容')
        self.assertEqual(clipboard.writes, 0)

    def test_large_clipboard_is_rejected_before_mutation(self):
        mime = QMimeData()
        mime.setData('application/large', b'x' * (MAX_CLIPBOARD_BYTES+1))
        with self.assertRaises(ValueError):
            snapshot_mime(mime)
        self.assertEqual(len(mime.data('application/large')), MAX_CLIPBOARD_BYTES+1)

    def test_empty_original_stays_empty_instead_of_reusing_old_text(self):
        restored = mime_from_snapshot(snapshot_mime(QMimeData()))
        self.assertFalse(restored.hasText())
        self.assertEqual(restored.text(), '')

    def test_rejected_send_retains_preview_and_text(self):
        dialog = SimpleNamespace(input=SimpleNamespace(toPlainText=lambda: '保留这段编辑好的文字'),
                                 c=SimpleNamespace(send_selection=Mock(return_value=False)),
                                 status=Mock(), accept=Mock(), raise_=Mock(), activateWindow=Mock())
        SelectionDialog.submit(dialog, 'summarize')
        dialog.c.send_selection.assert_called_once_with('保留这段编辑好的文字', 'summarize')
        dialog.accept.assert_not_called()
        self.assertIn('文字已保留', dialog.status.setText.call_args.args[0])
        dialog.raise_.assert_called_once()
        self.assertEqual(dialog.input.toPlainText(), '保留这段编辑好的文字')

    def test_preview_limit_leaves_room_for_chat_instruction(self):
        self.assertLessEqual(MAX_TEXT + 1000, 12000)
        text = '字' * MAX_TEXT
        dialog = SimpleNamespace(input=SimpleNamespace(toPlainText=lambda: text),
                                 c=SimpleNamespace(send_selection=Mock(return_value=True)),
                                 accept=Mock())
        SelectionDialog.submit(dialog, 'translate')
        dialog.c.send_selection.assert_called_once_with(text, 'translate')
        dialog.accept.assert_called_once()
        dialog.c.send_selection.reset_mock()
        dialog.accept.reset_mock()
        text += '超'
        SelectionDialog.submit(dialog, 'translate')
        dialog.c.send_selection.assert_not_called()
        dialog.accept.assert_not_called()

    def test_capture_discards_text_changed_while_reading_without_overwriting_copy(self):
        user = SimpleNamespace(GetClipboardSequenceNumber=Mock(side_effect=[2, 3]),
                               GetClipboardOwner=Mock(return_value=123))
        capture = SimpleNamespace(phase='copy', marker_sequence=1, foreground_pid=42,
                                  user=user, _pid=Mock(return_value=42),
                                  _restore=Mock(), _finish=Mock())
        clipboard = SimpleNamespace(text=Mock(return_value='unrelated new clipboard text'))
        with patch('lumi_friends.selection.QApplication.clipboard', return_value=clipboard):
            SelectionCapture._poll(capture)
        capture._restore.assert_not_called()
        self.assertEqual(capture._finish.call_args.args[0], '')
        self.assertFalse(capture._finish.call_args.kwargs['restore'])

    def test_capture_rejects_copy_from_unrelated_process_before_reading_text(self):
        user = SimpleNamespace(GetClipboardSequenceNumber=Mock(return_value=2),
                               GetClipboardOwner=Mock(return_value=123))
        capture = SimpleNamespace(phase='copy', marker_sequence=1, foreground_pid=42,
                                  user=user, _pid=Mock(return_value=99),
                                  _restore=Mock(), _finish=Mock())
        with patch('lumi_friends.selection.QApplication.clipboard') as clipboard:
            SelectionCapture._poll(capture)
        clipboard.assert_not_called()
        capture._restore.assert_not_called()
        self.assertEqual(capture._finish.call_args.args[0], '')
        self.assertFalse(capture._finish.call_args.kwargs['restore'])


if __name__ == '__main__':
    unittest.main()
