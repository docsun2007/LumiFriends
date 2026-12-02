"""Explicit selected-text capture and a preview before any AI request."""
import ctypes as C
from ctypes import wintypes as W
import os
import time
from uuid import uuid4

from PySide6.QtCore import QAbstractNativeEventFilter, QMimeData, QObject, QTimer, Qt
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QTextEdit, QVBoxLayout


# Chat accepts 12,000 characters; leave room for the processing instruction.
MAX_TEXT = 11000
MAX_CLIPBOARD_BYTES = 16 * 1024 * 1024
HOTKEY_ID = 0x4C54
MARKER = 'application/x-lumifriends-selection-capture'


def snapshot_mime(mime):
    """Copy rich clipboard formats without retaining the live Qt-owned object."""
    result, total = {}, 0
    if mime is None:
        return result
    for name in mime.formats():
        value = bytes(mime.data(name))
        total += len(value)
        if total > MAX_CLIPBOARD_BYTES:
            raise ValueError('剪贴板内容较大，请直接粘贴要处理的文字。')
        result[name] = value
    return result


def mime_from_snapshot(snapshot):
    mime = QMimeData()
    for name, value in snapshot.items():
        mime.setData(name, value)
    return mime


def restore_clipboard(clipboard, original, expected_sequence, sequence):
    """Do not overwrite a clipboard changed by the user or another app."""
    if sequence() != expected_sequence:
        return False
    clipboard.setMimeData(mime_from_snapshot(original))
    return True


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, capture):
        super().__init__()
        self.capture = capture

    def nativeEventFilter(self, event_type, message):
        if os.name != 'nt':
            return False, 0
        msg = W.MSG.from_address(int(message))
        if msg.message == 0x0312 and msg.wParam == HOTKEY_ID:
            self.capture.capture()
            return True, 0
        return False, 0


class SelectionCapture(QObject):
    """Ctrl+Alt+T copies from the foreground app and returns text for preview.

    The callback receives text (or an empty fallback) only. This class never logs,
    stores or uploads clipboard data. close() is required during application exit.
    """
    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self.callback = callback
        self.registered = False
        self.status = '可粘贴文字进行翻译、总结或润色。'
        self.hwnd = None
        self.busy = False
        self.original = None
        self.marker_sequence = None
        self.filter = _HotkeyFilter(self)
        self.timer = QTimer(self)
        self.timer.setInterval(35)
        self.timer.timeout.connect(self._poll)
        self.user = None
        if os.name == 'nt':
            self.user = C.WinDLL('user32', use_last_error=True)
            for name, result, args in (
                ('RegisterHotKey', W.BOOL, [W.HWND, C.c_int, W.UINT, W.UINT]),
                ('UnregisterHotKey', W.BOOL, [W.HWND, C.c_int]),
                ('GetForegroundWindow', W.HWND, []),
                ('GetWindowThreadProcessId', W.DWORD, [W.HWND, C.POINTER(W.DWORD)]),
                ('GetAsyncKeyState', C.c_short, [C.c_int]),
                ('GetClipboardSequenceNumber', W.DWORD, []),
                ('GetClipboardOwner', W.HWND, []),
                ('keybd_event', None, [W.BYTE, W.BYTE, W.DWORD, C.c_size_t]),
            ):
                fn = getattr(self.user, name)
                fn.restype, fn.argtypes = result, args

    def attach(self, hwnd=None):
        self.close()
        if not self.user or not QApplication.instance():
            self.status = '此环境不支持全局取词快捷键，请打开“处理文字”后粘贴。'
            return False
        self.hwnd = hwnd
        self.registered = bool(self.user.RegisterHotKey(hwnd, HOTKEY_ID, 0x0002 | 0x0001 | 0x4000, ord('T')))
        if self.registered:
            QApplication.instance().installNativeEventFilter(self.filter)
            self.status = '选中文字后按 Ctrl+Alt+T；预览确认后才发送给 AI。'
        else:
            self.status = 'Ctrl+Alt+T 被占用或不可用；仍可打开“处理文字”手动粘贴。'
        return self.registered

    def _pid(self, hwnd):
        value = W.DWORD()
        if hwnd:
            self.user.GetWindowThreadProcessId(hwnd, C.byref(value))
        return value.value

    def capture(self):
        if self.busy:
            return
        if not self.user:
            self.callback('')
            return
        self.foreground = self.user.GetForegroundWindow()
        self.foreground_pid = self._pid(self.foreground)
        if not self.foreground or self.foreground_pid == os.getpid():
            self.status = '请先在其他应用中选中文字，或直接粘贴。'
            self.callback('')
            return
        self.busy = True
        self.phase = 'release'
        self.deadline = time.monotonic() + 1.5
        self.timer.start()

    def _poll(self):
        if self.phase == 'release':
            held = any(self.user.GetAsyncKeyState(key) & 0x8000 for key in (0x11, 0x12, ord('T')))
            if held:
                if time.monotonic() >= self.deadline:
                    self._finish('', '请松开快捷键后重试，或直接粘贴文字。')
                return
            if self.user.GetForegroundWindow() != self.foreground:
                self._finish('', '前台窗口已切换，请重新选中文字。')
                return
            clipboard = QApplication.clipboard()
            before = self.user.GetClipboardSequenceNumber()
            try:
                original = snapshot_mime(clipboard.mimeData())
            except (ValueError, RuntimeError) as error:
                self._finish('', str(error))
                return
            if self.user.GetClipboardSequenceNumber() != before:
                self._finish('', '剪贴板正在变化，请重试或粘贴文字。')
                return
            self.original = original
            marker = QMimeData()
            marker.setData(MARKER, uuid4().hex.encode())
            clipboard.setMimeData(marker)
            self.marker_sequence = self.user.GetClipboardSequenceNumber()
            for key, flags in ((0x11, 0), (ord('C'), 0), (ord('C'), 2), (0x11, 2)):
                self.user.keybd_event(key, 0, flags, 0)
            self.phase = 'copy'
            self.deadline = time.monotonic() + 1.4
            return
        sequence = self.user.GetClipboardSequenceNumber()
        if sequence != self.marker_sequence:
            # Ignore unrelated clipboard changes; do not replace the user's new copy.
            owner = self._pid(self.user.GetClipboardOwner())
            if owner != self.foreground_pid:
                self._finish('', '无法确认选中文字的来源，请直接粘贴。', restore=False)
                return
            clipboard = QApplication.clipboard()
            value = clipboard.text()
            if self.user.GetClipboardSequenceNumber() != sequence:
                self._finish('', '读取时剪贴板发生变化，请重新选择或粘贴文字。', restore=False)
                return
            self._restore(sequence)
            self._finish(value, '已读取选中文字；请选择操作后再发送。' if value else '没有复制到文字，请手动粘贴。', restore=False)
        elif time.monotonic() >= self.deadline:
            self._finish('', '未获取到选中文字；剪贴板已恢复，请手动粘贴。')

    def _restore(self, sequence):
        if self.original is not None:
            restore_clipboard(QApplication.clipboard(), self.original, sequence, self.user.GetClipboardSequenceNumber)
        self.original = None

    def _finish(self, text, status, restore=True):
        self.timer.stop()
        if restore and self.marker_sequence is not None:
            self._restore(self.marker_sequence)
        self.original, self.marker_sequence = None, None
        self.busy = False
        self.status = status
        self.callback(text)

    def close(self):
        self.timer.stop()
        if self.user and self.marker_sequence is not None:
            self._restore(self.marker_sequence)
        self.original, self.marker_sequence = None, None
        self.busy = False
        if self.registered:
            self.user.UnregisterHotKey(self.hwnd, HOTKEY_ID)
            if QApplication.instance():
                QApplication.instance().removeNativeEventFilter(self.filter)
        self.registered = False


class SelectionDialog(QDialog):
    def __init__(self, controller, text=''):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.c = controller
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle('Lumi & Friends · 处理文字')
        self.resize(570, 430)
        outer = QVBoxLayout(self)
        hint = QLabel('检查下面的文字。只有点击“翻译、总结、润色”后，才会发送给已配置的 AI。')
        hint.setWordWrap(True)
        outer.addWidget(hint)
        self.input = QTextEdit()
        self.input.setAcceptRichText(False)
        self.input.setPlaceholderText('选中其他应用的文字后按 Ctrl+Alt+T，或在这里粘贴。')
        self.input.setPlainText(text)
        outer.addWidget(self.input, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        actions = QHBoxLayout()
        paste = QPushButton('粘贴')
        paste.clicked.connect(self.input.paste)
        actions.addWidget(paste)
        self.action_buttons = []
        for label, action in (('翻译为中文', 'translate'), ('总结要点', 'summarize'), ('润色文字', 'polish')):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, action=action: self.submit(action))
            self.action_buttons.append(button)
            actions.addWidget(button)
        cancel = QPushButton('取消')
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        outer.addLayout(actions)
        self.input.textChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        value = self.input.toPlainText()
        valid = bool(value.strip()) and len(value) <= MAX_TEXT
        for button in self.action_buttons:
            button.setEnabled(valid)
        self.status.setText(f'{len(value)} / {MAX_TEXT} 字符' + ('，请缩短后再发送。' if len(value) > MAX_TEXT else ''))

    def submit(self, action):
        text = self.input.toPlainText()
        if text.strip() and len(text) <= MAX_TEXT:
            if self.c.send_selection(text, action):
                self.accept()
            else:
                self.status.setText('未发送，文字已保留。请检查 AI 设置，或等当前操作完成后重试。')
                self.raise_()
                self.activateWindow()
