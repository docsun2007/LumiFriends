"""Small, shared-history conversation window opened beside the desktop companion."""
from datetime import datetime

from PySide6.QtCore import Qt, Signal, QSignalBlocker
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QMenu, QPushButton, QTextEdit,
                              QVBoxLayout, QWidget)

from .behavior import CHARACTERS
from .data import BUNDLE


class ConversationInput(QTextEdit):
    submitted = Signal()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.setAcceptRichText(False)
        self._preedit = ''

    def inputMethodEvent(self, event):
        self._preedit = event.preeditString()
        super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and not self._preedit
                and not event.modifiers() & (Qt.KeyboardModifier.ShiftModifier
                                              | Qt.KeyboardModifier.ControlModifier
                                              | Qt.KeyboardModifier.AltModifier)):
            self.submitted.emit()
            event.accept()
            return
        super().keyPressEvent(event)


def message_name(entry):
    if entry.get('role') == 'user':
        return '你'
    role = entry.get('character', '')
    return CHARACTERS.get(role, {}).get('display_name', '桌宠')


def transcript_text(chat, current_character='penguin'):
    rows = []
    for entry in chat.history:
        stamp = ''
        if at := entry.get('at'):
            try:
                when = datetime.fromisoformat(at.replace('Z', '+00:00')) if isinstance(at,str) else datetime.fromtimestamp(at)
                stamp = when.astimezone().strftime(' · %m-%d %H:%M')
            except (ValueError, TypeError, OverflowError, OSError):
                pass
        kind = ' · 主动问候' if entry.get('kind') == 'proactive' else ''
        if entry.get('status') == 'interrupted':
            kind += ' · 回复未完成'
        rows.append(f"{message_name(entry)}{stamp}{kind}\n{entry.get('content', '')}")
    if chat.partial and not chat.testing:
        role = getattr(chat, 'active_character', current_character)
        name = CHARACTERS.get(role, {}).get('display_name', '桌宠')
        rows.append(f'{name} · 正在回复\n{chat.partial}')
    return '\n\n'.join(rows)


class ChatWindow(QWidget):
    hidden = Signal()

    def __init__(self, controller):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.c = controller
        self.chat = controller.chat
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle('Lumi & Friends · 对话')
        self.resize(410, 610)
        self.setMinimumSize(320, 350)
        self.setStyleSheet('''
            QWidget { background: #f5f8fa; color: #243a47; font-size: 13px; }
            QLabel#role { font-size: 21px; font-weight: 700; color: #244d61; }
            QLabel#hint { color: #5d7480; font-size: 12px; }
            QTextEdit { background: white; border: 1px solid #d5e2e8; border-radius: 10px; padding: 9px; }
            QTextEdit:focus { border: 1px solid #368299; }
            QPushButton { background: #e7eff3; border: 1px solid #ccdee7; border-radius: 7px; padding: 7px 9px; }
            QPushButton:hover { background: #daeaf0; }
            QPushButton:disabled { color: #8597a1; }
            QPushButton#send { background: #245c70; color: white; border-color: #245c70; font-weight: 700; }
        ''')
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 13, 16, 14)
        outer.setSpacing(10)
        header = QHBoxLayout()
        self.portrait = QLabel()
        self.portrait.setFixedSize(65, 70)
        self.portrait.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.portrait)
        titles = QVBoxLayout()
        self.role_label = QLabel(objectName='role')
        self.tagline = QLabel('在这里，慢慢说。', objectName='hint')
        self.tagline.setWordWrap(True)
        titles.addWidget(self.role_label)
        titles.addWidget(self.tagline)
        header.addLayout(titles, 1)
        outer.addLayout(header)
        self.profile_combo = None
        if hasattr(self.c,'profiles'):
            profile_row = QHBoxLayout()
            profile_row.addWidget(QLabel('AI 配置'))
            self.profile_combo = QComboBox()
            self.profile_combo.setAccessibleName('当前 AI 配置')
            self.profile_combo.currentIndexChanged.connect(self.change_profile)
            profile_row.addWidget(self.profile_combo,1)
            outer.addLayout(profile_row)
        self.transcript = QTextEdit(readOnly=True)
        self.transcript.setPlaceholderText('想聊点什么？\n也可以让我在桌面新建一个文本文件。')
        self.transcript.setAccessibleName('和桌宠的聊天记录')
        outer.addWidget(self.transcript, 1)
        self.status = QLabel('', objectName='hint')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        outer.addWidget(self.status)
        self.input = ConversationInput(placeholderText='输入消息… Enter 发送，Shift+Enter 换行')
        self.input.setFixedHeight(77)
        self.input.setAccessibleName('聊天消息')
        self.input.submitted.connect(self.send)
        outer.addWidget(self.input)
        actions = QHBoxLayout()
        file_button = QPushButton('创建桌面文件')
        file_button.clicked.connect(lambda: self.c.create_desktop_file_dialog())
        actions.addWidget(file_button)
        if hasattr(self.c,'open_memory'):
            more = QPushButton('更多')
            menu = QMenu(more)
            for title,callback in [('长期记忆',self.c.open_memory),('快捷启动',self.c.open_shortcuts),
                                   ('处理文字',self.c.open_selection),('编辑环绕按钮',self.c.open_quick_menu_settings),
                                   ('语音设置',self.c.open_voice_settings)]:
                menu.addAction(title,lambda checked=False,fn=callback:fn())
            more.setMenu(menu)
            actions.addWidget(more)
        actions.addStretch(1)
        self.send_button = QPushButton('发送', objectName='send')
        self.send_button.clicked.connect(self.send_or_stop)
        actions.addWidget(self.send_button)
        outer.addLayout(actions)
        if hasattr(self.c,'voice'):
            voice_row = QHBoxLayout()
            self.voice_button = QPushButton('按住说话')
            self.voice_button.pressed.connect(self.c.voice.start_recording)
            self.voice_button.released.connect(self.c.voice.stop_recording)
            voice_row.addWidget(self.voice_button)
            read = QPushButton('朗读上一条')
            read.clicked.connect(self.read_last)
            voice_row.addWidget(read)
            stop = QPushButton('停止语音')
            stop.clicked.connect(self.c.voice.cancel)
            voice_row.addWidget(stop)
            outer.addLayout(voice_row)
            self.c.voice.status_changed.connect(self.status.setText)
        links = QHBoxLayout()
        full = QPushButton('完整聊天记录')
        full.clicked.connect(lambda: self.c.open_center('chat'))
        settings = QPushButton('AI 设置')
        settings.clicked.connect(self.open_settings)
        links.addWidget(full)
        links.addWidget(settings)
        outer.addLayout(links)
        self._text = None
        self._role = None
        self.chat.changed.connect(self.refresh)
        self.chat.chunk.connect(lambda _: self.refresh())
        self.chat.status_changed.connect(self.status.setText)
        self.refresh()

    def change_profile(self):
        if self.profile_combo is not None and self.profile_combo.currentData():
            try:
                self.c.profiles.switch(self.profile_combo.currentData())
            except (ValueError,OSError,KeyError) as exc:
                self.status.setText(str(exc))

    def read_last(self):
        for entry in reversed(self.chat.history):
            if entry.get('role') == 'assistant' and entry.get('status') != 'interrupted':
                self.c.voice.speak(entry['content'],entry['character'])
                return
        self.status.setText('还没有可朗读的回复。')

    def open_settings(self):
        self.c.open_center('settings')
        if self.c.center:
            self.c.center.open_ai_settings()

    def show_near_pet(self):
        self.refresh()
        if not self.chat.busy:
            enabled = self.c.s.get('ai', {}).get('enabled', False)
            self.status.setText('聊天记录保存在本机。' if enabled else 'AI 尚未启用；仍可在本机创建桌面文本文件。')
        pet = self.c.pet.frameGeometry()
        screen = QGuiApplication.screenAt(pet.center()) or QGuiApplication.primaryScreen()
        # Leave room for native frame rounding at fractional desktop scaling.
        area = screen.availableGeometry().adjusted(8, 8, -8, -8)
        # Real native frame dimensions are available after show(), including title bar.
        self.show()
        frame = self.frameGeometry()
        horizontal = max(0,frame.width()-self.width())
        vertical = max(0,frame.height()-self.height())
        width, height = max(1,area.width()-horizontal), max(1,area.height()-vertical)
        self.setMinimumSize(min(320,width),min(350,height))
        self.resize(min(self.width(),width),min(self.height(),height))
        frame = self.frameGeometry()
        x = pet.left() - frame.width() - 12
        if x < area.left():
            x = pet.right() + 12
        x = max(area.left(), min(x, area.right() - frame.width() + 1))
        y = max(area.top(), min(pet.bottom() - frame.height(), area.bottom() - frame.height() + 1))
        self.move(x,y)
        self.raise_()
        self.activateWindow()
        self.input.setFocus(Qt.FocusReason.OtherFocusReason)

    def refresh(self):
        if self.profile_combo is not None:
            rows = self.c.profiles.list()
            items = [(row['name'],row['id']) for row in rows]
            with QSignalBlocker(self.profile_combo):
                previous = [(self.profile_combo.itemText(i),self.profile_combo.itemData(i)) for i in range(self.profile_combo.count())]
                if previous != items:
                    self.profile_combo.clear()
                    for name,identity in items:
                        self.profile_combo.addItem(name,identity)
                self.profile_combo.setCurrentIndex(self.profile_combo.findData(self.c.s['active_ai_profile']))
        role = self.c.behavior.character
        if self._role != role:
            self._role = role
            character = CHARACTERS[role]
            self.role_label.setText(character['display_name'])
            self.setWindowTitle(f"{character['display_name']} · 对话")
            self.tagline.setText({'penguin':'小小好奇心，陪你发现今天的亮点。',
                                 'otter':'不用赶，我陪你把事情慢慢理顺。',
                                 'dragon':'翻开新的一页，一起想清楚。',
                                 'lumi':'留一盏小灯，听你说说今天。'}[role])
            art = QPixmap(str(BUNDLE/character['poses']['idle']['file']))
            self.portrait.setPixmap(art.scaled(65,70,Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
        text = transcript_text(self.chat, role)
        if text != self._text:
            scroll = self.transcript.verticalScrollBar()
            follow = self._text is None or scroll.value() >= scroll.maximum()-5
            old = scroll.value()
            self._text = text
            self.transcript.setPlainText(text)
            scroll.setValue(scroll.maximum() if follow else old)
        self.send_button.setText('停止' if self.chat.busy else '发送')

    def send_or_stop(self):
        if self.chat.busy:
            self.chat.cancel()
        else:
            self.send()

    def send(self):
        text = self.input.toPlainText().strip()
        if not text or self.chat.busy:
            return
        if len(text) > 12000:
            self.status.setText('请输入 12000 字符以内的消息。')
            return
        if self.c.send_chat(text):
            self.input.clear()
            self.input.setFocus()

    def hideEvent(self,event):
        super().hideEvent(event)
        self.hidden.emit()

    def closeEvent(self,event):
        if self.c.exiting:
            event.accept()
        else:
            event.ignore()
            self.hide()
