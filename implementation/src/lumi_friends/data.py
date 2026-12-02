"""Local settings, SQLite content and portable backup."""
import copy
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
import json
import logging
import math
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time as clock
from uuid import uuid4
from zoneinfo import ZoneInfo

UTC = timezone.utc
BUNDLE = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[3]))
SETTINGS_VERSION = 1
CONTENT_KINDS = frozenset(('task', 'event', 'note', 'book', 'quote', 'reflection', 'idea', 'focus', 'chat_message', 'memory', 'shortcut'))


@lru_cache
def config(name):
    return json.loads((BUNDLE / 'config' / f'{name}.json').read_text(encoding='utf-8'))


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def merge(default, incoming):
    if not isinstance(default, dict) or not isinstance(incoming, dict):
        return copy.deepcopy(incoming)
    result = copy.deepcopy(default)
    for key, value in incoming.items():
        result[key] = merge(result.get(key), value)
    return result


def finite_json(value):
    """Reject JSON extensions NaN/Infinity before persistence or restoration."""
    if isinstance(value,float) and not math.isfinite(value):
        raise ValueError('资料包含无效数值')
    if isinstance(value,dict):
        for item in value.values():
            finite_json(item)
    elif isinstance(value,list):
        for item in value:
            finite_json(item)


def default_settings():
    original = config('app_defaults')
    return merge(original, {
        'version': SETTINGS_VERSION, 'cities': [], 'active_city': None, 'clocks': [],
        'appearance': {}, 'position': None, 'quiet': False, 'paused': False,
        'last_greet_date': '', 'days': [], 'first_day': '', 'discoveries': [],
        'schedule_zone': '', 'activity': 'nearby', 'activity_rect': None,
        'hotkey': 'Ctrl+Alt+L', 'weather_thresholds': {}, 'focus_timer': {},
        'default_city_resolved': False, 'daily_quote': {}, 'system_zone': 'Asia/Shanghai',
        'sound_volume': 25, 'theme': 'auto', 'hemisphere': 'auto',
        'celebrations': True, 'weather_capsule': True, 'focus_capsule': True,
        'bubble': True, 'offered_tip': False, 'maximized_exclusions': [],
        'reminders': {'active_start': '08:00', 'active_end': '22:00'},
        'reminder_snooze': 0, 'notification_mode': 'retain', 'deferred_notifications': {}, 'rain_notice': {},
        'weather': {'rain_hours': 3, 'rain_probability': 60}, 'battery_notice': '', 'growth_bonus': False,
        'ai': {'persona': True, 'stream': True, 'base_url': '', 'model': '', 'provider': 'compatible'},
    })


def data_path():
    if override := os.environ.get('LUMI_DATA_DIR'):
        return Path(override)
    if os.name == 'nt':
        return Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData' / 'Local')) / 'LumiFriends'
    return Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local' / 'share')) / 'LumiFriends'


def init_logging(directory):
    directory.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(directory / 'diagnostics.log', maxBytes=512_000,
                                  backupCount=2, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


class Store:
    def __init__(self, directory):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.settings_path = directory / 'settings.json'
        self.settings = default_settings()
        if self.settings_path.exists():
            try:
                self.settings = merge(self.settings, self._settings(json.loads(
                    self.settings_path.read_text(encoding='utf-8'))))
            except (ValueError, OSError, TypeError, KeyError):
                self.settings_path.replace(directory / f'settings-unreadable-{int(clock.time())}.json')
                logging.warning('Unreadable settings moved to recovery copy')
        self.db = sqlite3.connect(directory / 'content.sqlite3')
        self.db.row_factory = sqlite3.Row
        version = self.db.execute('PRAGMA user_version').fetchone()[0]
        if version > SETTINGS_VERSION:
            self.db.close()
            raise ValueError('数据库版本较新，请使用更新的应用程序')
        if version == 0:
            if self.db.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]:
                with sqlite3.connect(directory / 'content-pre-migration.sqlite3') as backup:
                    self.db.backup(backup)
            self.db.executescript('''
                BEGIN;
                CREATE TABLE IF NOT EXISTS entry (
                  id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
                  updated REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS entry_kind ON entry(kind, updated DESC);
                CREATE TABLE IF NOT EXISTS marker (key TEXT PRIMARY KEY, created REAL NOT NULL);
                PRAGMA user_version=1;
                COMMIT;
            ''')
        self.db.execute('PRAGMA journal_mode=WAL')

    @staticmethod
    def _settings(values):
        finite_json(values)
        if not isinstance(values, dict) or values.get('version') != SETTINGS_VERSION:
            raise ValueError('设置版本不兼容')
        # Only keys from the supported schema can be imported. Credentials are stored separately.
        def allowed(incoming, schema):
            result = {}
            for key, value in incoming.items():
                if key not in schema:
                    continue
                default = schema[key]
                if isinstance(default, dict) and default:
                    if isinstance(value, dict):
                        result[key] = allowed(value, default)
                elif default is None or type(value) is type(default):
                    result[key] = value
            return result
        result = allowed(values, default_settings())
        from .ai_profiles import sanitize_profiles
        result['ai_profiles'] = sanitize_profiles(result.get('ai_profiles', []))
        if 'quick_menu' in result and 'slots' in result['quick_menu']:
            from .quick_menu import validate_slots
            result['quick_menu']['slots'] = validate_slots(result['quick_menu']['slots'])
        role = result.get('character',{})
        if ('visible_height_dip' in role and not 80 <= role['visible_height_dip'] <= 300
                or 'active_id' in role and role['active_id'] not in default_settings()['character']['available_ids']):
            raise ValueError('角色设置无效')
        position = result.get('position')
        if position is not None and (not isinstance(position,dict) or not isinstance(position.get('screen'),str)
                or any(type(position.get(axis)) not in (int,float) or not -4 <= position[axis] <= 4
                       for axis in ('x','y'))):
            raise ValueError('位置设置无效')
        if result.get('schedule_zone'):
            ZoneInfo(result['schedule_zone'])
        for key in ('work_minutes','short_break_minutes','long_break_minutes','rounds_before_long_break'):
            if result.get('focus',{}).get(key,1) <= 0:
                raise ValueError('专注设置无效')
        timer = result.get('focus_timer',{})
        if (timer and timer.get('phase','work') not in ('work','short','long')
                or timer.get('running') and type(timer.get('wall_due')) not in (int,float)):
            raise ValueError('专注状态无效')
        for city in result.get('cities', []) + result.get('clocks', []):
            if not isinstance(city, dict) or not isinstance(city.get('id'), str) or not isinstance(city.get('name'), str):
                raise ValueError('城市条目格式错误')
            ZoneInfo(city['timezone'])
            for key,limit in (('lat',90),('lon',180)):
                if key in city:
                    coordinate=float(city[key])
                    if isinstance(city[key],bool) or not -limit <= coordinate <= limit:
                        raise ValueError('经纬度超出范围')
                    city[key]=coordinate
        if any('lat' not in city or 'lon' not in city for city in result.get('cities',[])):
            raise ValueError('天气城市缺少经纬度')
        # Retire automatically inserted locations from pre-1.0.2 settings.
        # Manual favorites and independently added clocks remain user choices.
        legacy = {city['id'] for city in result.get('cities', [])
                  if city.get('preset') and (city['id'] == '1810458'
                  or city['name'].casefold() in ('高密', '临沂', 'gaomi', 'linyi'))}
        if legacy:
            result['cities'] = [city for city in result['cities'] if city['id'] not in legacy]
            if result.get('active_city') in legacy:
                result['active_city'] = None
                result['default_city_resolved'] = False
        if 'active_city' in result and not any(city['id'] == result['active_city']
                                              for city in result.get('cities', [])):
            result['active_city'] = None
        result.setdefault('weather', {})['city_preset'] = None
        result.setdefault('clock', {})['favorite_city_queries'] = copy.deepcopy(
            config('app_defaults')['clock']['favorite_city_queries'])
        return result

    def save(self):
        atomic_json(self.settings_path, self.settings)

    def rows(self, kind=None):
        if kind is None:
            rows = self.db.execute('SELECT * FROM entry ORDER BY updated DESC')
        else:
            rows = self.db.execute('SELECT * FROM entry WHERE kind=? ORDER BY updated DESC', (kind,))
        return [dict(json.loads(row['payload']), id=row['id'], kind=row['kind'],
                     updated=row['updated']) for row in rows]

    def put(self, kind, values, item_id=None, updated=None):
        if kind not in CONTENT_KINDS:
            raise ValueError('未知内容类型')
        item_id = item_id or uuid4().hex
        fields = {key: value for key, value in values.items() if key not in ('id', 'kind', 'updated')}
        with self.db:
            self.db.execute('''INSERT INTO entry VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET kind=excluded.kind,payload=excluded.payload,updated=excluded.updated
            ''', (item_id, kind, json.dumps(fields, ensure_ascii=False, allow_nan=False),
                  clock.time() if updated is None else updated))
        return item_id

    def delete(self, item_id):
        with self.db:
            self.db.execute('DELETE FROM entry WHERE id=?', (item_id,))

    def marked(self, key):
        return self.db.execute('SELECT 1 FROM marker WHERE key=?', (key,)).fetchone() is not None

    def mark(self, key):
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO marker VALUES (?,?)', (key, clock.time()))

    def export(self, path):
        settings = copy.deepcopy(self.settings)
        # Local-only state is restored independently on the destination computer.
        for key in ('position', 'focus_timer', 'offered_tip', 'paused', 'deferred_notifications'):
            settings.pop(key, None)
        if isinstance(settings.get('ai'),dict):
            settings['ai'] = {k:v for k,v in settings['ai'].items() if k in default_settings()['ai']}
        from .ai_profiles import sanitize_profiles
        settings['ai_profiles'] = sanitize_profiles(settings.get('ai_profiles', []))
        if isinstance(settings.get('voice'),dict):
            settings['voice'] = {k:v for k,v in settings['voice'].items() if k in default_settings()['voice']}
        settings['startup']['autostart'] = False
        settings['window']['click_through'] = False
        atomic_json(path, {'format': 'lumi-friends-backup', 'version': 1,
                           'settings': settings, 'entries': self.rows()})

    @staticmethod
    def read_backup(path):
        if path.stat().st_size > 96 * 1024 * 1024:
            raise ValueError('备份超过 96 MB')
        raw = json.loads(path.read_text(encoding='utf-8'))
        finite_json(raw)
        if not isinstance(raw,dict) or raw.get('format') != 'lumi-friends-backup' or raw.get('version') != 1:
            raise ValueError('备份格式或版本不兼容')
        try:
            settings = Store._settings(raw['settings'])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError('备份设置无效') from exc
        entries = raw.get('entries')
        if not isinstance(entries, list):
            raise ValueError('缺少内容列表')
        ids = set()
        for entry in entries:
            if (not isinstance(entry, dict) or entry.get('kind') not in CONTENT_KINDS
                    or not isinstance(entry.get('id'), str) or entry['id'] in ids
                    or not isinstance(entry.get('updated'), (int, float))):
                raise ValueError('备份条目格式无效或重复')
            try:
                Store.validate_entry(entry)
            except (TypeError,ValueError,KeyError) as exc:
                raise ValueError('备份含格式无效的条目') from exc
            ids.add(entry['id'])
        return settings, entries

    @staticmethod
    def validate_entry(entry):
        kind = entry['kind']
        if not entry['id'] or len(entry['id']) > 200:
            raise ValueError('条目 ID 无效')
        if kind == 'memory':
            if (not isinstance(entry.get('text'), str) or not entry['text'].strip()
                    or len(entry['text']) > 2000 or type(entry.get('included')) is not bool):
                raise ValueError('记忆内容格式无效')
            return
        if kind == 'shortcut':
            from .shortcuts import validate_shortcut
            validate_shortcut(entry, require_exists=False)
            return
        if kind == 'chat_message':
            if (entry.get('role') not in ('user', 'assistant')
                    or entry.get('character') not in ('penguin', 'otter', 'dragon', 'lumi')
                    or not isinstance(entry.get('content'), str)
                    or not entry['content'].strip() or len(entry['content']) > 32000
                    or entry.get('message_kind', 'chat') not in ('chat', 'proactive', 'task')
                    or entry.get('status', 'complete') not in ('complete', 'interrupted')):
                raise ValueError('聊天记录格式无效')
            at = datetime.fromisoformat(entry['at'])
            if at.tzinfo is None:
                raise ValueError('聊天记录时间缺少时区')
            return
        if kind == 'focus':
            if entry.get('phase') not in ('work','short','long') or not isinstance(entry.get('total',0),(int,float)):
                raise ValueError('专注记录无效')
            return
        if not isinstance(entry['title'],str) or not entry['title'].strip():
            raise ValueError('条目标题无效')
        for field in ('body','memo','author','page','cover'):
            if not isinstance(entry.get(field,''),str):
                raise ValueError('条目文字无效')
        if kind in ('task','event','reflection','idea') and (kind == 'event' or entry.get('day')):
            date.fromisoformat(entry['day'])
        if kind == 'event':
            zone=ZoneInfo(entry['zone'])
            if entry.get('hour'):
                hour=time.fromisoformat(entry['hour'])
                candidate=datetime.combine(date.fromisoformat(entry['day']),hour,zone)
                validate_wall_clock(candidate)
            if type(entry.get('lead',0)) is not int or not 0 <= entry.get('lead',0) <= 10080:
                raise ValueError('日程提醒无效')

    def import_backup(self, settings, entries, restore_settings):
        # Validate the complete import before inserting anything, including
        # callers other than the file picker. A failed settings write rolls the
        # content transaction back rather than reporting a partial import.
        if restore_settings:
            self._settings(settings)
        for entry in entries:
            finite_json(entry)
            self.validate_entry(entry)
        existing = {entry['id'] for entry in self.rows()}
        inserted = 0
        updated = None
        with self.db:
            for entry in entries:
                if entry['id'] in existing:
                    continue
                fields = {k: v for k, v in entry.items() if k not in ('kind', 'id', 'updated')}
                self.db.execute('INSERT INTO entry VALUES (?, ?, ?, ?)',
                                (entry['id'], entry['kind'], json.dumps(fields, ensure_ascii=False),
                                 entry['updated']))
                inserted += 1
            if restore_settings:
                settings = copy.deepcopy(settings)
                settings.setdefault('startup', {}).pop('autostart', None)
                settings.setdefault('window', {}).pop('click_through', None)
                updated = merge(self.settings, settings)
                atomic_json(self.settings_path, updated)
        if updated is not None:
            self.settings.clear()
            self.settings.update(updated)
        return inserted

    def cleanup(self):
        with self.db:
            self.db.execute('DELETE FROM marker WHERE created < ?', (clock.time() - 90 * 86400,))

    def close(self):
        self.save()
        self.db.close()


def schedule_zone(settings):
    zone = settings.get('schedule_zone') or settings.get('system_zone')
    if zone:
        try:
            return ZoneInfo(zone)
        except (ValueError, KeyError):
            pass
    return datetime.now().astimezone().tzinfo


def local_time(settings, at=None):
    return datetime.fromtimestamp(clock.time() if at is None else at, schedule_zone(settings))


def quiet_hours(now, start, end):
    current = now.strftime('%H:%M')
    if start == end:
        return True
    if start < end:
        return start <= current < end
    return current >= start or current < end


def annual_date(base, year):
    if base.month == 2 and base.day == 29:
        try:
            return base.replace(year=year)
        except ValueError:
            return date(year, 2, 28)
    return base.replace(year=year)


def validate_wall_clock(when):
    if when.astimezone(UTC).astimezone(when.tzinfo).replace(tzinfo=None) != when.replace(tzinfo=None):
        raise ValueError('日程时刻在夏令时切换中不存在，请换一个明确时刻。')
    if when.replace(fold=0).utcoffset() != when.replace(fold=1).utcoffset():
        raise ValueError('日程时刻在夏令时切换中重复，请换一个明确时刻。')


def event_occurrence(entry, now):
    zone = ZoneInfo(entry.get('zone', 'Asia/Shanghai'))
    local = now.astimezone(zone)
    day = date.fromisoformat(entry['day'])
    hour = time.fromisoformat(entry.get('hour', '') or '00:00')
    if entry.get('annual') and local.year >= day.year:
        original = day
        day = annual_date(original, local.year)
        passed = day < local.date() if not entry.get('hour') else (
            datetime.combine(day, hour, zone).timestamp() < now.timestamp() - 180)
        if passed:
            day = annual_date(original, local.year + 1)
    return datetime.combine(day, hour, zone)


def event_label(entry, now):
    occurrence = event_occurrence(entry, now)
    if not entry.get('hour'):
        delta = (occurrence.date() - now.astimezone(occurrence.tzinfo).date()).days
        return '今天' if delta == 0 else f'{abs(delta)} 天后' if delta > 0 else f'已过 {abs(delta)} 天'
    seconds = int(occurrence.timestamp() - now.timestamp())
    days, remainder = divmod(max(0, seconds), 86400)
    hours, minutes = divmod(remainder // 60, 60)
    if seconds < 0:
        return '已到时间' if seconds > -180 else '已过期'
    return f'{days} 天 {hours:02d} 小时 {minutes:02d} 分'


class FocusTimer:
    """Use wall deadlines across reboot and monotonic deadlines across wall-clock jumps."""
    def __init__(self, settings, persist, complete, now=clock.time, mono=clock.monotonic):
        self.settings, self.persist, self.complete = settings, persist, complete
        self.now, self.mono = now, mono
        self.state = dict(settings.get('focus_timer', {}))
        self.deadline = None
        self.last_wall, self.last_mono = now(), mono()
        if self.running:
            self.deadline = self.last_mono + (self.state['wall_due'] - self.last_wall)

    @property
    def phase(self):
        return self.state.get('phase', 'work')

    @property
    def running(self):
        return bool(self.state.get('running'))

    @property
    def active(self):
        return self.running or bool(self.state.get('remaining'))

    def duration(self):
        return self.settings['focus'][self.phase + '_minutes' if self.phase == 'work'
                                      else self.phase + '_break_minutes'] * 60

    def remaining(self):
        if self.running and self.deadline is not None:
            return max(0, self.deadline - self.mono())
        return self.state.get('remaining', self.duration())

    def save(self):
        self.settings['focus_timer'] = dict(self.state)
        self.persist()

    def start(self, task=None):
        if self.running:
            return
        supplied = self.state.pop('remaining', self.duration())
        wall, mono = self.now(), self.mono()
        self.state.update(running=True, wall_due=wall + supplied)
        self.state.setdefault('total', supplied)
        self.state.setdefault('id', uuid4().hex)
        if self.phase == 'work' and task and not self.state.get('task'):
            self.state['task'] = task
        self.deadline = mono + supplied
        self.last_wall, self.last_mono = wall, mono
        self.save()

    def pause(self):
        if self.running:
            self.state.update(running=False, remaining=self.remaining())
            self.deadline = None
            self.save()

    def stop(self):
        self.deadline = None
        self.state = {}
        self.save()

    def advance(self, finished):
        previous = dict(self.state, phase=self.phase)
        round_index = self.state.get('round', 0)
        if self.phase == 'work':
            round_index += 1
            phase = 'long' if round_index % self.settings['focus']['rounds_before_long_break'] == 0 else 'short'
        else:
            phase = 'work'
        self.state = {'phase': phase, 'round': round_index}
        self.deadline = None
        if finished:
            self.complete(previous)
        self.save()
        if finished and self.settings['focus']['auto_start_next']:
            self.start()

    def tick(self):
        if not self.running:
            return
        wall, mono = self.now(), self.mono()
        jump = (wall - self.last_wall) - (mono - self.last_mono)
        # On Windows the monotonic clock may pause across suspend. A visible clock
        # change is handled by recomputing the persisted wall deadline.
        if abs(jump) >= 2:
            self.state['wall_due'] = wall + max(0, self.deadline - mono)
            self.save()
        self.last_wall, self.last_mono = wall, mono
        if self.remaining() <= 0:
            self.advance(True)

    def resumed(self):
        if self.running:
            self.deadline = self.mono() + self.state['wall_due'] - self.now()
            self.last_wall, self.last_mono = self.now(), self.mono()
            self.tick()
