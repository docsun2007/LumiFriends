"""Shared chat window interactions, safe rendering, keyboard input and boundaries."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from types import SimpleNamespace
import unittest

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from lumi_friends.chat_window import ChatWindow, ConversationInput, transcript_text


class FakeChat(QObject):
    changed = Signal()
    chunk = Signal(str)
    status_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.history = []
        self.partial = ''
        self.testing = False
        self.busy = False
        self.active_character = 'penguin'

    def cancel(self):
        self.busy = False
        self.partial = ''
        self.changed.emit()


class ChatWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.chat = FakeChat()
        self.pet = QWidget()
        self.pet.resize(220,240)
        self.pet.move(-30,-30)
        self.sent = []
        def send(text,context=None):
            self.sent.append(text)
            self.chat.history.append(dict(role='user',content=text))
            self.chat.changed.emit()
            return True
        self.controller = SimpleNamespace(chat=self.chat,pet=self.pet,behavior=SimpleNamespace(character='penguin'),
                                          s={'ai':{'enabled':False}},exiting=False,send_chat=send,
                                          open_center=lambda page:None,create_desktop_file_dialog=lambda:None)
        self.window = ChatWindow(self.controller)

    def tearDown(self):
        self.window.hide()
        self.window.deleteLater()
        self.pet.deleteLater()
        self.app.processEvents()

    def test_keyboard_send_newline_and_input_method(self):
        self.window.show_near_pet()
        entry = self.window.input
        entry.setPlainText('第一行')
        entry.moveCursor(entry.textCursor().MoveOperation.End)
        QTest.keyClick(entry,Qt.Key.Key_Return,Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(entry.toPlainText(),'第一行\n')
        self.assertEqual(self.sent,[])
        QTest.keyClick(entry,Qt.Key.Key_Return)
        self.assertEqual(self.sent,['第一行'])
        self.assertEqual(entry.toPlainText(),'')
        entry.setPlainText('汉字')
        event = QInputMethodEvent('拼音候选',[])
        self.app.sendEvent(entry,event)
        QTest.keyClick(entry,Qt.Key.Key_Return)
        self.assertEqual(self.sent,['第一行'])

    def test_shared_updates_preserve_speaker_and_render_plain_text(self):
        self.chat.history.extend([
            dict(role='assistant',content='<img src="https://example.invalid/image">',character='lumi',
                 at='2026-12-02T12:00:00+08:00',kind='proactive'),
            dict(role='assistant',content='一起把它想清楚。',character='dragon'),
        ])
        self.controller.behavior.character='otter'
        self.chat.changed.emit()
        shown=self.window.transcript.toPlainText()
        self.assertIn('Lumi 北极狐',shown)
        self.assertIn('Sora 小龙',shown)
        self.assertIn('主动问候',shown)
        self.assertIn('<img src=',shown)
        self.assertIn('Milo',self.window.role_label.text())
        self.chat.partial='稍等，我想到了'
        self.chat.active_character='penguin'
        self.chat.busy=True
        self.chat.changed.emit()
        self.assertIn('Nori 小企鹅 · 正在回复',self.window.transcript.toPlainText())
        self.assertEqual(self.window.send_button.text(),'停止')
        QTest.mouseClick(self.window.send_button,Qt.MouseButton.LeftButton)
        self.assertFalse(self.chat.busy)

    def test_close_hides_and_reopen_clamps_to_available_screen(self):
        hidden=[]
        self.window.hidden.connect(lambda:hidden.append(True))
        self.window.show_near_pet()
        self.app.processEvents()
        area=self.app.primaryScreen().availableGeometry()
        self.assertTrue(area.contains(self.window.geometry()))
        self.window.close()
        self.assertFalse(self.window.isVisible())
        self.assertTrue(hidden)
        self.assertFalse(self.controller.exiting)
        self.window.show_near_pet()
        self.assertTrue(self.window.isVisible())
        self.assertIn('AI 尚未启用',self.window.status.text())

    def test_rejected_send_preserves_draft(self):
        self.controller.send_chat=lambda text:False
        self.window.input.setPlainText('先帮我看看')
        self.window.send()
        self.assertEqual(self.window.input.toPlainText(),'先帮我看看')
        self.window.input.setPlainText('a'*12001)
        self.window.send()
        self.assertIn('12000',self.window.status.text())


if __name__ == '__main__':
    unittest.main()
