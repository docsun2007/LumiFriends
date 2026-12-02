"""Named AI configurations with isolated, origin-bound Windows credentials.

Profiles contain only public configuration. Each secret is encrypted separately
with DPAPI, and the encrypted payload includes its profile and endpoint binding.
Changing a URL cannot make the current key available to another server, even
before the settings UI has notified this manager.
"""
import copy
import json
import re
from urllib.parse import urlsplit
from uuid import uuid4

from .chat import endpoint
from .data import default_settings
from .windows import Credential

PROFILE_LIMIT = 30
AI_FIELDS = frozenset(('enabled', 'provider', 'base_url', 'model', 'stream', 'persona',
                       'include_current_conversation', 'include_weather', 'include_notes',
                       'secret_storage', 'read_other_apps'))
PROFILE_ID = re.compile(r'^[0-9a-f]{32}$')


def profile_settings(values):
    if not isinstance(values, dict):
        raise ValueError('AI 配置格式无效')
    defaults = default_settings()['ai']
    result = {key: copy.deepcopy(defaults[key]) for key in AI_FIELDS if key in defaults}
    for key, value in values.items():
        if key not in AI_FIELDS:
            continue
        if key in ('base_url', 'model'):
            if not isinstance(value, str) or len(value) > (2048 if key == 'base_url' else 256):
                raise ValueError('AI 地址或模型 ID 格式无效')
            result[key] = value.strip()
        elif key == 'provider':
            if value not in ('compatible', 'local'):
                raise ValueError('AI 服务类型无效')
            result[key] = value
        elif key == 'secret_storage':
            result[key] = 'os_credential_store'
        elif type(value) is not bool:
            raise ValueError('AI 开关格式无效')
        else:
            result[key] = value
    return result


def profile_name(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 60:
        raise ValueError('配置名称需为 1 到 60 个字符')
    return value.strip()


def sanitize_profiles(values):
    """Validate untrusted backup/config metadata and drop any secret-like fields."""
    if not isinstance(values, list) or len(values) > PROFILE_LIMIT:
        raise ValueError(f'最多保存 {PROFILE_LIMIT} 个 AI 配置')
    result, seen = [], set()
    for item in values:
        if (not isinstance(item, dict) or not isinstance(item.get('id'), str)
                or not PROFILE_ID.fullmatch(item['id']) or item['id'] in seen):
            raise ValueError('AI 配置 ID 无效或重复')
        seen.add(item['id'])
        result.append({'id': item['id'], 'name': profile_name(item.get('name')),
                       'settings': profile_settings(item.get('settings'))})
    return result


def credential_binding(settings):
    """Canonical origin + service mode; path/model edits on an origin keep its key."""
    try:
        parts = urlsplit(endpoint(settings.get('base_url', '')))
        port = parts.port or (443 if parts.scheme == 'https' else 80)
        host = parts.hostname.casefold()
        origin = f'{parts.scheme}://[{host}]:{port}' if ':' in host else f'{parts.scheme}://{host}:{port}'
        provider = settings.get('provider', 'compatible')
        if provider not in ('compatible', 'local'):
            return None
        return {'origin': origin, 'provider': provider}
    except (ValueError, TypeError, AttributeError):
        return None


def connection_identity(settings):
    try:
        address = endpoint(settings.get('base_url', ''))
    except (ValueError, TypeError, AttributeError):
        address = settings.get('base_url', '')
    return settings.get('provider'), address, settings.get('model')


class BoundCredential:
    def __init__(self, manager, profile_id):
        self.manager, self.profile_id = manager, profile_id
        self.raw = manager.credential_factory(manager.store.directory / 'ai-credentials' / profile_id)

    @property
    def file(self):
        return self.raw.file

    @property
    def session(self):
        # Read-time enforcement also covers a settings edit not yet saved, stale
        # Chat references after a switch, and a modified/imported settings file.
        if self.manager.active_id != self.profile_id:
            return ''
        binding = credential_binding(self.manager.s['ai'])
        if not binding:
            return ''
        try:
            payload = json.loads(self.raw.session)
            if (payload.get('version') == 1 and payload.get('profile_id') == self.profile_id
                    and payload.get('binding') == binding and isinstance(payload.get('key'), str)):
                return payload['key']
        except (ValueError, TypeError, AttributeError):
            pass
        return ''

    def set(self, value, persistent):
        if self.manager.active_id != self.profile_id:
            raise OSError('请先切换到该 AI 配置再保存密钥')
        self.manager.save_active()
        binding = credential_binding(self.manager.s['ai'])
        if not binding:
            raise OSError('请先填写有效的服务地址，再保存此配置的密钥')
        if not isinstance(value, str) or not value.strip() or '\n' in value or '\r' in value:
            raise OSError('请输入有效的 API Key')
        payload = {'version': 1, 'profile_id': self.profile_id, 'binding': binding, 'key': value.strip()}
        self.raw.set(json.dumps(payload, ensure_ascii=False), persistent)

    def delete(self):
        self.raw.delete()


class ProfileManager:
    def __init__(self, store, credential_factory=Credential):
        self.store, self.s = store, store.settings
        self.credential_factory = credential_factory
        self.on_change = None
        self.warning = ''
        self._credentials = {}
        self.reload(notify=False)

    @property
    def active_id(self):
        return self.s.get('active_ai_profile', '')

    @property
    def credential(self):
        if self.active_id not in self._credentials:
            self._credentials[self.active_id] = BoundCredential(self, self.active_id)
        return self._credentials[self.active_id]

    def list(self):
        return copy.deepcopy(self.s['ai_profiles'])

    def _item(self, profile_id):
        for item in self.s['ai_profiles']:
            if item['id'] == profile_id:
                return item
        raise ValueError('找不到这个 AI 配置')

    def _notify(self):
        if self.on_change:
            self.on_change()

    def _apply(self, settings):
        # Controllers and settings widgets may retain this dictionary reference.
        current = self.s.setdefault('ai', {})
        current.clear()
        current.update(copy.deepcopy(settings))

    def reload(self, *, notify=True):
        """Reload after backup import; imported settings can never import secrets."""
        self.s = self.store.settings
        profiles = sanitize_profiles(self.s.get('ai_profiles', []))
        migrate = not profiles
        if migrate:
            profiles = [{'id': uuid4().hex, 'name': '我的 AI',
                         'settings': profile_settings(self.s.get('ai', {}))}]
        self.s['ai_profiles'] = profiles
        if self.active_id not in {item['id'] for item in profiles}:
            self.s['active_ai_profile'] = profiles[0]['id']
        self._apply(self._item(self.active_id)['settings'])
        self.store.save()
        legacy_migration = migrate and not self.store.marked('ai-profiles-v1-migrated')
        self.store.mark('ai-profiles-v1-migrated')
        if legacy_migration:
            self._migrate_legacy()
        if notify:
            self._notify()

    def _migrate_legacy(self):
        # Only a pre-profile installation can claim ai.dpapi, and only for its
        # original configured origin. A blank/invalid URL cannot claim that key.
        legacy = self.credential_factory(self.store.directory)
        if not legacy.session or not credential_binding(self.s['ai']):
            return
        try:
            self.credential.set(legacy.session, legacy.file.exists())
            legacy.delete()
        except OSError:
            # Keep the old file for recovery if DPAPI/disk is unavailable. The
            # current process may still use a securely scoped in-memory copy.
            self.credential.set(legacy.session, False)
            self.warning = '旧密钥仅迁移到当前进程；请重新保存到当前 AI 配置。'

    def save_active(self):
        item = self._item(self.active_id)
        settings = profile_settings(self.s['ai'])
        changed = connection_identity(item['settings']) != connection_identity(settings)
        if credential_binding(item['settings']) != credential_binding(settings):
            self.credential.delete()
            self.warning = '服务地址或类型已变化，请为此配置保存新的密钥。'
        item['settings'] = settings
        self._apply(settings)
        self.store.save()
        if changed:
            self._notify()
        return changed

    def switch(self, profile_id):
        target = self._item(profile_id)
        if profile_id == self.active_id:
            self.save_active()
            return
        self.save_active()
        self.s['active_ai_profile'] = profile_id
        self._apply(target['settings'])
        self.store.save()
        self._notify()

    def add(self, name, settings=None, *, activate=True):
        if len(self.s['ai_profiles']) >= PROFILE_LIMIT:
            raise ValueError(f'最多保存 {PROFILE_LIMIT} 个 AI 配置')
        item = {'id': uuid4().hex, 'name': profile_name(name),
                'settings': profile_settings(settings or {})}
        self.save_active()
        self.s['ai_profiles'].append(item)
        if activate:
            self.s['active_ai_profile'] = item['id']
            self._apply(item['settings'])
        self.store.save()
        if activate:
            self._notify()
        return item['id']

    def rename(self, profile_id, name):
        self._item(profile_id)['name'] = profile_name(name)
        self.store.save()

    def delete(self, profile_id):
        self._item(profile_id)
        if len(self.s['ai_profiles']) == 1:
            raise ValueError('请至少保留一个 AI 配置；可以先新建，再删除旧配置。')
        credential = self._credentials.get(profile_id) or BoundCredential(self, profile_id)
        credential.delete()
        self._credentials.pop(profile_id, None)
        was_active = profile_id == self.active_id
        self.s['ai_profiles'] = [item for item in self.s['ai_profiles'] if item['id'] != profile_id]
        if was_active:
            self.s['active_ai_profile'] = self.s['ai_profiles'][0]['id']
            self._apply(self.s['ai_profiles'][0]['settings'])
        self.store.save()
        if was_active:
            self._notify()


# Kept separate to make the settings manager usable without constructing widgets.
from .ai_profiles_ui import ProfilesWidget
