"""Hover timing, masked geometry, customization and safe local action routing."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QPoint, QRect, QRectF, QSize
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QPlainTextEdit, QWidget

from lumi_friends.quick_menu import (DEFAULT_SLOTS, THEMES, QuickMenu, QuickMenuDialog,
                                     button_rects, slots_for, validate_slots)


class PetFixture(QWidget):
    def __init__(self):
        super().__init__()
        self.resize(300, 300)
        self.move(250, 180)
        self.current_target = QRectF(80, 50, 140, 180)
        self.dragging = False
        self.pressed = None

    def hit_body(self, point):
        return self.current_target.contains(point)


class QuickMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.pet = PetFixture()
        self.pet.show()
        self.events = []
        self.saved = []
        self.c = SimpleNamespace(pet=self.pet,
            s={'quick_menu': {'enabled': True, 'slots': deepcopy(DEFAULT_SLOTS)},
               'window': {'click_through': False}, 'behavior': {'reduce_motion': True}},
            policy=SimpleNamespace(fullscreen=False, locked=False, suspended=False),
            behavior=SimpleNamespace(character='penguin'),
            voice=SimpleNamespace(recording=False), file_dialog=None, action_dialog=None,
            chat_window=None, tool_dialogs={},
            pet_menu=None, tray_menu=None, exiting=False, center=None,
            store=SimpleNamespace(save=lambda: self.saved.append(True)),
            shortcuts=SimpleNamespace(rows=lambda: [{'id': 'user-bound', 'title': '资料夹',
                                                      'target': '/not-opened', 'shortcut_type': 'folder'}]),
            open_chat=lambda: self.events.append('chat'),
            open_center=lambda page: self.events.append(page),
            open_memory=lambda: self.events.append('memory'),
            open_shortcuts=lambda: self.events.append('shortcuts'),
            launch_shortcut=lambda row: self.events.append(('launch', row['id'])))
        self.menu = QuickMenu(self.c)
        self.c.quick_menu = self.menu
        self.menu.timer.stop()
        self.hover = self.pet.mapToGlobal(self.pet.current_target.center().toPoint())

    def tearDown(self):
        self.menu.close()
        self.pet.close()

    def reveal(self, start=100):
        self.menu.poll(start, self.hover)
        self.menu.poll(start+.46, self.hover)
        self.assertTrue(self.menu.isVisible())

    def test_hover_delay_hold_departure_and_reduced_motion(self):
        self.menu.poll(100, self.hover)
        self.menu.poll(100.44, self.hover)
        self.assertFalse(self.menu.isVisible())
        self.menu.poll(100.46, self.hover)
        self.assertTrue(self.menu.isVisible())
        button = self.menu.buttons[0]
        inside = self.menu.mapToGlobal(button.geometry().center())
        self.menu.poll(200, inside)
        self.assertTrue(self.menu.isVisible())
        outside = QPoint(-1000, -1000)
        self.menu.poll(201, outside)
        self.menu.poll(201.34, outside)
        self.assertTrue(self.menu.isVisible())
        self.menu.poll(201.36, outside)
        self.assertFalse(self.menu.isVisible())
        self.assertEqual(self.events, [])

    def test_no_show_during_drag_dialog_recording_or_hidden_state(self):
        visible = SimpleNamespace(isVisible=lambda: True)
        cases = [(self.pet, 'dragging', True, False), (self.pet, 'pressed', QPoint(1, 1), None),
                 (self.c.policy, 'fullscreen', True, False), (self.c.policy, 'locked', True, False),
                 (self.c.policy, 'suspended', True, False), (self.c.voice, 'recording', True, False),
                 (self.c, 'file_dialog', object(), None), (self.c, 'action_dialog', object(), None),
                 (self.c, 'chat_window', visible, None),
                 (self.c, 'tool_dialogs', {'editor': visible}, {})]
        for owner, key, value, restore in cases:
            with self.subTest(key=key):
                self.reveal()
                setattr(owner, key, value)
                self.menu.poll(101, self.hover)
                self.assertFalse(self.menu.isVisible())
                self.menu.poll(102, self.hover)
                self.assertFalse(self.menu.isVisible())
                setattr(owner, key, restore)
        hidden = SimpleNamespace(isVisible=lambda: False)
        self.c.chat_window = hidden
        self.c.tool_dialogs = {'editor': hidden}
        self.assertTrue(self.menu.eligible(), 'Retained hidden dialogs must not block the ring')
        self.pet.hide()
        self.menu.poll(103, self.hover)
        self.assertFalse(self.menu.isVisible())

    def test_six_buttons_fit_all_screen_corners_without_covering_pet(self):
        area = QRect(0, 0, 800, 600)
        for x, y in [(0, 0), (600, 0), (0, 340), (600, 340), (300, 170)]:
            with self.subTest(x=x, y=y):
                body = QRect(x, y, 200, 260)
                rectangles = button_rects(body, area, QSize(120, 38))
                self.assertEqual(len(rectangles), 6)
                for index, rect in enumerate(rectangles):
                    self.assertTrue(area.contains(rect), (body, rect))
                    self.assertFalse(rect.intersects(body), (body, rect))
                    self.assertFalse(any(rect.intersects(other) for other in rectangles[:index]))

    def test_mask_contains_only_enabled_buttons_and_preserves_pet_input(self):
        self.c.s['quick_menu']['slots'][1]['enabled'] = False
        self.reveal()
        self.assertFalse(self.menu.mask().contains(self.menu.mapFromGlobal(self.hover)))
        for index, button in enumerate(self.menu.buttons):
            self.assertEqual(self.menu.mask().contains(button.geometry().center()), index != 1)
        for slot in self.c.s['quick_menu']['slots']:
            slot['enabled'] = False
        self.menu.refresh()
        self.assertFalse(self.menu.isVisible())
        self.menu.poll(201, self.hover)
        self.menu.poll(202, self.hover)
        self.assertFalse(self.menu.isVisible())

    def test_role_colors_and_all_explicit_icons(self):
        for role, colors in THEMES.items():
            self.c.behavior.character = role
            self.menu.refresh()
            self.assertIn(colors[0], self.menu.styleSheet())
            self.assertIn(colors[1], self.menu.styleSheet())
        for icon in ('auto', 'chat', 'book', 'check', 'link', 'note', 'star', 'settings'):
            self.c.s['quick_menu']['slots'][0]['icon'] = icon
            self.menu.refresh()
            self.assertFalse(self.menu.buttons[0].icon().isNull())

    def test_actions_route_only_user_bound_shortcuts(self):
        self.menu.activate(0)
        self.menu.activate(1)
        self.menu.activate(2)
        self.menu.activate(4)
        self.menu.activate(5)
        self.assertEqual(self.events, ['chat', 'focus', 'agenda', 'shortcuts', 'settings'])
        self.c.s['quick_menu']['slots'][4]['target'] = 'user-bound'
        self.menu.activate(4)
        self.assertEqual(self.events[-1], ('launch', 'user-bound'))
        self.c.s['quick_menu']['slots'][4]['target'] = 'unbound.exe'
        self.menu.activate(4)
        self.assertEqual(self.events[-1], 'shortcuts')
        self.c.s['quick_menu']['slots'][0]['action'] = 'memory'
        self.menu.activate(0)
        self.assertEqual(self.events[-1], 'memory')

    def test_note_starts_blank_and_saves_only_after_explicit_save(self):
        self.menu.activate(3)
        dialog = self.menu._notes[3]
        editor = dialog.findChild(QPlainTextEdit)
        self.assertEqual(editor.toPlainText(), '')
        editor.setPlainText('带上我自己准备的资料。')
        self.assertEqual(self.c.s['quick_menu']['slots'][3]['body'], '')
        controls = dialog.findChild(QDialogButtonBox)
        controls.button(QDialogButtonBox.StandardButton.Save).click()
        self.assertEqual(self.c.s['quick_menu']['slots'][3]['body'], '带上我自己准备的资料。')
        self.assertEqual(len(self.saved), 1)
        self.assertFalse(self.menu.eligible())
        dialog.close()
        self.assertFalse(self.menu._notes)

    def test_editor_reorders_hides_icons_bindings_and_cancel(self):
        dialog = QuickMenuDialog(self.c)
        self.assertEqual(dialog.label.text(), '聊天')
        dialog.label.setText('快聊')
        dialog.icon.setCurrentIndex(dialog.icon.findData('star'))
        dialog.slot_enabled.setChecked(False)
        dialog.move_slot(1)
        self.assertEqual(dialog.current, 1)
        self.assertEqual(dialog.label.text(), '快聊')
        dialog.list_widget.setCurrentRow(4)
        dialog.shortcut.setCurrentIndex(dialog.shortcut.findData('user-bound'))
        dialog.save()
        slots = self.c.s['quick_menu']['slots']
        self.assertEqual(slots[0]['action'], 'focus')
        self.assertEqual(slots[1]['label'], '快聊')
        self.assertEqual(slots[1]['icon'], 'star')
        self.assertFalse(slots[1]['enabled'])
        self.assertEqual(slots[4]['target'], 'user-bound')
        self.assertEqual(len(self.saved), 1)
        canceled = QuickMenuDialog(self.c)
        canceled.label.setText('不会保存')
        canceled.reject()
        self.assertNotEqual(self.c.s['quick_menu']['slots'][0]['label'], '不会保存')
        dialog.deleteLater()
        canceled.deleteLater()

    def test_validation_fallback_and_shutdown(self):
        for value in ([], [dict(DEFAULT_SLOTS[0], action='shell')]*6,
                      [dict(DEFAULT_SLOTS[0], enabled='true')]*6,
                      [dict(DEFAULT_SLOTS[0], icon='unknown')]*6):
            with self.assertRaises(ValueError):
                validate_slots(value)
        self.assertEqual(slots_for({'quick_menu': {'slots': []}}), DEFAULT_SLOTS)
        self.menu.timer.start()
        self.menu.open_note(3)
        self.menu.close()
        self.assertFalse(self.menu.timer.isActive())
        self.assertFalse(self.menu._notes)
        self.assertFalse(self.menu.eligible())


if __name__ == '__main__':
    unittest.main()
