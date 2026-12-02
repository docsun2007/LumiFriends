"""Six masked hover shortcuts that leave the pet's own input region untouched."""
from copy import deepcopy
import ctypes
import math
import os
import time

from PySide6.QtCore import QPoint, QRect, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QPainter, QPixmap, QPolygonF, QRegion
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
                              QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                              QListWidget, QMessageBox, QPlainTextEdit,
                              QPushButton, QStyle, QVBoxLayout, QWidget)


ACTION_NAMES = {'chat': '和桌宠聊天', 'focus': '专注计时', 'todos': '日程与待办',
                'weather': '天气与时钟', 'shortcut': '已绑定的快捷入口',
                'note': '本机注意事项', 'memory': '管理长期记忆', 'settings': '设置'}
DEFAULT_SLOTS = [
    {'label': label, 'action': action, 'target': '', 'body': '', 'enabled': True, 'icon': 'auto'}
    for label, action in [('聊天', 'chat'), ('专注', 'focus'), ('待办', 'todos'),
                          ('注意事项', 'note'), ('快捷启动', 'shortcut'), ('设置', 'settings')]]
THEMES = {
    'penguin': ('#fff3cf', '#674a21', '#d6b766', '#ffe6a3'),
    'otter': ('#dff3ef', '#205d59', '#8ec4b9', '#c8e8e1'),
    'dragon': ('#f1e7d9', '#654d37', '#bca184', '#e9d8c0'),
    'lumi': ('#e5f2fc', '#345e79', '#9dc6df', '#d3e9f8'),
}
ICON_NAMES = {'auto': '跟随功能', 'chat': '对话', 'book': '书本', 'check': '完成',
              'link': '链接', 'note': '便签', 'star': '星星', 'settings': '设置'}


def slot_icon(widget, slot, color):
    kind = slot.get('icon', 'auto')
    if kind == 'auto':
        kind = {'chat': 'chat', 'focus': 'check', 'todos': 'check', 'weather': 'star',
                'shortcut': 'link', 'note': 'note', 'memory': 'book', 'settings': 'settings'}[slot['action']]
    if kind == 'star':
        from PySide6.QtCore import QPointF
        pixmap = QPixmap(20, 20)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        points = [QPointF(10 + (8 if i % 2 == 0 else 3.5) * math.cos(-math.pi/2+i*math.pi/5),
                          10 + (8 if i % 2 == 0 else 3.5) * math.sin(-math.pi/2+i*math.pi/5))
                  for i in range(10)]
        painter.drawPolygon(QPolygonF(points))
        painter.end()
        return QIcon(pixmap)
    names = {'chat': 'SP_MessageBoxInformation', 'book': 'SP_FileDialogContentsView',
             'check': 'SP_DialogApplyButton', 'link': 'SP_ArrowForward',
             'note': 'SP_FileIcon', 'settings': 'SP_FileDialogDetailedView'}
    return widget.style().standardIcon(getattr(QStyle.StandardPixmap, names[kind]))


def validate_slots(slots):
    if not isinstance(slots, list) or len(slots) != 6:
        raise ValueError('请配置六个快捷按钮。')
    result = []
    for slot in slots:
        if not isinstance(slot, dict):
            raise ValueError('快捷按钮格式无效。')
        label, action = slot.get('label'), slot.get('action')
        target, body = slot.get('target', ''), slot.get('body', '')
        enabled, icon = slot.get('enabled', True), slot.get('icon', 'auto')
        if (not isinstance(label, str) or not 1 <= len(label.strip()) <= 16
                or any(ord(char) < 32 for char in label) or action not in ACTION_NAMES):
            raise ValueError('按钮名称需要为 1–16 个字符，并选择有效功能。')
        if type(enabled) is not bool or icon not in ICON_NAMES:
            raise ValueError('请选择有效的按钮开关和图标。')
        if (not isinstance(target, str) or not isinstance(body, str)
                or len(body) > 8000 or '\x00' in body or '\x00' in target
                or len(target) > (80 if action == 'note' else 200)):
            raise ValueError('注意事项标题最多 80 字，正文最多 8000 字。')
        result.append(dict(label=label.strip(), action=action,
                           target=target.strip() if action in ('note', 'shortcut') else '',
                           body=body if action == 'note' else '', enabled=enabled, icon=icon))
    return result


def slots_for(settings):
    try:
        return validate_slots(settings.get('quick_menu', {}).get('slots', DEFAULT_SLOTS))
    except (ValueError, TypeError):
        return deepcopy(DEFAULT_SLOTS)


def button_rects(body, area, size=QSize(92, 34)):
    """Place six buttons within a work area without covering the pet's body.

    Prefer a ring. Near an edge, use the closest available outside positions;
    fallback grid candidates keep all six usable even in 800×600 work areas.
    """
    area = QRect(area).adjusted(5, 5, -5, -5)
    body = QRect(body)
    width, height = min(size.width(), area.width()), min(size.height(), area.height())
    gap, cx, cy = 10, body.center().x(), body.center().y()
    preferred = [QPoint(cx-width//2, body.top()-gap-height),
                 QPoint(body.right()+gap, cy-body.height()//4-height//2),
                 QPoint(body.right()+gap, cy+body.height()//4-height//2),
                 QPoint(cx-width//2, body.bottom()+gap),
                 QPoint(body.left()-gap-width, cy+body.height()//4-height//2),
                 QPoint(body.left()-gap-width, cy-body.height()//4-height//2)]

    def clamped(point):
        return QPoint(max(area.left(), min(point.x(), area.right()-width+1)),
                      max(area.top(), min(point.y(), area.bottom()-height+1)))

    candidates = [clamped(point) for point in preferred]
    # Rows and columns aligned with the pet preserve the ring at screen edges.
    xs = [area.left(), area.right()-width+1, body.left()-gap-width, body.right()+gap,
          cx-width//2]
    ys = [area.top(), area.bottom()-height+1, body.top()-gap-height, body.bottom()+gap,
          cy-height//2]
    xs.extend(range(area.left(), area.right()-width+2, width+gap))
    ys.extend(range(area.top(), area.bottom()-height+2, height+gap))
    candidates.extend(clamped(QPoint(x, y)) for x in xs for y in ys)
    result = []
    for desired in preferred:
        rects = [QRect(point, QSize(width, height)) for point in candidates]
        free = [rect for rect in rects if not any(rect.adjusted(-3, -3, 3, 3).intersects(used)
                                                for used in result)]
        clear = [rect for rect in free if not rect.intersects(body.adjusted(-4, -4, 4, 4))]
        options = clear or free or rects
        chosen = min(options, key=lambda rect: (rect.topLeft()-desired).manhattanLength())
        result.append(chosen)
    return result


class QuickMenu(QWidget):
    def __init__(self, controller):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.c = controller
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._candidate_since = None
        self._leave_since = None
        self._role = None
        self._placement = None
        self._slots = []
        self._notes = {}
        self._closed = False
        self.buttons = []
        for index in range(6):
            button = QPushButton(self)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda checked=False, index=index: self.activate(index))
            self.buttons.append(button)
        self.timer = QTimer(self, interval=60)
        self.timer.timeout.connect(self.poll)
        self.refresh()
        self.timer.start()

    def eligible(self):
        c = self.c
        policy = c.policy
        if (self._closed or getattr(c, 'exiting', False) or not c.pet.isVisible()
                or not c.s.get('quick_menu', {}).get('enabled', True)
                or not any(slot['enabled'] for slot in slots_for(c.s))
                or c.pet.dragging or c.pet.pressed is not None
                or c.s.get('window', {}).get('click_through', False)
                or any(getattr(policy, key, False) for key in ('fullscreen', 'locked', 'suspended'))
                or getattr(c, 'file_dialog', None) is not None
                or getattr(c, 'action_dialog', None) is not None
                or bool(getattr(c, 'chat_window', None) and c.chat_window.isVisible())
                or any(dialog.isVisible() for dialog in getattr(c, 'tool_dialogs', {}).values())
                or getattr(getattr(c, 'voice', None), 'recording', False)):
            return False
        for menu in (getattr(c, 'pet_menu', None), getattr(c, 'tray_menu', None)):
            if menu is not None and menu.isVisible():
                return False
        return not any(dialog.isVisible() for dialog in self._notes.values())

    def refresh(self):
        slots = slots_for(self.c.s)
        role = self.c.behavior.character
        if slots != self._slots:
            self._slots = slots
            self._placement = None
            for button, slot in zip(self.buttons, slots):
                button.setText(slot['label'])
                button.setToolTip(slot['label']+' · '+ACTION_NAMES[slot['action']])
                button.setAccessibleName(slot['label'])
                button.setVisible(slot['enabled'])
            self._role = None
        if role != self._role:
            self._role = role
            self._placement = None
            bg, fg, border, hover = THEMES.get(role, THEMES['penguin'])
            self.setStyleSheet(f'QPushButton {{ background: {bg}; color: {fg}; border: 1px solid {border};'
                              f'border-radius: 15px; padding: 5px 8px; }}'
                              f'QPushButton:hover {{ background: {hover}; }}')
            for button, slot in zip(self.buttons, slots):
                button.setIcon(slot_icon(self, slot, fg))
        if not any(slot['enabled'] for slot in slots):
            self.hide()
            return
        if self.isVisible():
            self.position_buttons()

    def position_buttons(self):
        pet = self.c.pet
        placement = (pet.x(), pet.y(), pet.width(), pet.height(), self.font().toString())
        if self._placement == placement:
            return
        body = pet.current_target.toAlignedRect()
        body.moveTopLeft(pet.mapToGlobal(body.topLeft()))
        screen = QGuiApplication.screenAt(body.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        metrics = self.fontMetrics()
        width = max(92, min(164, max(metrics.horizontalAdvance(slot['label']) for slot in self._slots)+44))
        size = QSize(width, max(34, metrics.height()+14))
        rectangles = button_rects(body, area, size)
        bounds = QRect(rectangles[0])
        for rect in rectangles[1:]:
            bounds = bounds.united(rect)
        self.setGeometry(bounds)
        mask = QRegion()
        for button, slot, rect in zip(self.buttons, self._slots, rectangles):
            rect = rect.translated(-bounds.topLeft())
            button.setGeometry(rect)
            button.setText(metrics.elidedText(slot['label'], Qt.TextElideMode.ElideRight, rect.width()-44))
            if slot['enabled']:
                mask |= QRegion(rect)
        self.setMask(mask)
        self._placement = placement

    def poll(self, now=None, position=None):
        now = time.monotonic() if now is None else now
        position = QCursor.pos() if position is None else position
        if not self.eligible():
            self.hide()
            return
        self.refresh()
        body_hover = self.c.pet.hit_body(self.c.pet.mapFromGlobal(position))
        buttons_hover = self.isVisible() and self.mask().contains(self.mapFromGlobal(position))
        if self.isVisible():
            if body_hover or buttons_hover:
                self._leave_since = None
            elif self._leave_since is None:
                self._leave_since = now
            elif now-self._leave_since >= .35:
                self.hide()
        elif body_hover:
            if self._candidate_since is None:
                self._candidate_since = now
            elif now-self._candidate_since >= .45:
                self.position_buttons()
                self.show()
        else:
            self._candidate_since = None

    def hide(self):
        super().hide()
        self._candidate_since = self._leave_since = None

    def nativeEvent(self, event_type, message):
        # Layered Windows tool windows can remain candidates for hit-testing
        # outside their Qt mask. Forward those hits to our underlying pet.
        if os.name == 'nt':
            from ctypes import wintypes
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0084:  # WM_NCHITTEST
                # lParam uses native screen pixels; Qt mapFromGlobal expects
                # device-independent coordinates. Convert in the HWND's own
                # client space, including Qt's configured scale factor.
                user = ctypes.WinDLL('user32', use_last_error=True)
                user.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
                user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
                point = wintypes.POINT(ctypes.c_short(msg.lParam & 0xffff).value,
                                       ctypes.c_short((msg.lParam >> 16) & 0xffff).value)
                bounds = wintypes.RECT()
                if not (user.ScreenToClient(msg.hwnd, ctypes.byref(point))
                        and user.GetClientRect(msg.hwnd, ctypes.byref(bounds))
                        and bounds.right > 0 and bounds.bottom > 0):
                    return super().nativeEvent(event_type, message)
                local = QPoint(math.floor(point.x * self.width() / bounds.right),
                               math.floor(point.y * self.height() / bounds.bottom))
                if not self.mask().contains(local):
                    return True, -1  # HTTRANSPARENT: next window in this thread
        return super().nativeEvent(event_type, message)

    def activate(self, index):
        self.hide()
        slot = slots_for(self.c.s)[index]
        action = slot['action']
        try:
            if action == 'chat':
                self.c.open_chat()
            elif action == 'memory':
                self.c.open_memory()
            elif action == 'note':
                self.open_note(index)
            elif action == 'shortcut':
                entry = next((entry for entry in self.c.shortcuts.rows() if entry['id'] == slot['target']), None)
                if entry is None:
                    self.c.open_shortcuts()
                else:
                    self.c.launch_shortcut(entry)
            else:
                self.c.open_center({'todos': 'agenda'}.get(action, action))
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(getattr(self.c, 'center', None), '快捷入口未打开', str(error))

    def open_note(self, index):
        if index in self._notes:
            self._notes[index].show()
            self._notes[index].raise_()
            return
        slot = slots_for(self.c.s)[index]
        dialog = QDialog(getattr(self.c, 'center', None))
        dialog.setFont(self.font())
        dialog.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        dialog.setWindowTitle('本机注意事项')
        dialog.resize(420, 320)
        layout = QFormLayout(dialog)
        title = QLineEdit(slot['target'] or slot['label'])
        title.setMaxLength(80)
        body = QPlainTextEdit(slot['body'])
        body.setPlaceholderText('在这里写下自己的注意事项。内容只保存在本机。')
        layout.addRow('标题', title)
        layout.addRow('内容', body)
        status = QLabel('')
        status.setTextFormat(Qt.TextFormat.PlainText)
        status.setWordWrap(True)
        layout.addRow(status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText('保存')
        buttons.button(QDialogButtonBox.StandardButton.Close).setText('关闭')
        def save():
            slots = slots_for(self.c.s)
            # A visible note may outlive an edit to that slot's action.
            if slots[index]['action'] != 'note':
                status.setText('这个按钮的功能已经改变，请关闭后重新打开。')
                return
            slots[index].update(target=title.text(), body=body.toPlainText())
            try:
                self.c.s.setdefault('quick_menu', {})['slots'] = validate_slots(slots)
            except ValueError as error:
                status.setText(str(error))
                return
            self.c.store.save()
            status.setText('已保存在本机，不会发送给 AI。')
        buttons.accepted.connect(save)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        self._notes[index] = dialog
        def finished(_):
            self._notes.pop(index, None)
            dialog.deleteLater()
        dialog.finished.connect(finished)
        dialog.show()
        body.setFocus()

    def close_notes(self):
        for dialog in tuple(self._notes.values()):
            dialog.close()
        self._notes.clear()

    def closeEvent(self, event):
        self._closed = True
        self.timer.stop()
        self.close_notes()
        event.accept()


class QuickMenuDialog(QDialog):
    def __init__(self, controller):
        parent = getattr(controller, 'center', None)
        super().__init__(parent)
        if parent is not None:
            self.setFont(parent.font())
        self.c = controller
        self.slots = slots_for(controller.s)
        self.current = -1
        self._loading = False
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle('桌宠悬停快捷菜单')
        self.resize(550, 580)
        layout = QVBoxLayout(self)
        intro = QLabel('鼠标停在桌宠身上片刻，即可显示六个快捷按钮。'
                       '可修改名称和功能；注意事项只保存在本机。')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.enabled = QCheckBox('启用悬停快捷菜单')
        self.enabled.setChecked(controller.s.get('quick_menu', {}).get('enabled', True))
        layout.addWidget(self.enabled)
        self.list_widget = QListWidget()
        for index, slot in enumerate(self.slots):
            self.list_widget.addItem(f'{index+1} · {slot["label"]}')
        layout.addWidget(self.list_widget)
        ordering = QHBoxLayout()
        self.up_button = QPushButton('上移')
        self.down_button = QPushButton('下移')
        self.up_button.clicked.connect(lambda: self.move_slot(-1))
        self.down_button.clicked.connect(lambda: self.move_slot(1))
        ordering.addWidget(self.up_button)
        ordering.addWidget(self.down_button)
        layout.addLayout(ordering)
        form = QFormLayout()
        self.label = QLineEdit()
        self.label.setMaxLength(16)
        self.slot_enabled = QCheckBox('显示这个按钮')
        self.icon = QComboBox()
        for key, name in ICON_NAMES.items():
            self.icon.addItem(name, key)
        self.action = QComboBox()
        for key, name in ACTION_NAMES.items():
            self.action.addItem(name, key)
        self.target = QLineEdit()
        self.target.setMaxLength(80)
        self.shortcut = QComboBox()
        self.shortcut.addItem('打开快捷入口管理', '')
        for entry in controller.shortcuts.rows():
            self.shortcut.addItem(entry['title'], entry['id'])
        self.body = QPlainTextEdit()
        self.body.setPlaceholderText('填写自己的内容。留空时打开一个空白编辑框。')
        self.body.setMaximumHeight(110)
        form.addRow('按钮名称', self.label)
        form.addRow(self.slot_enabled)
        form.addRow('按钮图标', self.icon)
        form.addRow('功能', self.action)
        form.addRow('绑定入口', self.shortcut)
        form.addRow('注意事项标题', self.target)
        form.addRow('注意事项内容', self.body)
        layout.addLayout(form)
        self.status = QLabel('选择已有快捷入口可直接打开；不会执行任意文字命令。')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.controls.button(QDialogButtonBox.StandardButton.Save).setText('保存')
        self.controls.button(QDialogButtonBox.StandardButton.Cancel).setText('取消')
        self.controls.accepted.connect(self.save)
        self.controls.rejected.connect(self.reject)
        layout.addWidget(self.controls)
        self.list_widget.currentRowChanged.connect(self.select_slot)
        self.action.currentIndexChanged.connect(self.action_changed)
        self.list_widget.setCurrentRow(0)

    def store_editor(self):
        action = self.action.currentData()
        self.slots[self.current] = dict(label=self.label.text(), action=action,
                                        target=self.shortcut.currentData() if action == 'shortcut' else self.target.text(),
                                        body=self.body.toPlainText(), enabled=self.slot_enabled.isChecked(),
                                        icon=self.icon.currentData())
        self.list_widget.item(self.current).setText(f'{self.current+1} · {self.label.text()}')

    def select_slot(self, index):
        if index < 0:
            return
        if self.current >= 0:
            self.store_editor()
        self.current = index
        slot = self.slots[index]
        self._loading = True
        self.label.setText(slot['label'])
        self.slot_enabled.setChecked(slot['enabled'])
        self.icon.setCurrentIndex(self.icon.findData(slot['icon']))
        self.action.setCurrentIndex(self.action.findData(slot['action']))
        self.target.setText(slot['target'] if slot['action'] == 'note' else '')
        selected = self.shortcut.findData(slot['target'])
        if selected < 0 and slot['action'] == 'shortcut' and slot['target']:
            self.shortcut.addItem('已移除的入口（请重新选择）', slot['target'])
            selected = self.shortcut.count()-1
        self.shortcut.setCurrentIndex(max(0, selected))
        self.body.setPlainText(slot['body'])
        self._loading = False
        self.action_changed()

    def move_slot(self, direction):
        target = self.current + direction
        if not 0 <= target < 6:
            return
        self.store_editor()
        self.slots[self.current], self.slots[target] = self.slots[target], self.slots[self.current]
        self.current = -1
        with QSignalBlocker(self.list_widget):
            self.list_widget.clear()
            for index, slot in enumerate(self.slots):
                self.list_widget.addItem(f'{index+1} · {slot["label"]}')
            self.list_widget.setCurrentRow(target)
        self.select_slot(target)

    def action_changed(self, *_):
        action = self.action.currentData()
        self.shortcut.setEnabled(action == 'shortcut')
        self.target.setEnabled(action == 'note')
        self.body.setEnabled(action == 'note')

    def save(self):
        self.store_editor()
        try:
            slots = validate_slots(self.slots)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.c.s['quick_menu'] = dict(enabled=self.enabled.isChecked(), slots=slots)
        self.c.store.save()
        menu = getattr(self.c, 'quick_menu', None)
        if menu is not None:
            menu.refresh()
        self.accept()
