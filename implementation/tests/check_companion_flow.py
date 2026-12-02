"""Source Qt integration for gestures, shared chat, local tasks and proactive bubbles.

Run from implementation with PYTHONPATH=src and QT_QPA_PLATFORM=offscreen.
The HTTP responder is a local fixture. Desktop writes use an isolated temporary
directory; no user Desktop files or external AI services are accessed.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
import json
import logging
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from check_qt import CompatibleHandler, until
from lumi_friends.app import Controller, SingleInstance
from lumi_friends.behavior import CHARACTERS
from lumi_friends.data import init_logging
from lumi_friends.windows import Foreground


DAY = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def controller(app, root):
    instance = SingleInstance(root)
    assert instance.acquire('show')
    c = Controller(app, root, instance, SimpleNamespace(developer=False, background=False, center=True))
    c.timer.stop()
    c.weather.poll.stop()
    c.s['behavior']['automatic_walk'] = False
    c.s['behavior']['easter_eggs_enabled'] = False
    c.behavior.action = None
    c.pet.bubble_until = 0
    c.center.hide()
    c.show_pet()
    QTest.qWait(100)
    return c


def body_point(pet):
    r = pet.current_target
    point = QPoint(round(r.x()+.57*r.width()), round(r.y()+.54*r.height()))
    assert pet.hit_body(point), 'Expected opaque body hit point'
    return point


def capture(widget, evidence, name):
    QTest.qWait(70)
    path = evidence/f'{name}.png'
    assert widget.grab().save(str(path)), path


def accelerated_tick(c):
    c.last_tick = time.monotonic() - 1
    c.tick()


def verify(c, evidence, desktop):
    pet = c.pet
    tapped, menus, chats = QSignalSpy(pet.interaction), QSignalSpy(pet.menu_requested), QSignalSpy(pet.chat_requested)
    point = body_point(pet)
    QTest.mouseClick(pet, Qt.MouseButton.LeftButton, pos=point)
    QTest.qWait(QApplication.doubleClickInterval()+70)
    assert tapped.count() == 1 and chats.count() == 0 and menus.count() == 0
    assert pet.bubble_text
    c.behavior.action = None
    QTest.qWait(70)
    point = body_point(pet)
    # A real double-click comprises the first click followed by the double-click
    # event and final release; this checks cancellation of the pending tap timer.
    QTest.mouseClick(pet, Qt.MouseButton.LeftButton, pos=point)
    QTest.mouseDClick(pet, Qt.MouseButton.LeftButton, pos=point)
    QTest.mouseRelease(pet, Qt.MouseButton.LeftButton, pos=point)
    QTest.qWait(QApplication.doubleClickInterval()+70)
    assert chats.count() == 1 and tapped.count() == 1 and menus.count() == 0
    assert c.chat_window.isVisible() and not c.pet_menu.isVisible()
    assert c.chat_window.input.hasFocus()
    c.chat_window.close()
    assert not c.chat_window.isVisible() and not c.exiting and pet.isVisible()
    QTest.mouseClick(pet, Qt.MouseButton.RightButton, pos=body_point(pet))
    assert menus.count() == 1 and c.pet_menu.isVisible()
    c.pet_menu.close()
    c.behavior.action = None
    QTest.qWait(70)
    before, point = pet.pos(), body_point(pet)
    QTest.mousePress(pet, Qt.MouseButton.LeftButton, pos=point)
    QTest.mouseMove(pet, point-QPoint(50, 40), delay=80)
    assert pet.dragging
    QTest.mouseRelease(pet, Qt.MouseButton.LeftButton, pos=point-QPoint(50, 40))
    assert not pet.dragging and pet.pos() != before and c.s['position']
    QTest.qWait(QApplication.doubleClickInterval()+70)
    assert tapped.count() == 1
    c.behavior.action = None
    c.open_chat()

    with ThreadingHTTPServer(('127.0.0.1', 0), CompatibleHandler) as server:
        server.calls = []
        server.allow_delayed = threading.Event()
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            c.s['ai'].update(enabled=True, provider='local', model='local-fixture-only', stream=True,
                             base_url=f'http://127.0.0.1:{server.server_port}/v1')
            c.chat_window.input.setPlainText('请陪我想一个今天的小目标。')
            QTest.keyClick(c.chat_window.input, Qt.Key.Key_Return)
            until(lambda: not c.chat.busy)
            assert len(server.calls) == 1
            assert c.chat.history[-1]['content'] == '夹具回复'
            assert c.chat.history[-1]['character'] == 'penguin'
            assert pet.bubble_text == '夹具回复'
            assert c.chat_window.input.toPlainText() == ''
            c.open_center('chat')
            assert c.center.transcript.toPlainText() == c.chat_window.transcript.toPlainText()
            capture(c.chat_window, evidence, 'mini-chat-nori')
            c.switch_role('lumi')
            assert c.chat_window.role_label.text() == CHARACTERS['lumi']['display_name']
            c.center.chat_input.setPlainText('把这个目标拆成两个小步骤吧。')
            QTest.keyClick(c.center.chat_input, Qt.Key.Key_Return)
            until(lambda: not c.chat.busy)
            assert len(server.calls) == 2
            assert 'Lumi' in server.calls[-1]['messages'][0]['content']
            assert c.chat.history[-1]['character'] == 'lumi'
            assert c.center.transcript.toPlainText() == c.chat_window.transcript.toPlainText()
            assert 'Nori' in c.center.transcript.toPlainText() and 'Lumi' in c.center.transcript.toPlainText()
            capture(c.center, evidence, 'shared-chat-history')
            capture(c.chat_window, evidence, 'mini-chat-lumi')

            # Local requests operate even with AI disabled and cannot write until
            # the user confirms the reviewed filename and content in the dialog.
            c.s['ai']['enabled'] = False
            with patch('lumi_friends.app.desktop_directory', return_value=desktop):
                c.chat_window.input.setPlainText('在桌面创建 旅行清单.txt，内容：带上雨伞\n记得水杯')
                QTest.keyClick(c.chat_window.input, Qt.Key.Key_Return)
                assert c.file_dialog and not (desktop/'旅行清单.txt').exists()
                capture(c.file_dialog, evidence, 'file-confirmation')
                controls = c.file_dialog.findChild(QDialogButtonBox)
                QTest.mouseClick(controls.button(QDialogButtonBox.StandardButton.Save), Qt.MouseButton.LeftButton)
                assert c.file_dialog is None
                assert (desktop/'旅行清单.txt').read_text(encoding='utf-8') == '带上雨伞\n记得水杯'
                assert '已在桌面创建' in c.chat.history[-1]['content']
                c.chat_window.input.setPlainText('在桌面新建 取消.txt，内容：不会写入')
                QTest.keyClick(c.chat_window.input, Qt.Key.Key_Return)
                assert c.file_dialog and not (desktop/'取消.txt').exists()
                controls = c.file_dialog.findChild(QDialogButtonBox)
                QTest.mouseClick(controls.button(QDialogButtonBox.StandardButton.Cancel), Qt.MouseButton.LeftButton)
                assert c.file_dialog is None and not (desktop/'取消.txt').exists()
                assert '已取消' in c.chat.history[-1]['content']
            assert len(server.calls) == 2
        finally:
            server.allow_delayed.set()
            server.shutdown()

    c.center.hide()
    c.chat_window.hide()
    c.pet_menu.close()
    c.pet.bubble_until = 0
    c.behavior.action = None
    c.s['companion']['enabled'] = True
    c.s['companion']['frequency'] = 'moderate'

    def gated(change, undo):
        count = len(c.chat.history)
        c.companion.remaining = .5
        c.pet.bubble_until = 0
        change()
        accelerated_tick(c)
        assert len(c.chat.history) == count
        assert c.companion.remaining == .5
        undo()

    gated(lambda: c.s['companion'].update(enabled=False), lambda: c.s['companion'].update(enabled=True))
    gated(lambda: c.s.update(quiet=True), lambda: c.s.update(quiet=False))
    gated(lambda: c.s.update(paused=True), lambda: c.s.update(paused=False))
    gated(lambda: c.s.update(bubble=False), lambda: c.s.update(bubble=True))
    gated(lambda: setattr(c.policy, 'user', True), lambda: setattr(c.policy, 'user', False))
    gated(lambda: c.focus.start(), lambda: c.focus.stop())
    gated(lambda: setattr(c.chat, 'busy', True), lambda: setattr(c.chat, 'busy', False))
    # Opening chat deliberately resets the timer, so set the due time afterward.
    c.open_chat()
    gated(lambda: None, lambda: c.chat_window.hide())
    with patch('lumi_friends.app.foreground', return_value=Foreground(desktop=False, fullscreen=True)):
        gated(lambda: None, lambda: None)
    with patch('lumi_friends.app.idle_seconds', return_value=1000):
        gated(lambda: None, lambda: None)
    with patch('lumi_friends.app.local_time', return_value=DAY.replace(hour=23)):
        gated(lambda: None, lambda: None)

    c.pet.bubble_until = 0
    c.companion.remaining = .5
    before = len(c.chat.history)
    accelerated_tick(c)
    assert len(c.chat.history) == before+1
    assert c.chat.history[-1]['kind'] == 'proactive'
    assert c.pet.bubble_text == c.chat.history[-1]['content']
    assert 2700 <= c.companion.remaining <= 5400
    c.pet.update()
    capture(c.pet, evidence, 'proactive-bubble')
    assert not c.pet.bubble_rect.isEmpty()
    QTest.mouseClick(c.pet, Qt.MouseButton.LeftButton, pos=c.pet.bubble_rect.center().toPoint())
    assert c.chat_window.isVisible()
    assert c.chat.history[-1]['content'] in c.chat_window.transcript.toPlainText()
    capture(c.chat_window, evidence, 'proactive-reply-window')
    return list(c.chat.history)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path, default=Path('reports/evidence/companion'))
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    summary = dict(status='PASS', platform=sys.platform, qt_platform=app.platformName(),
                   single_click=True, double_click_chat=True, right_click_menu=True, drag=True,
                   shared_history=True, local_mock_ai_requests=2, role_switch=True,
                   file_preview_before_write=True, file_cancel=True,
                   proactive_gates=11, proactive_bubble_reply=True,
                   history_survives_controller_restart=True, explicit_exit=True,
                   native_windows_validation=False, external_ai_validation=False)
    with tempfile.TemporaryDirectory(prefix='Lumi-聊天验收-') as temp, ExitStack() as stack:
        root = Path(temp)
        desktop = root/'临时桌面'
        desktop.mkdir()
        init_logging(root)
        # Windows cannot remove the temporary diagnostics file while its
        # logging handler is open. Close it before TemporaryDirectory exits.
        stack.callback(logging.shutdown)
        stack.enter_context(patch('lumi_friends.app.local_time', return_value=DAY))
        stack.enter_context(patch('lumi_friends.app.idle_seconds', return_value=0))
        stack.enter_context(patch('lumi_friends.app.foreground', return_value=Foreground(desktop=True)))
        c = controller(app, root)
        try:
            history = verify(c, args.evidence, desktop)
        finally:
            c.shutdown()
        assert not c.pet.isVisible() and not c.chat_window.isVisible()
        restarted = controller(app, root)
        try:
            assert restarted.chat.history == history
            restarted.open_chat()
            capture(restarted.chat_window, args.evidence, 'history-after-restart')
            assert '旅行清单.txt' in restarted.chat_window.transcript.toPlainText()
            assert not restarted.chat._context
        finally:
            restarted.shutdown()
    (args.evidence/'result.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
