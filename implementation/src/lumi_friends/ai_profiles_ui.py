"""Small profile chooser embedded in the existing AI settings form."""
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QInputDialog, QLabel,
                              QMessageBox, QPushButton, QVBoxLayout, QWidget)


class ProfilesWidget(QWidget):
    """Manage saved services without exposing their stored credentials."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.c = controller
        self.profiles = controller.profiles
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        row = QHBoxLayout()
        label = QLabel('AI 配置')
        self.chooser = QComboBox()
        self.chooser.setAccessibleName('选择已保存的 AI 配置')
        self.chooser.setMinimumContentsLength(12)
        label.setBuddy(self.chooser)
        row.addWidget(label)
        row.addWidget(self.chooser, 1)
        self.add_button = QPushButton('新建')
        self.rename_button = QPushButton('重命名')
        self.delete_button = QPushButton('删除')
        for button in (self.add_button, self.rename_button, self.delete_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.hint = QLabel('每个配置分别保存服务地址、模型和密钥。切换后开始新的 AI 上下文，聊天记录仍会保留。')
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.chooser.currentIndexChanged.connect(self._switch)
        self.add_button.clicked.connect(self._add)
        self.rename_button.clicked.connect(self._rename)
        self.delete_button.clicked.connect(self._delete)
        self.refresh()

    def refresh(self):
        profiles = self.profiles.list()
        with QSignalBlocker(self.chooser):
            self.chooser.clear()
            for profile in profiles:
                self.chooser.addItem(profile['name'], profile['id'])
            index = self.chooser.findData(self.profiles.active_id)
            self.chooser.setCurrentIndex(index)
        selected = self.chooser.currentData() is not None
        self.rename_button.setEnabled(selected)
        self.delete_button.setEnabled(selected)

    def _problem(self, title, error):
        # Manager errors describe an operation, never an API key.
        QMessageBox.warning(self, title, str(error))

    def _switch(self, index):
        profile_id = self.chooser.itemData(index) if index >= 0 else None
        if profile_id is None or profile_id == self.profiles.active_id:
            return
        try:
            self.profiles.switch(profile_id)
        except (OSError, ValueError, KeyError) as exc:
            self._problem('无法切换 AI 配置', exc)
        self.refresh()

    def _add(self):
        name, accepted = QInputDialog.getText(self, '新建 AI 配置',
                                             '配置名称，例如「豆包」或「本机模型」')
        if not accepted:
            return
        try:
            self.profiles.add(name.strip())
        except (OSError, ValueError, KeyError) as exc:
            self._problem('无法新建 AI 配置', exc)
        self.refresh()

    def _rename(self):
        profile_id = self.chooser.currentData()
        if profile_id is None:
            return
        name, accepted = QInputDialog.getText(self, '重命名 AI 配置', '配置名称',
                                             text=self.chooser.currentText())
        if not accepted:
            return
        try:
            self.profiles.rename(profile_id, name.strip())
        except (OSError, ValueError, KeyError) as exc:
            self._problem('无法重命名 AI 配置', exc)
        self.refresh()

    def _delete(self):
        profile_id = self.chooser.currentData()
        if profile_id is None:
            return
        question = QMessageBox(self)
        question.setIcon(QMessageBox.Icon.Question)
        question.setWindowTitle('删除 AI 配置')
        question.setTextFormat(Qt.TextFormat.PlainText)
        question.setText(f'删除「{self.chooser.currentText()}」及其保存的密钥？聊天记录会保留。')
        question.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        question.setDefaultButton(QMessageBox.StandardButton.No)
        if question.exec() != QMessageBox.StandardButton.Yes:
            return
        try:
            self.profiles.delete(profile_id)
        except (OSError, ValueError, KeyError) as exc:
            self._problem('无法删除 AI 配置', exc)
        self.refresh()
