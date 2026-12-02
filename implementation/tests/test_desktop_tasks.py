from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from lumi_friends.desktop_tasks import FileDraft, MAX_CONTENT_BYTES, create_file, parse_desktop_request, validate_draft


class DesktopTasks(unittest.TestCase):
    def test_parse_explicit_requests_and_preserve_multiline_content(self):
        self.assertEqual(parse_desktop_request('在桌面创建一个叫 测试.txt 的文件，内容是你好'),
                         FileDraft('测试.txt', '你好'))
        self.assertEqual(parse_desktop_request('帮我在桌面新建 notes.md，内容：# 标题\n\n- 项目一\n- 项目二\n'),
                         FileDraft('notes.md', '# 标题\n\n- 项目一\n- 项目二\n'))
        self.assertEqual(parse_desktop_request('请在我的桌面上创建一个名为“我的日记.txt”的文件'),
                         FileDraft('我的日记.txt', ''))
        self.assertEqual(parse_desktop_request('在桌面新建 "my note.txt"，内容：hello, world'),
                         FileDraft('my note.txt', 'hello, world'))
        self.assertEqual(parse_desktop_request('在桌面新建 layout.md，内容：\n    缩进文字\n'),
                         FileDraft('layout.md', '\n    缩进文字\n'))

    def test_chat_and_vague_requests_do_not_create_tasks(self):
        for text in ('你好', '如何在桌面创建文件？', '我昨天在桌面新建 notes.md', '请总结：在桌面新建 secrets.txt'):
            self.assertIsNone(parse_desktop_request(text), text)
        with self.assertRaises(ValueError):
            parse_desktop_request('在桌面创建一个文件')

    def test_utf8_file_creation_and_collision_preserve_existing_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            draft = FileDraft('旅行清单.md', '# 出门\n带上雨伞☂\n')
            path = create_file(draft, root)
            self.assertEqual(path, root / draft.filename)
            self.assertEqual(path.read_bytes(), draft.content.encode('utf-8'))
            with self.assertRaises(FileExistsError):
                create_file(FileDraft(draft.filename, 'changed'), root)
            self.assertEqual(path.read_bytes(), draft.content.encode('utf-8'))

    def test_reject_paths_devices_executable_extensions_and_control_characters(self):
        invalid = ('../escape.txt', r'..\escape.txt', '/escape.txt', r'C:\escape.txt',
                   'name.txt:stream', 'CON.txt', 'con .txt', 'LPT1.md', 'COM¹.txt',
                   'NUL.json', 'CONIN$.csv', 'run.exe', 'script.ps1', 'a.txt\n',
                   'note.txt ', 'note.txt.', 'a\x00.txt', 'a?.txt', '*.txt')
        with tempfile.TemporaryDirectory() as tmp:
            for name in invalid:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    create_file(FileDraft(name, 'data'), Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_contents_have_utf8_byte_limit(self):
        validate_draft(FileDraft('a.txt', 'a' * MAX_CONTENT_BYTES))
        with self.assertRaises(ValueError):
            validate_draft(FileDraft('a.txt', '中' * (MAX_CONTENT_BYTES // 3 + 1)))
        with self.assertRaises(ValueError):
            validate_draft(FileDraft('a.txt', 'nul\x00byte'))

    def test_no_symlink_files_or_parent_directory_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            desktop, other = root/'desktop', root/'other'
            desktop.mkdir(); other.mkdir()
            original = other/'original.txt'
            original.write_text('keep')
            try:
                (desktop/'linked.txt').symlink_to(original)
                (root/'redirect').symlink_to(other, target_is_directory=True)
            except OSError:
                self.skipTest('Symlink creation is unavailable in this environment')
            if not (desktop/'linked.txt').is_symlink() or not (root/'redirect').is_symlink():
                self.skipTest('The environment did not create the requested symlinks')
            with self.assertRaises(FileExistsError):
                create_file(FileDraft('linked.txt', 'bad'), desktop)
            with self.assertRaises(OSError):
                create_file(FileDraft('escape.txt', 'bad'), root/'redirect')
            self.assertEqual(original.read_text(), 'keep')
            self.assertFalse((other/'escape.txt').exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows directory handle semantics')
    def test_windows_parent_is_pinned_during_write_and_released_afterward(self):
        import ctypes
        try:
            ctypes.WinDLL('ntdll').wine_get_version
        except AttributeError:
            pass
        else:
            self.skipTest('Wine permits renaming a no-delete-share directory; native Windows semantics require native validation')
        with tempfile.TemporaryDirectory() as tmp:
            desktop = Path(tmp)/'desktop'
            desktop.mkdir()
            moved = Path(tmp)/'redirected'
            original_open = os.open
            blocked = []
            def attempt_rename(path, *args, **kwargs):
                try:
                    desktop.rename(moved)
                except OSError:
                    blocked.append(True)
                else:
                    blocked.append(False)
                return original_open(path, *args, **kwargs)
            with patch('lumi_friends.desktop_tasks.os.open', side_effect=attempt_rename):
                created = create_file(FileDraft('safe.txt', 'content'), desktop)
            self.assertEqual(blocked, [True])
            self.assertEqual(created.read_text(encoding='utf-8'), 'content')
            with self.assertRaises(FileExistsError):
                create_file(FileDraft('safe.txt', 'replace'), desktop)
            # Success and collision paths both close every directory handle.
            desktop.rename(moved)
            self.assertEqual((moved/'safe.txt').read_text(encoding='utf-8'), 'content')


if __name__ == '__main__':
    unittest.main()
