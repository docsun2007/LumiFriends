"""Pet main-action scheduler and natural Easter egg rules."""
from collections import deque
from dataclasses import dataclass
import operator
import random
import time

from .data import config

CATALOG = config('behavior_catalog')
ACTIONS = {item['id']: item for item in CATALOG['behaviors']}
CHARACTERS = {item['id']: item for item in config('character_manifest')['characters']}
EGG_CONFIG = config('easter_eggs')
EGGS = {item['id']: item for item in EGG_CONFIG['easter_eggs']}
COMPARE = {'eq': operator.eq, 'gte': operator.ge, 'lte': operator.le}
AUTO_ACTIONS = frozenset(('walk', 'stretch', 'yawn', 'weather', 'easter_egg'))
DIRECT_ACTIONS = frozenset(('drag', 'drop', 'pet', 'wake', 'welcome'))
AUTO_GAP = CATALOG['scheduler']['minimum_gap_between_automatic_base_actions_ms']/1000


def matches(rule, context):
    if 'all' in rule:
        return all(matches(item, context) for item in rule['all'])
    if 'any' in rule:
        return any(matches(item, context) for item in rule['any'])
    actual = context.get(rule['var'])
    if actual is None:
        return False
    try:
        return COMPARE[rule['op']](actual, rule['value'])
    except TypeError:
        return False


@dataclass
class Action:
    name: str
    start: float
    end: float
    priority: int
    egg: dict | None = None
    manual: bool = False
    variant: str = ''


class Behavior:
    def __init__(self, character, settings, discovered, rng=None, now=time.monotonic):
        self.character, self.settings, self.discovered = character, settings, discovered
        self.now, self.rng = now, rng or random.Random()
        self.action = None
        self.focus = self.sleep = self.quiet = self.paused = self.hidden = self.menu = False
        self.last_auto = now()
        self.blinks_until = 0
        self.next_blink = now() + self.rng.uniform(3, 7)
        self.next_action = {name: now()+self.interval(name) for name in ('walk', 'stretch', 'yawn')}
        self.next_idle = now() + self.rng.uniform(120, 300)
        self.visible_start, self.hidden_at = now(), None
        self.cooldowns = {}
        self.natural_times = deque()
        self.visible_eggs = 0
        self.pending = None
        self.preview_at = -1e8
        self.pet_times = deque()
        self.environment = None
        self._suppressed = False

    def reset_opportunities(self, now):
        self.next_action = {name: now+self.interval(name) for name in self.next_action}
        self.next_idle = now+self.rng.uniform(120, 300)
        self.next_blink = now+self.rng.uniform(3, 7)
        self.blinks_until = 0

    def interval(self, name):
        span = ACTIONS[name]['candidate_interval_ms']
        return self.rng.uniform(span['min'], span['max'])/1000

    def set_visible(self, shown):
        now = self.now()
        if shown and self.hidden:
            if self.hidden_at is None or now - self.hidden_at >= 1800:
                self.visible_start, self.visible_eggs = now, 0
            else:
                self.visible_start += now - self.hidden_at
            self.last_auto = now
            self.reset_opportunities(now)
        if not shown and not self.hidden:
            self.hidden_at = now
            self.pending = self.action = None
        self.hidden = not shown

    def swap(self, character):
        if self.character != character:
            self.action = self.pending = None
        self.character = character

    def play(self, name, *, priority=None, duration=None, egg=None, manual=False, variant=''):
        now = self.now()
        item = ACTIONS.get(name, {})
        priority = item.get('priority', 35) if priority is None else priority
        automatic = name in AUTO_ACTIONS and not manual
        if self.hidden or self.paused or (self.menu and name not in DIRECT_ACTIONS and not manual):
            return False
        if automatic and (self.focus or self.sleep or self.quiet):
            return False
        if self.action and now < self.action.end and priority < self.action.priority:
            return False
        if (self.action and now < self.action.end and priority == self.action.priority
                and automatic and not self.action.manual):
            return False
        if duration is None:
            span = item.get('duration_ms')
            duration = self.rng.uniform(span['min'], span['max'])/1000 if span else float('inf')
        self.action = Action(name, now, now+duration, priority, egg, manual, variant)
        return True

    def start_drag(self):
        self.pending = None
        self.play('drag', priority=110)

    def drop(self):
        self.action = None
        self.last_auto = self.now()
        self.play('drop', priority=100, duration=.43)

    def pet(self, period):
        now = self.now()
        self.pet_times.append(now)
        while self.pet_times and self.pet_times[0] < now-10:
            self.pet_times.popleft()
        self.play('pet')
        self.offer('pet_interaction_completed', period)

    def context(self, period, event):
        e = self.environment
        while self.pet_times and self.pet_times[0] < self.now()-10:
            self.pet_times.popleft()
        return {
            'weather.available': bool(e and e.available),
            'weather.is_current': bool(e and e.current),
            'weather.category': e.category if e else None,
            'weather.temperature_c': e.temperature if e else None,
            'weather.wind_m_s': e.wind if e else None,
            'time.period': period, 'session.visible_minutes': (self.now()-self.visible_start)/60,
            'interaction.pet_count_last_10s': len(self.pet_times),
            'focus.just_completed': event == 'focus_completed',
        }

    def offer(self, event, period):
        if (self.hidden or self.paused or self.quiet or self.focus or self.sleep or self.menu
                or not self.settings['behavior']['easter_eggs_enabled']
                or (self.action and self.action.name in ('drag', 'drop'))):
            return
        now = self.now()
        while self.natural_times and self.natural_times[0] < now-3600:
            self.natural_times.popleft()
        if (len(self.natural_times) >= 2 or self.visible_eggs >= 3
                or now < self.cooldowns.get('global', 0)
                or now < self.cooldowns.get(self.character, 0)):
            return
        context = self.context(period, event)
        eligible = [egg for egg in EGGS.values() if egg['character_id'] == self.character
                    and now >= self.cooldowns.get(egg['id'], 0)
                    and event in egg['natural_trigger']['events']
                    and matches(egg['natural_trigger']['conditions'], context)]
        if eligible:
            egg = self.rng.choice(eligible)
            if self.rng.random() < egg['natural_trigger']['chance_per_eligible_event']:
                self.pending = (egg, now+10)

    def preview(self, egg_id):
        now = self.now()
        egg = EGGS[egg_id]
        if (now-self.preview_at < 1.2 or self.character != egg['character_id']
                or self.hidden or self.paused or (self.action and self.action.name in ('drag', 'drop'))):
            return False
        if self.play('easter_egg', duration=egg['duration_ms']/1000, egg=egg,
                     priority=egg['base_priority_manual'], manual=True):
            self.preview_at = now
            return True
        return False

    def tick(self, period, allow_walk=True):
        now = self.now()
        if self.hidden or self.paused:
            self.action = self.pending = None
            self._suppressed = True
            return
        if now >= self.next_blink:
            self.blinks_until = now + self.rng.uniform(.11, .19)
            self.next_blink = now + self.interval('blink')
        suppressed = self.focus or self.sleep or self.quiet or self.menu
        if suppressed:
            self.pending = None
        if (self.action and not self.action.manual and self.action.name in AUTO_ACTIONS
                and (suppressed or self.action.name == 'walk' and not allow_walk)):
            self.action = None
            self.last_auto = now
        if self._suppressed and not suppressed:
            self.reset_opportunities(now)
            self.last_auto = now
        self._suppressed = bool(suppressed)
        if self.action and now >= self.action.end:
            finished = self.action
            self.action = None
            if not finished.manual and finished.name in AUTO_ACTIONS:
                self.last_auto = now
                if finished.name in self.next_action:
                    self.next_action[finished.name] = now+self.interval(finished.name)
        if self.action or self.focus or self.sleep or self.quiet or self.menu:
            return
        if now >= self.next_idle:
            self.next_idle = now + self.rng.uniform(120, 300)
            self.offer('idle_opportunity', period)
        if self.pending:
            egg, expiry = self.pending
            self.pending = None
            if now <= expiry and self.play('easter_egg', duration=egg['duration_ms']/1000,
                                           egg=egg, priority=egg['base_priority_automatic']):
                self.visible_eggs += 1
                self.natural_times.append(now)
                self.cooldowns.update({egg['id']: now+egg['automatic_cooldown_ms']/1000,
                                       self.character: now+900, 'global': now+600})
                self.discovered(egg)
                return
        if now - self.last_auto < AUTO_GAP:
            return
        due = [name for name, at in self.next_action.items()
               if now >= at and (name != 'walk' or allow_walk)]
        if due:
            name = self.rng.choices(due, [4 if name == 'walk' else 2 for name in due])[0]
            if self.play(name):
                self.last_auto = now
