"""Profile switching, secret isolation and migration using a fake DPAPI codec.

No real credentials or provider requests are used. The fake codec is solely a
test seam; production persistence remains Windows current-user DPAPI.
"""
import base64
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

from lumi_friends.ai_profiles import ProfileManager, credential_binding, sanitize_profiles
from lumi_friends.chat import Chat
from lumi_friends.data import Store
from lumi_friends.windows import Credential


def fixture_dpapi(data, encrypt):
    return b'TEST-ONLY:'+base64.b64encode(data) if encrypt else base64.b64decode(data.removeprefix(b'TEST-ONLY:'))


def service(url='https://first.example/v1', provider='compatible', model='model-fixture'):
    return dict(enabled=True, base_url=url, provider=provider, model=model, stream=False)


class RecordingHttp:
    def __init__(self):
        self.calls = []

    def request(self, key, url, complete, **kwargs):
        self.calls.append(dict(url=url, complete=complete, **kwargs))

    def cancel(self, key):
        pass

    def answer(self, text, index=-1):
        data = {'choices':[{'message':{'content':text}}]}
        self.calls[index]['complete'](json.dumps(data).encode(), 200, '', None)


class AiProfiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.store = Store(self.directory/'source')
        self.store.settings['ai'].update(service())
        self.codec = patch('lumi_friends.windows.dpapi', side_effect=fixture_dpapi)
        self.codec.start()

    def tearDown(self):
        self.codec.stop()
        self.store.close()
        self.temp.cleanup()

    def test_migration_moves_legacy_key_only_to_original_profile(self):
        legacy = Credential(self.store.directory)
        legacy.set('legacy-fixture-secret', True)
        manager = ProfileManager(self.store)
        first_id = manager.active_id
        self.assertEqual(manager.credential.session, 'legacy-fixture-secret')
        self.assertFalse(legacy.file.exists())
        self.assertTrue(manager.credential.file.exists())
        self.assertIn(first_id, str(manager.credential.file))
        manager.add('另一个服务', service('https://second.example/v1'))
        self.assertEqual(manager.credential.session, '')
        manager.switch(first_id)
        self.assertEqual(manager.credential.session, 'legacy-fixture-secret')
        self.assertNotIn('legacy-fixture-secret', self.store.settings_path.read_text(encoding='utf-8'))
        self.assertNotIn(b'legacy-fixture-secret', manager.credential.file.read_bytes())

    def test_per_profile_credentials_survive_switch_and_restart_without_inheriting(self):
        manager = ProfileManager(self.store)
        first_id, current_ai = manager.active_id, self.store.settings['ai']
        manager.credential.set('first-fixture-secret', True)
        old_reference = manager.credential
        local_id = manager.add('本机', service('http://127.0.0.1:1234/v1', 'local'))
        self.assertEqual(manager.credential.session, '')
        self.assertEqual(old_reference.session, '')
        self.assertIs(self.store.settings['ai'], current_ai)
        manager.credential.set('local-fixture-secret', True)
        manager.switch(first_id)
        self.assertEqual(manager.credential.session, 'first-fixture-secret')
        manager.switch(local_id)
        self.assertEqual(manager.credential.session, 'local-fixture-secret')
        self.store.close()
        self.store = Store(self.directory/'source')
        restored = ProfileManager(self.store)
        self.assertEqual(restored.active_id, local_id)
        self.assertEqual(restored.credential.session, 'local-fixture-secret')
        restored.switch(first_id)
        self.assertEqual(restored.credential.session, 'first-fixture-secret')

    def test_direct_url_or_provider_edit_cannot_send_previous_key_before_save(self):
        manager = ProfileManager(self.store)
        manager.credential.set('first-fixture-secret', True)
        http = RecordingHttp()
        chat = Chat(http, self.store.settings, manager.credential)
        self.store.settings['ai']['base_url'] = 'https://second.example/v1'
        self.assertEqual(manager.credential.session, '')
        chat.request('秘密不应发送', 'penguin')
        self.assertEqual(http.calls, [])
        manager.save_active()
        self.assertFalse(manager.credential.file.exists())
        self.store.settings['ai']['base_url'] = 'https://first.example/v1'
        self.assertEqual(manager.credential.session, '')
        manager.credential.set('replacement-fixture-secret', True)
        self.store.settings['ai']['provider'] = 'local'
        self.assertEqual(manager.credential.session, '')
        chat.request('无密钥本机模式', 'penguin')
        self.assertIsNone(http.calls[-1]['token'])
        chat.cancel()

    def test_origin_canonicalization_keeps_path_changes_but_blocks_port_and_scheme(self):
        manager = ProfileManager(self.store)
        manager.credential.set('first-fixture-secret', True)
        self.store.settings['ai']['base_url'] = 'https://FIRST.EXAMPLE:443/api/v3'
        manager.save_active()
        self.assertEqual(manager.credential.session, 'first-fixture-secret')
        self.store.settings['ai']['base_url'] = 'https://first.example:444/v1'
        self.assertEqual(manager.credential.session, '')
        self.assertIsNone(credential_binding(service('https://first.example:invalid/v1')))
        self.assertIsNone(credential_binding(service('https://first.example/v1?key=secret')))
        self.assertIsNone(credential_binding(service('https://user:secret@first.example/v1')))
        self.assertNotEqual(credential_binding(service('https://localhost/v1')),
                            credential_binding(service('http://localhost/v1')))

    def test_profile_switch_cancels_generation_and_keeps_history_out_of_new_context(self):
        manager = ProfileManager(self.store)
        manager.credential.set('first-fixture-secret', False)
        http = RecordingHttp()
        chat = Chat(http, self.store.settings, manager.credential, store=self.store)
        def changed():
            chat.clear_context()
            chat.credential = manager.credential
        manager.on_change = changed
        chat.request('只给第一个服务的内容', 'otter')
        second_id = manager.add('第二个服务', service('https://second.example/v1'))
        self.assertFalse(chat.busy)
        http.answer('迟到的旧服务回复', 0)
        self.assertEqual(len(chat.history), 1)
        manager.credential.set('second-fixture-secret', False)
        chat.request('新服务你好', 'otter')
        payload = json.dumps(http.calls[-1]['body'], ensure_ascii=False)
        self.assertNotIn('只给第一个服务的内容', payload)
        self.assertEqual(http.calls[-1]['token'], 'second-fixture-secret')
        self.assertEqual(chat.history[0]['content'], '只给第一个服务的内容')
        self.assertEqual(manager.active_id, second_id)
        chat.cancel()

    def test_backup_contains_configs_but_never_keys_and_import_does_not_rebind_old_key(self):
        manager = ProfileManager(self.store)
        manager.credential.set('first-fixture-secret', True)
        # Reject/strip unknown nested fields instead of exporting an injected key.
        self.store.settings['ai_profiles'][0]['settings']['api_key'] = 'injected-fixture-secret'
        self.store.settings['ai_profiles'][0]['secret'] = 'injected-top-fixture-secret'
        backup = self.directory/'backup.json'
        self.store.export(backup)
        raw = backup.read_text(encoding='utf-8')
        for secret in ('first-fixture-secret', 'injected-fixture-secret', 'injected-top-fixture-secret'):
            self.assertNotIn(secret, raw)
        settings, entries = Store.read_backup(backup)
        settings['ai_profiles'][0]['settings']['base_url'] = 'https://second.example/v1'
        self.store.import_backup(settings, entries, True)
        manager.reload()
        self.assertEqual(manager.credential.session, '')
        target = Store(self.directory/'target')
        try:
            target.import_backup(settings, entries, True)
            imported = ProfileManager(target)
            self.assertEqual(imported.credential.session, '')
            self.assertEqual(len(imported.list()), 1)
        finally:
            target.close()

    def test_invalid_initial_url_never_assigns_legacy_key_to_later_import(self):
        legacy = Credential(self.store.directory)
        legacy.set('legacy-fixture-secret', True)
        self.store.settings['ai']['base_url'] = ''
        manager = ProfileManager(self.store)
        self.assertEqual(manager.credential.session, '')
        self.assertTrue(legacy.file.exists())
        self.store.settings['ai_profiles'] = []
        self.store.settings['ai'].update(service('https://second.example/v1'))
        manager.reload()
        self.assertEqual(manager.credential.session, '')

    def test_rename_delete_and_session_only_replacement_remove_saved_secret(self):
        manager = ProfileManager(self.store)
        first_id = manager.active_id
        manager.credential.set('persisted-fixture-secret', True)
        manager.credential.set('temporary-fixture-secret', False)
        self.assertFalse(manager.credential.file.exists())
        self.assertEqual(manager.credential.session, 'temporary-fixture-secret')
        second_id = manager.add('新服务', service('https://second.example/v1'))
        manager.credential.set('second-fixture-secret', True)
        second_file = manager.credential.file
        manager.rename(second_id, '豆包')
        self.assertEqual(manager.list()[-1]['name'], '豆包')
        manager.delete(second_id)
        self.assertFalse(second_file.exists())
        self.assertEqual(manager.active_id, first_id)
        self.assertEqual(manager.credential.session, 'temporary-fixture-secret')
        with self.assertRaises(ValueError):
            manager.delete(first_id)

    def test_invalid_profile_ids_and_duplicate_ids_are_rejected(self):
        manager = ProfileManager(self.store)
        item = manager.list()[0]
        for profile_id in ('../ai', '/tmp/secret', '', 'A'*32):
            malformed = copy.deepcopy(item)
            malformed['id'] = profile_id
            with self.assertRaises(ValueError):
                sanitize_profiles([malformed])
        with self.assertRaises(ValueError):
            sanitize_profiles([item, item])
        malformed = copy.deepcopy(item)
        malformed['settings']['enabled'] = 'true'
        with self.assertRaises(ValueError):
            sanitize_profiles([malformed])


if __name__ == '__main__':
    unittest.main()
