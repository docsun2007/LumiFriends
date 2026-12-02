from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lumi_friends.shortcuts import QuickLaunchManager, parse_launch_request, validate_shortcut


class FakeStore:
    def __init__(self):
        self.entries = {}
    def rows(self, kind):
        return [dict(value, id=key) for key, value in self.entries.items()]
    def put(self, kind, values, item_id=None):
        item_id = item_id or str(len(self.entries)+1)
        self.entries[item_id] = values
        return item_id
    def delete(self, key):
        del self.entries[key]


class Shortcuts(unittest.TestCase):
    def test_exact_aliases_duplicate_protection_and_explicit_intent(self):
        store = FakeStore()
        manager = QuickLaunchManager(store)
        key = manager.save('项目主页', 'https://example.com/project', 'url')
        self.assertEqual(manager.find('项目主页')['id'], key)
        self.assertIsNone(manager.find('项目'))
        with self.assertRaises(ValueError):
            manager.save('项目主页', 'https://example.com/other', 'url')
        self.assertEqual(parse_launch_request('请打开 项目主页'), '项目主页')
        self.assertEqual(parse_launch_request('帮我打开项目主页。'), '项目主页')
        self.assertIsNone(parse_launch_request('应该怎么打开项目主页？'))
        manager.delete(key)
        self.assertEqual(manager.rows(), [])

    def test_imported_targets_reject_non_web_schemes_credentials_and_commands(self):
        bad = [('url', 'file:///etc/passwd'), ('url', 'javascript:alert(1)'),
               ('url', 'https://name:password@example.com'), ('url', 'https://example.com\n'),
               ('url', 'https://example.com:bad'), ('url', 'https://example.com/a b'),
               ('app', r'C:\tool.exe --delete'), ('app', 'relative.exe'),
               ('app', r'C:\script.cmd'), ('app', r'C:\script.ps1'), ('app', r'C:\shortcut.lnk')]
        for kind, target in bad:
            with self.subTest(target=target), self.assertRaises(ValueError):
                validate_shortcut(dict(title='入口', target=target, shortcut_type=kind), require_exists=False)
        validate_shortcut(dict(title='应用', target=r'C:\Program Files\Example\app.exe', shortcut_type='app'), require_exists=False)

    def test_apps_are_launched_as_one_argument_and_missing_target_is_rechecked(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp)/'space app.exe'
            app.write_bytes(b'fixture')
            manager = QuickLaunchManager(FakeStore())
            key = manager.save('我的应用', str(app), 'app')
            with patch('lumi_friends.shortcuts.subprocess.Popen') as launch:
                manager.launch(key)
                launch.assert_called_once_with([str(app)], shell=False, cwd=str(app.parent))
            app.unlink()
            with self.assertRaises(ValueError):
                manager.launch(key)

    def test_folder_and_url_use_desktop_services_without_a_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = QuickLaunchManager(FakeStore())
            folder = manager.save('文件夹', tmp, 'folder')
            website = manager.save('网站', 'https://example.com', 'url')
            with patch('lumi_friends.shortcuts.QDesktopServices.openUrl', return_value=True) as opened:
                manager.launch(folder)
                self.assertTrue(opened.call_args.args[0].isLocalFile())
                manager.launch(website)
                self.assertEqual(opened.call_args.args[0].scheme(), 'https')
            with patch('lumi_friends.shortcuts.QDesktopServices.openUrl', return_value=False):
                with self.assertRaises(OSError):
                    manager.launch(website)

    def test_deleted_or_changed_preview_cannot_launch_stale_target(self):
        manager = QuickLaunchManager(FakeStore())
        identity = manager.save('网站', 'https://example.com/original', 'url')
        preview = manager.find('网站')
        manager.save('网站', 'https://example.com/changed', 'url', identity)
        with patch('lumi_friends.shortcuts.QDesktopServices.openUrl', return_value=True) as opened:
            with self.assertRaisesRegex(ValueError, '已更改'):
                manager.launch(preview)
            opened.assert_not_called()
            updated = manager.find('网站')
            manager.launch(updated)
            self.assertEqual(opened.call_args.args[0].toString(), 'https://example.com/changed')
            opened.reset_mock()
            manager.delete(identity)
            with self.assertRaisesRegex(ValueError, '已不存在'):
                manager.launch(updated)
            with self.assertRaisesRegex(ValueError, '已不存在'):
                manager.launch(dict(title='临时命令', target='https://example.com', shortcut_type='url'))
            opened.assert_not_called()


if __name__ == '__main__':
    unittest.main()
