"""Qt integration of opt-in productivity features using an intercepted AI transport.

Run from implementation with src/tests on sys.path. All content uses a temporary
profile; HTTP and OS launch boundaries are fixtures. Native microphone capture,
global selected-text capture and live provider availability are not asserted.
"""
import argparse
from contextlib import ExitStack
import json
import logging
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QDialogButtonBox, QMessageBox

from check_companion_flow import DAY, capture, controller
from lumi_friends.data import Store, init_logging
from lumi_friends.windows import Foreground


class RecordingHttp:
    def __init__(self):
        self.calls = []
        self.cancelled = []

    def request(self, key, url, complete, **kwargs):
        self.calls.append(dict(url=url, complete=complete, **kwargs))

    def cancel(self, key):
        self.cancelled.append(key)

    def answer(self, text='本机测试回复', index=-1):
        wire = json.dumps({'choices':[{'message':{'content':text}}]}).encode()
        self.calls[index]['complete'](wire, 200, '', None)

    def body(self):
        return json.dumps(self.calls[-1]['body'], ensure_ascii=False)


def click(button):
    point = QPoint(8, button.height()//2) if isinstance(button, QCheckBox) else button.rect().center()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=point)
    QTest.qWait(25)


def send(c, text):
    c.open_chat()
    c.chat_window.input.setPlainText(text)
    QTest.keyClick(c.chat_window.input, Qt.Key.Key_Return)
    QTest.qWait(25)
    assert not c.chat_window.input.toPlainText(), 'Expected accepted input to clear'


def choose(combo, key):
    combo.setFocus()
    QTest.keyClick(combo, key)
    QTest.qWait(35)


def confirm_action(c, accepted):
    dialog = c.action_dialog
    assert dialog is not None and dialog.isVisible(), 'Expected visible action confirmation'
    click(dialog.button(QMessageBox.StandardButton.Ok if accepted else QMessageBox.StandardButton.Cancel))
    assert c.action_dialog is None


def accept_memory_delete():
    # Keep the QMessageBox wrapper alive while obtaining and clicking its child.
    # QMessageBox.question creates its dialog in C++, without a Python owner.
    dialog = QApplication.activeModalWidget()
    assert isinstance(dialog, QMessageBox) and dialog.windowTitle() == '删除记忆'
    click(dialog.button(QMessageBox.StandardButton.Yes))


def verify(c, evidence, root):
    http = RecordingHttp()
    c.chat.http = http
    c.open_chat()
    c.open_center('settings')
    c.center.open_ai_settings()
    c.s['ai'].update(enabled=True, provider='local', model='first-fixture', stream=False,
                     base_url='http://127.0.0.1:15551/v1')
    c.profiles.save_active()
    c.profiles.rename(c.profiles.active_id, '工作模型')
    first_id = c.profiles.active_id
    second_id = c.profiles.add('本机写作', dict(enabled=True, provider='local', stream=False,
                                              model='second-fixture', base_url='http://127.0.0.1:15552/v1'))
    c.profiles.switch(first_id)
    c.profiles.credential.set('fixture-not-a-real-key', False)
    send(c, '第一项配置的私有消息')
    assert c.chat.busy and http.calls[-1]['token'] == 'fixture-not-a-real-key'
    choose(c.chat_window.profile_combo, Qt.Key.Key_End)
    assert c.profiles.active_id == second_id and not c.chat.busy
    assert c.center.profiles_widget.chooser.currentData() == second_id
    assert c.chat.history[-1]['content'] == '第一项配置的私有消息'
    http.answer('不应出现的迟到回复', 0)
    assert '不应出现的迟到回复' not in c.chat_window.transcript.toPlainText()
    send(c, '第二项配置你好')
    assert '第一项配置的私有消息' not in http.body()
    assert http.calls[-1]['token'] is None
    http.answer()
    choose(c.center.profiles_widget.chooser, Qt.Key.Key_Home)
    assert c.profiles.active_id == first_id
    assert c.chat_window.profile_combo.currentData() == first_id
    assert not c.chat._context and len(c.chat.history) == 3
    capture(c.center, evidence, 'saved-ai-profiles')

    calls = len(http.calls)
    c.s['ai']['enabled'] = False
    c.profiles.save_active()
    send(c, '20分钟后提醒我检查资料')
    assert not c.store.rows('event')
    capture(c.action_dialog, evidence, 'reminder-confirmation')
    confirm_action(c, False)
    assert not c.store.rows('event')
    send(c, '20分钟后提醒我检查资料')
    confirm_action(c, True)
    assert len(c.store.rows('event')) == 1 and c.store.rows('event')[0]['chat_reminder']
    send(c, '添加待办：检查交付文件')
    assert not c.store.rows('task')
    confirm_action(c, True)
    assert c.store.rows('task')[0]['title'] == '检查交付文件'
    send(c, '完成待办：检查交付文件')
    assert not c.store.rows('task')[0]['done']
    confirm_action(c, False)
    assert not c.store.rows('task')[0]['done']
    send(c, '完成待办：检查交付文件')
    confirm_action(c, True)
    assert c.store.rows('task')[0]['done']
    send(c, '陪我专注25分钟')
    assert not c.focus.running
    confirm_action(c, False)
    assert not c.focus.running
    send(c, '陪我专注25分钟')
    confirm_action(c, True)
    assert c.focus.running and c.focus.state['total'] == 25*60
    send(c, '暂停专注')
    assert c.focus.running
    confirm_action(c, True)
    assert not c.focus.running and c.focus.active
    send(c, '继续专注')
    confirm_action(c, True)
    assert c.focus.running
    c.focus.stop()
    assert len(http.calls) == calls, 'Local actions must not contact an AI provider'

    memory_text = '我喜欢先看结论再看具体细节。'
    assert not c.memory.enabled
    send(c, '记住：'+memory_text)
    draft = c.tool_dialogs['memory-draft']
    assert not c.memory.rows() and draft.editor.toPlainText() == memory_text
    capture(draft, evidence, 'memory-review-before-save')
    click(draft.controls.button(QDialogButtonBox.StandardButton.Save))
    assert len(c.memory.rows()) == 1 and not c.memory.enabled
    c.s['ai']['enabled'] = True
    c.profiles.save_active()
    send(c, '说明一下下一步')
    assert memory_text not in http.body()
    http.answer()
    click(draft.enabled)
    assert c.memory.enabled and not c.chat._context, (c.memory.enabled, draft.enabled.isChecked(), c.chat._context)
    send(c, '继续聊聊')
    assert memory_text in http.body()
    http.answer('我记得：'+memory_text)
    assert c.chat._context
    click(draft.enabled)
    assert not c.memory.enabled and not c.chat._context
    send(c, '现在不要附带记忆')
    assert memory_text not in http.body()
    http.answer()
    click(draft.enabled)
    send(c, '删除前的进行中请求')
    assert c.chat.busy
    QTimer.singleShot(30, accept_memory_delete)
    click(draft.delete_button)
    assert not c.memory.rows() and not c.chat.busy and not c.chat._context
    http.answer('应忽略的已删除记忆回复')
    assert '应忽略的已删除记忆回复' not in c.chat_window.transcript.toPlainText()
    c.memory.save('记忆备份样本', included=False)
    draft.close()

    c.shortcuts.save('资料夹', str(root), 'folder')
    calls = len(http.calls)
    with patch('lumi_friends.shortcuts.QDesktopServices.openUrl', return_value=True) as launched:
        send(c, '打开 资料夹')
        assert launched.call_count == 0
        capture(c.action_dialog, evidence, 'shortcut-confirmation')
        confirm_action(c, False)
        assert launched.call_count == 0
        send(c, '打开 资料夹')
        confirm_action(c, True)
        assert launched.call_count == 1 and Path(launched.call_args.args[0].toLocalFile()) == root
    assert len(http.calls) == calls

    selected = 'Selected text is reviewed before sending.'
    c.open_selection(selected)
    selection = c.tool_dialogs['selection']
    assert len(http.calls) == calls and selection.input.toPlainText() == selected
    capture(selection, evidence, 'selection-preview')
    selection.reject()
    assert len(http.calls) == calls
    c.open_selection(selected)
    click(c.tool_dialogs['selection'].action_buttons[0])
    assert len(http.calls) == calls+1 and selected in http.body()
    assert '翻译为简体中文' in http.body()
    http.answer('选中文字测试回复')
    calls = len(http.calls)
    c.chat_window.input.setPlainText('原来尚未发送的草稿。')
    c.voice.transcribed.emit('这是一段待检查的转写文字。')
    QTest.qWait(40)
    assert c.chat_window.input.toPlainText() == '原来尚未发送的草稿。\n\n这是一段待检查的转写文字。'
    assert len(http.calls) == calls and not c.chat.busy
    assert '检查后' in c.chat_window.status.text()
    c.chat_window.input.clear()
    # Simulate only an active capture state, never open a microphone. Hiding the
    # pet must invoke real Voice.cancel and signal any capture worker to stop.
    c.voice._stop.clear()
    c.voice._state('recording', '录音状态夹具')
    generation = c.voice._generation
    c.hide_pet()
    assert not c.voice.busy and c.voice._stop.is_set() and c.voice._generation > generation
    c.show_pet()

    family = c.app.font().family()
    for method, key in ((c.open_memory,'memory'), (c.open_shortcuts,'shortcuts'),
                        (c.open_selection,'selection'), (c.open_voice_settings,'voice'),
                        (c.open_quick_menu_settings,'quick-menu')):
        method()
        dialog = c.tool_dialogs[key]
        QTest.qWait(45)
        assert dialog.isVisible(), key
        assert dialog.font().family() == family, (key, dialog.font().family(), family)
        if key in ('voice','quick-menu'):
            capture(dialog, evidence, key+'-settings')
        dialog.close()
    capture(c.chat_window, evidence, 'productivity-chat-history')

    c.profiles.save_active()
    backup = root/'fixture-backup.json'
    c.store.export(backup)
    raw = backup.read_text(encoding='utf-8')
    assert 'fixture-not-a-real-key' not in raw
    settings, entries = Store.read_backup(backup)
    assert len(settings['ai_profiles']) == 2
    assert {'memory','shortcut','chat_message','event','task'} <= {entry['kind'] for entry in entries}
    target = Store(root/'import-target')
    try:
        target.import_backup(settings, entries, True)
        assert len(target.rows('memory')) == 1 and len(target.rows('shortcut')) == 1
        assert len(target.settings['ai_profiles']) == 2
    finally:
        target.close()
    return dict(history=list(c.chat.history), profiles=c.profiles.list(),
                memories=c.memory.rows(), shortcuts=c.shortcuts.rows(), calls=len(http.calls))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path, default=Path('reports/v1.1.0/productivity-qt'))
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory(prefix='Lumi-生产力验收-') as temp, ExitStack() as stack:
        root = Path(temp)
        init_logging(root)
        stack.callback(logging.shutdown)
        stack.enter_context(patch('lumi_friends.app.local_time', return_value=DAY))
        stack.enter_context(patch('lumi_friends.app.idle_seconds', return_value=0))
        stack.enter_context(patch('lumi_friends.app.foreground', return_value=Foreground(desktop=True)))
        c = controller(app, root)
        try:
            saved = verify(c, args.evidence, root)
        finally:
            c.shutdown()
        restarted = controller(app, root)
        try:
            assert restarted.chat.history == saved['history']
            assert restarted.profiles.list() == saved['profiles']
            assert restarted.memory.rows() == saved['memories']
            assert restarted.shortcuts.rows() == saved['shortcuts']
            assert not restarted.chat._context and not restarted.chat.credential.session
            restarted.open_chat()
            capture(restarted.chat_window, args.evidence, 'productivity-after-restart')
        finally:
            restarted.shutdown()
    result = dict(status='PASS', platform=sys.platform, qt_platform=app.platformName(),
                  profile_choice_sync=True, profile_switch_cancels_private_context=True,
                  history_preserved=True, local_action_confirmation_and_cancel=True,
                  memory_confirm_opt_in_and_delete=True, shortcut_confirm_before_fixture_launch=True,
                  selection_preview_before_explicit_send=True, voice_transcript_only_fills_draft=True,
                  voice_preserves_existing_draft=True, hiding_pet_cancels_voice=True,
                  inherited_font_family=True, backup_contains_no_keys=True, restart_persistence=True,
                  intercepted_ai_requests=saved['calls'], external_ai_validation=False,
                  native_selected_text_capture=False, microphone_and_speech_service=False,
                  native_windows_validation=False)
    (args.evidence/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
