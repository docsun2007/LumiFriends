"""Exercise real Windows DPAPI with synthetic, non-sensitive fixture values.

Run with Windows Python and src on sys.path. No encryption mocks, networking,
model calls, audio capture or playback are used. This is also runnable under
Wine; a Wine pass is reported separately from a native Windows validation.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from PySide6.QtWidgets import QApplication

from lumi_friends.ai_profiles import ProfileManager
from lumi_friends.data import Store
from lumi_friends.voice import Voice


def assert_voice_blocked(voice):
    try:
        voice._connection('speech')
    except ValueError:
        return
    raise AssertionError('Voice credential was allowed for an unbound remote origin')


def verify(directory):
    first_key = 'NONSECRET-DPAPI-PROFILE-A-FIXTURE'
    second_key = 'NONSECRET-DPAPI-PROFILE-B-FIXTURE'
    voice_key = 'NONSECRET-DPAPI-VOICE-FIXTURE'
    store = Store(directory)
    voice = None
    try:
        store.settings['ai'].update(enabled=True, provider='compatible',
                                     base_url='https://first.example.invalid/v1', model='fixture-one')
        profiles = ProfileManager(store)
        first_id = profiles.active_id
        profiles.credential.set(first_key, True)
        first_file = profiles.credential.file
        second_id = profiles.add('第二个测试配置', dict(enabled=True, provider='compatible',
                                 base_url='https://second.example.invalid/api/v3', model='fixture-two'))
        assert not profiles.credential.session
        profiles.credential.set(second_key, True)
        second_file = profiles.credential.file
        assert first_file != second_file and first_file.exists() and second_file.exists()
        assert first_key.encode() not in first_file.read_bytes()
        assert second_key.encode() not in second_file.read_bytes()

        # Reopen both the data store and the credential wrappers. Real
        # CryptUnprotectData must recover each independently encrypted payload.
        store.close()
        store = Store(directory)
        profiles = ProfileManager(store)
        assert profiles.active_id == second_id and profiles.credential.session == second_key
        profiles.switch(first_id)
        assert profiles.credential.session == first_key
        profiles.switch(second_id)
        assert profiles.credential.session == second_key

        store.settings['voice'].update(enabled=True, base_url='https://voice.example.invalid/v1')
        voice = Voice(store.settings, directory)
        assert not voice.credential.session, 'Voice must never inherit a chat profile key'
        voice.save_key(voice_key, True)
        voice_file = voice.credential.file
        assert voice_file not in (first_file, second_file)
        assert voice_file.exists() and voice_key.encode() not in voice_file.read_bytes()
        assert voice._connection('speech')[2] == voice_key
        voice.close()
        voice = Voice(store.settings, directory)
        assert voice._connection('transcriptions')[2] == voice_key
        assert profiles.credential.session == second_key

        backup = directory/'credential-boundary-backup.json'
        store.save()
        store.export(backup)
        public_data = backup.read_text(encoding='utf-8') + store.settings_path.read_text(encoding='utf-8')
        assert all(value not in public_data for value in (first_key, second_key, voice_key))
        restored, entries = Store.read_backup(backup)
        assert len(restored['ai_profiles']) == 2 and not entries

        profiles.switch(first_id)
        store.settings['ai']['base_url'] = 'https://unbound.example.invalid/v1'
        assert not profiles.credential.session
        profiles.save_active()
        assert not first_file.exists()
        profiles.switch(second_id)
        assert profiles.credential.session == second_key and second_file.exists()

        store.settings['voice']['base_url'] = 'https://other-voice.example.invalid/v1'
        assert_voice_blocked(voice)
        store.settings['voice']['base_url'] = 'http://127.0.0.1:11434/v1'
        assert voice._connection('speech')[2] == '', 'A local endpoint must not inherit the remote key'
        store.settings['voice']['base_url'] = 'https://voice.example.invalid/v1'
        assert voice._connection('speech')[2] == voice_key
        # If origin metadata is missing, encrypted data alone must not authorize
        # transmission to a newly configured endpoint on the next launch.
        voice.close()
        voice._origin_file.unlink()
        voice = Voice(store.settings, directory)
        assert_voice_blocked(voice)
        voice.delete_key()
        assert not voice_file.exists()
        profiles.credential.delete()
        assert not second_file.exists()
    finally:
        if voice is not None:
            voice.close()
        store.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path, default=Path('reports/v1.1.0/credentials-windows.json'))
    parser.add_argument('--native-windows', action='store_true',
                        help='Only set when running on actual Windows, not Wine')
    args = parser.parse_args()
    if os.name != 'nt':
        raise SystemExit('This verification requires Windows Python and Windows DPAPI APIs.')
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory(prefix='Lumi-凭据验收-') as temp:
        verify(Path(temp))
    result = dict(status='PASS', platform=sys.platform, qt_platform=app.platformName(),
                  real_windows_dpapi_api=True, mocked_encryption=False,
                  independent_profile_roundtrip=True, independent_voice_roundtrip=True,
                  origin_change_blocks_old_keys=True, local_voice_never_inherits_remote_key=True,
                  missing_voice_binding_blocks_key=True, backup_and_settings_have_no_keys=True,
                  explicit_delete_removes_encrypted_files=True,
                  network_model_microphone_calls=0,
                  native_windows_validation=args.native_windows)
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    args.evidence.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
