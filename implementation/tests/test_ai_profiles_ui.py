"""Profile chooser behavior without keys, network requests, or modal interaction."""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from lumi_friends.ai_profiles_ui import ProfilesWidget


class ProfileFixture:
    def __init__(self):
        self.active_id = 'first'
        self.rows = [{'id': 'first', 'name': 'OpenAI', 'settings': {}},
                     {'id': 'second', 'name': '豆包', 'settings': {}}]
        self.calls = []
        self.fail_switch = False

    def list(self):
        return self.rows

    def switch(self, profile_id):
        self.calls.append(('switch', profile_id))
        if self.fail_switch:
            raise ValueError('无法读取配置')
        self.active_id = profile_id

    def add(self, name):
        self.calls.append(('add', name))
        self.rows.append({'id': 'third', 'name': name, 'settings': {}})
        self.active_id = 'third'

    def rename(self, profile_id, name):
        self.calls.append(('rename', profile_id, name))
        next(row for row in self.rows if row['id'] == profile_id)['name'] = name

    def delete(self, profile_id):
        self.calls.append(('delete', profile_id))
        self.rows = [row for row in self.rows if row['id'] != profile_id]
        self.active_id = self.rows[0]['id']


class ProfilesWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.manager = ProfileFixture()
        self.widget = ProfilesWidget(SimpleNamespace(profiles=self.manager))

    def tearDown(self):
        self.widget.close()
        self.widget.deleteLater()

    def test_refresh_selects_active_profile_without_switching(self):
        self.manager.active_id = 'second'
        self.widget.refresh()
        self.widget.refresh()
        self.assertEqual(self.widget.chooser.currentData(), 'second')
        self.assertEqual(self.manager.calls, [])
        self.assertEqual(self.widget.font().family(), self.app.font().family())

    def test_selection_switches_once_and_failure_restores_previous_profile(self):
        self.widget.chooser.setCurrentIndex(1)
        self.assertEqual(self.manager.calls, [('switch', 'second')])
        self.manager.fail_switch = True
        with patch('lumi_friends.ai_profiles_ui.QMessageBox.warning') as warning:
            self.widget.chooser.setCurrentIndex(0)
        warning.assert_called_once()
        self.assertEqual(self.manager.active_id, 'second')
        self.assertEqual(self.widget.chooser.currentData(), 'second')
        self.assertEqual(self.manager.calls, [('switch', 'second'), ('switch', 'first')])

    def test_canceling_add_rename_or_delete_does_not_mutate_profiles(self):
        with patch('lumi_friends.ai_profiles_ui.QInputDialog.getText', return_value=('ignored', False)):
            self.widget._add()
            self.widget._rename()
        with patch('lumi_friends.ai_profiles_ui.QMessageBox.exec', return_value=QMessageBox.StandardButton.No):
            self.widget._delete()
        self.assertEqual(self.manager.calls, [])
        self.assertEqual(len(self.manager.rows), 2)

    def test_add_rename_and_confirmed_delete_refresh_active_selection(self):
        with patch('lumi_friends.ai_profiles_ui.QInputDialog.getText', return_value=('  本机模型  ', True)):
            self.widget._add()
        self.assertEqual(self.widget.chooser.currentData(), 'third')
        self.assertEqual(self.widget.chooser.currentText(), '本机模型')
        with patch('lumi_friends.ai_profiles_ui.QInputDialog.getText', return_value=('  工作模型  ', True)):
            self.widget._rename()
        self.assertEqual(self.widget.chooser.currentText(), '工作模型')
        with patch('lumi_friends.ai_profiles_ui.QMessageBox.exec', return_value=QMessageBox.StandardButton.Yes):
            self.widget._delete()
        self.assertEqual(self.widget.chooser.currentData(), 'first')
        self.assertEqual(self.manager.calls, [('add', '本机模型'), ('rename', 'third', '工作模型'),
                                             ('delete', 'third')])

    def test_arbitrary_profile_name_is_plain_text_in_delete_confirmation(self):
        name = '<b>AI</b><img src="https://example.invalid/image"> & 本机'
        self.manager.rows[0]['name'] = name
        self.widget.refresh()
        self.assertEqual(self.widget.chooser.currentText(), name)

        def inspect_confirmation(dialog):
            self.assertEqual(dialog.textFormat(), Qt.TextFormat.PlainText)
            self.assertIn(name, dialog.text())
            self.assertEqual(dialog.defaultButton(), dialog.button(QMessageBox.StandardButton.No))
            return QMessageBox.StandardButton.No

        with patch('lumi_friends.ai_profiles_ui.QMessageBox.exec', new=inspect_confirmation):
            self.widget._delete()
        self.assertEqual(self.manager.calls, [])


if __name__ == '__main__':
    unittest.main()
