"""User-configured application, folder and website shortcuts; never shell commands."""
from pathlib import Path, PureWindowsPath
import re
import subprocess
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                              QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                              QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget)


def validate_shortcut(entry, require_exists=True):
    if not isinstance(entry, dict):
        raise ValueError('快捷入口格式无效。')
    title, target, kind = (entry.get(k) for k in ('title', 'target', 'shortcut_type'))
    if not isinstance(title, str) or not title.strip() or len(title) > 60 or any(ord(c) < 32 for c in title):
        raise ValueError('名称需要是 1–60 个字符。')
    if not isinstance(target, str) or not target or len(target) > 4096 or target != target.strip():
        raise ValueError('请填写完整的目标地址。')
    if any(ord(c) < 32 or ord(c) == 127 for c in target):
        raise ValueError('目标地址不能包含控制字符。')
    if kind == 'url':
        try:
            parts = urlsplit(target)
            port = parts.port
        except ValueError as error:
            raise ValueError('网址格式无效。') from error
        if (parts.scheme not in ('http', 'https') or not parts.hostname or parts.username
                or parts.password or any(c.isspace() for c in target) or '\\' in target):
            raise ValueError('网址须为不含账号密码的 http:// 或 https:// 地址。')
    elif kind in ('app', 'folder'):
        path = Path(target)
        if not (path.is_absolute() or PureWindowsPath(target).is_absolute()) or '"' in target:
            raise ValueError('请选择完整的本地路径，不要填写命令或参数。')
        if kind == 'app' and PureWindowsPath(target).suffix.lower() != '.exe':
            raise ValueError('应用入口只支持 .exe 文件，不接受脚本、快捷方式或命令参数。')
        if require_exists and not (path.is_file() if kind == 'app' else path.is_dir()):
            raise ValueError('目标已不存在，请重新选择应用或文件夹。')
    else:
        raise ValueError('快捷入口类型无效。')
    return dict(title=title.strip(), target=target, shortcut_type=kind)


def parse_launch_request(text):
    if not isinstance(text, str):
        return None
    match = re.fullmatch(r'\s*(?:(?:请|帮我|请帮我)\s*)?(?:打开|启动)\s+(.{1,60}?)\s*[。！!]?\s*', text)
    if not match:
        # Chinese aliases commonly have no separating space.
        match = re.fullmatch(r'\s*(?:(?:请|帮我|请帮我)\s*)?(?:打开|启动)([^\r\n]{1,60}?)\s*[。！!]?\s*', text)
    return match.group(1).strip().strip('“”"') if match else None


class QuickLaunchManager:
    def __init__(self, store):
        self.store = store

    def rows(self):
        return self.store.rows('shortcut')

    def find(self, alias):
        return next((row for row in self.rows() if row['title'].casefold() == alias.strip().casefold()), None)

    def save(self, title, target, kind, item_id=None):
        values = validate_shortcut(dict(title=title, target=target, shortcut_type=kind))
        if any(row['title'].casefold() == values['title'].casefold() and row['id'] != item_id for row in self.rows()):
            raise ValueError('这个快捷入口名称已经存在，请换一个名称。')
        return self.store.put('shortcut', values, item_id)

    def delete(self, item_id):
        if any(row['id'] == item_id for row in self.rows()):
            self.store.delete(item_id)

    def launch(self, entry):
        identity = entry if isinstance(entry, str) else entry.get('id') if isinstance(entry, dict) else None
        current = next((row for row in self.rows() if row['id'] == identity), None)
        if current is None:
            raise ValueError('这个快捷入口已不存在，请重新选择。')
        # A displayed row or confirmation is a snapshot. Never open a target
        # changed after that preview, nor revive an entry deleted elsewhere.
        if isinstance(entry, dict) and any(entry.get(key) != current.get(key)
                                          for key in ('title', 'target', 'shortcut_type')):
            raise ValueError('这个快捷入口已更改，请重新选择并确认目标。')
        values = validate_shortcut(current)
        target = values['target']
        if values['shortcut_type'] == 'app':
            subprocess.Popen([target], shell=False, cwd=str(Path(target).parent))
        else:
            url = QUrl(target) if values['shortcut_type'] == 'url' else QUrl.fromLocalFile(target)
            if not QDesktopServices.openUrl(url):
                raise OSError('系统没有成功打开这个入口。')
        return values['title']


ShortcutsManager = QuickLaunchManager


class ShortcutsDialog(QWidget):
    def __init__(self, controller):
        super().__init__(None, Qt.WindowType.Tool)
        self.c = controller
        self.manager = controller.shortcuts
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle('Lumi & Friends · 快捷入口')
        self.resize(610, 420)
        outer = QVBoxLayout(self)
        hint = QLabel('添加常用应用、文件夹或网页。之后可以在聊天中说“打开 入口名称”。')
        hint.setWordWrap(True)
        outer.addWidget(hint)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _: self.launch_selected())
        outer.addWidget(self.list, 1)
        actions = QHBoxLayout()
        for text, fn in [('添加应用', lambda: self.edit(kind='app')), ('添加文件夹', lambda: self.edit(kind='folder')),
                         ('添加网页', lambda: self.edit(kind='url')), ('编辑', self.edit_selected),
                         ('删除', self.delete_selected), ('打开', self.launch_selected)]:
            button = QPushButton(text)
            button.clicked.connect(lambda checked=False, fn=fn: fn())
            actions.addWidget(button)
        outer.addLayout(actions)
        self.status = QLabel('只打开你保存的入口；不会执行聊天中的任意命令。')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        outer.addWidget(self.status)
        self.refresh()

    def refresh(self):
        self.list.clear()
        for row in self.manager.rows():
            item = QListWidgetItem(f"{row['title']}\n{row['target']}")
            item.setData(Qt.ItemDataRole.UserRole, row)
            self.list.addItem(item)

    def selected(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def edit_selected(self):
        if row := self.selected():
            self.edit(row, row['shortcut_type'])

    def edit(self, row=None, kind='app'):
        dialog = QDialog(self)
        dialog.setWindowTitle('编辑快捷入口' if row else '添加快捷入口')
        dialog.resize(540, 160)
        form = QFormLayout(dialog)
        name = QLineEdit(row['title'] if row else '')
        target = QLineEdit(row['target'] if row else '')
        target.setPlaceholderText('https://example.com' if kind == 'url' else '选择完整路径')
        form.addRow('入口名称', name)
        line = QHBoxLayout()
        line.addWidget(target)
        if kind != 'url':
            choose = QPushButton('选择…')
            def browse():
                value = (QFileDialog.getOpenFileName(dialog, '选择应用', '', 'Windows 应用 (*.exe)')[0]
                         if kind == 'app' else QFileDialog.getExistingDirectory(dialog, '选择文件夹'))
                if value:
                    target.setText(value)
                    if not name.text():
                        name.setText(Path(value).stem if kind == 'app' else Path(value).name)
            choose.clicked.connect(browse)
            line.addWidget(choose)
        form.addRow('目标', line)
        error = QLabel('')
        error.setWordWrap(True)
        error.setTextFormat(Qt.TextFormat.PlainText)
        form.addRow(error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        def save():
            try:
                self.manager.save(name.text(), target.text(), kind, row['id'] if row else None)
            except (OSError, ValueError) as exc:
                error.setText(str(exc))
                return
            dialog.accept()
        buttons.accepted.connect(save)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def delete_selected(self):
        if row := self.selected():
            self.manager.delete(row['id'])
            self.refresh()

    def launch_selected(self):
        if row := self.selected():
            try:
                self.manager.launch(row)
                self.status.setText(f"已打开 {row['title']}。")
            except (ValueError, OSError) as error:
                self.status.setText(str(error))

    def closeEvent(self, event):
        self.hide()
        event.accept()
