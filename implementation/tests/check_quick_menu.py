"""Actual Controller + Qt hover-ring screenshots; use Windows Qt for native masks."""
import argparse
import ctypes
import json
from pathlib import Path
import sys
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from check_companion_flow import body_point, controller
from lumi_friends.quick_menu import QuickMenuDialog


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path, default=Path('reports/v1.1.0/quick-menu-wine-qt'))
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory(prefix='Lumi-quick-menu-') as root:
        c = controller(app, Path(root))
        try:
            c.quick_menu.timer.stop()
            screen = QGuiApplication.primaryScreen()
            area = screen.availableGeometry()
            c.pet.move(area.center()-c.pet.rect().center())
            c.pet.anchored = c.pet.pos()
            for role in ('penguin', 'otter', 'dragon', 'lumi'):
                c.switch_role(role)
                c.behavior.action = None
                c.pet.bubble_until = 0
                c.pet.update()
                c.quick_menu.hide()
                QTest.qWait(100)
                point = c.pet.mapToGlobal(body_point(c.pet))
                c.quick_menu.poll(100, point)
                c.quick_menu.poll(100.46, point)
                QTest.qWait(100)
                assert c.quick_menu.isVisible()
                assert not c.quick_menu.mask().contains(c.quick_menu.mapFromGlobal(point))
                bounds = c.pet.geometry().united(c.quick_menu.geometry()).adjusted(-12, -12, 12, 12)
                bounds = bounds.intersected(area)
                image = screen.grabWindow(0, bounds.x(), bounds.y(), bounds.width(), bounds.height())
                assert not image.isNull()
                assert image.save(str(args.evidence/f'ring-{role}.png'))
            if app.platformName() == 'windows':
                user = ctypes.WinDLL('user32', use_last_error=True)
                from ctypes import wintypes
                user.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                user.SendMessageW.restype = ctypes.c_ssize_t
                coordinate = (point.x() & 0xffff) | ((point.y() & 0xffff) << 16)
                assert user.SendMessageW(int(c.quick_menu.winId()), 0x0084, 0, coordinate) == -1
                taps = QSignalSpy(c.pet.interaction)
                chats = QSignalSpy(c.pet.chat_requested)
                user.SetCursorPos(point.x(), point.y())
                QTest.qWait(80)
                user.mouse_event(0x0002, 0, 0, 0, 0)
                user.mouse_event(0x0004, 0, 0, 0, 0)
                QTest.qWait(QApplication.doubleClickInterval()+100)
                assert taps.count() == 1, 'Native single click must reach the pet through the ring'
                c.behavior.action = None
                c.pet.update()
                QTest.qWait(100)
                point = c.pet.mapToGlobal(body_point(c.pet))
                user.SetCursorPos(point.x(), point.y())
                for _ in range(2):
                    user.mouse_event(0x0002, 0, 0, 0, 0)
                    user.mouse_event(0x0004, 0, 0, 0, 0)
                    QTest.qWait(80)
                QTest.qWait(QApplication.doubleClickInterval()+100)
                assert chats.count() == 1 and taps.count() == 1, 'Native double click must open chat only'
                c.quick_menu.poll(200, point)
                assert not c.quick_menu.isVisible(), 'Ring must hide while mini chat is visible'
                c.quick_menu.poll(201, point)
                assert not c.quick_menu.isVisible(), 'Hovering the pet must not cover chat controls'
                c.chat_window.hide()
                c.behavior.action = None
                c.pet.update()
                QTest.qWait(100)
                point = c.pet.mapToGlobal(body_point(c.pet))
                c.quick_menu.poll(202, point)
                c.quick_menu.poll(202.46, point)
                assert c.quick_menu.isVisible()
                before = c.pet.pos()
                user.SetCursorPos(point.x(), point.y())
                user.mouse_event(0x0002, 0, 0, 0, 0)
                QTest.qWait(80)
                user.SetCursorPos(point.x()-50, point.y()-40)
                QTest.qWait(80)
                user.mouse_event(0x0004, 0, 0, 0, 0)
                QTest.qWait(100)
                assert c.pet.pos() != before and not c.pet.dragging, 'Native drag must move the pet'
                c.behavior.action = None
                c.pet.update()
                QTest.qWait(100)
                point = c.pet.mapToGlobal(body_point(c.pet))
                user.SetCursorPos(point.x(), point.y())
                user.mouse_event(0x0008, 0, 0, 0, 0)
                user.mouse_event(0x0010, 0, 0, 0, 0)
                QTest.qWait(100)
                assert c.pet_menu.isVisible(), 'Native right click must keep the pet menu'
                c.pet_menu.close()
            QTest.mouseClick(c.quick_menu.buttons[0], Qt.MouseButton.LeftButton)
            assert c.chat_window.isVisible()
            c.quick_menu.poll(203, point)
            assert not c.quick_menu.isVisible()
            c.chat_window.hide()
            c.quick_menu.open_note(3)
            assert c.quick_menu._notes[3].isVisible()
            c.quick_menu.close_notes()
            assert not c.quick_menu._notes
            editor = QuickMenuDialog(c)
            c.tool_dialogs['quick-menu-regression'] = editor
            editor.show()
            QTest.qWait(100)
            c.quick_menu.poll(204, point)
            c.quick_menu.poll(205, point)
            assert not c.quick_menu.isVisible(), 'Tool editors must keep the ring hidden'
            assert editor.grab().save(str(args.evidence/'quick-menu-editor.png'))
            editor.close()
        finally:
            c.shutdown()
        assert not c.quick_menu.timer.isActive()
    result = dict(status='PASS', platform=sys.platform, qt_platform=app.platformName(),
                  roles=4, masked_pet_input=True, chat_button=True, close_notes=True,
                  native_mouse_gestures=app.platformName() == 'windows',
                  chat_and_tool_dialog_suppression=True,
                  explicit_shutdown=True, native_windows_validation=False)
    (args.evidence/'result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
