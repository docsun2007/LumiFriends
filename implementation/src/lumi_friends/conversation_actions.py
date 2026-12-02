"""Explicit local chat commands for reminders, tasks and focus.

Parsing only produces a draft. Call execute_action after presenting its summary
and obtaining confirmation; model replies are never passed to this module.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from zoneinfo import ZoneInfo

from .data import Store, local_time


_NUM = r'(?:\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百]+|半)'
_PREFIX = re.compile(r'^(?:(?:请帮我|请|帮我|麻烦你|麻烦)\s*)*')
_DURATION = re.compile(rf'^({_NUM})\s*(分钟|分|小时|钟头)$')
_KINDS = frozenset(('reminder', 'task_add', 'task_complete', 'focus_start', 'focus_pause', 'focus_resume'))
REMINDER_HELP = '请写明时间和内容，例如“20分钟后提醒我取快递”或“明天上午9点提醒我开会”。'
TASK_HELP = '请写明待办标题，例如“添加待办：写报告”或“完成待办：写报告”。'


@dataclass(frozen=True)
class ActionDraft:
    kind: str
    title: str = ''
    when: datetime | None = None
    minutes: int = 0

    @property
    def summary(self):
        if self.kind == 'reminder':
            zone = _zone_name(self.when)
            return f'创建提醒：{self.title}\n时间：{self.when:%Y-%m-%d %H:%M:%S}（{zone}）\n程序未运行时不会唤醒电脑；下次启动后会补发未送达提醒。'
        if self.kind == 'task_add':
            return f'加入今天的待办：{self.title}'
        if self.kind == 'task_complete':
            return f'标记待办完成：{self.title}\n只匹配完全相同的标题；同名任务需到待办列表选择。'
        if self.kind == 'focus_start':
            return f'开始本轮 {self.minutes} 分钟专注。\n不会改变以后的默认时长，也不会覆盖已有计时。'
        if self.kind == 'focus_pause':
            return '暂停当前专注计时，保留剩余时间。'
        if self.kind == 'focus_resume':
            return '恢复已暂停的专注计时，继续剩余时间。'
        raise ValueError('不支持的本地操作。')


def _zone_name(when):
    if not isinstance(when, datetime) or when.tzinfo is None or when.utcoffset() is None:
        raise ValueError('提醒时间需要包含时区。')
    name = getattr(when.tzinfo, 'key', None)
    if name:
        ZoneInfo(name)
        return name
    if when.utcoffset() == timedelta(0):
        return 'UTC'
    raise ValueError('请先在设置中选择有效的 IANA 作息时区，再创建聊天提醒。')


def _number(value):
    if value == '半':
        return .5
    if re.fullmatch(r'\d+(?:\.\d+)?', value):
        return float(value)
    digits = {'零':0, '〇':0, '一':1, '二':2, '两':2, '三':3, '四':4,
              '五':5, '六':6, '七':7, '八':8, '九':9}
    if value in digits:
        return digits[value]
    # Canonical values such as 十五、二十五、一百二十; reject shorthand 一百二.
    match = re.fullmatch(r'(?:([一二两三四五六七八九])百)?(?:零)?(?:([一二两三四五六七八九]?)十)?([一二两三四五六七八九]?)', value)
    if not match or not any(match.groups()) and '十' not in value:
        raise ValueError('请用明确的数字，例如 20 分钟或 9:30。')
    hundred, ten, one = match.groups()
    if hundred and one and ten is None and '零' not in value:
        raise ValueError('请用明确的数字，例如 120 分钟。')
    return (digits[hundred]*100 if hundred else 0) + ((digits.get(ten,1))*10 if ten is not None else 0) + digits.get(one,0)


def _minutes(value, maximum):
    match = _DURATION.fullmatch(value.strip())
    if not match:
        raise ValueError('请填写明确的时长，例如 25 分钟或半小时。')
    amount = _number(match[1]) * (60 if match[2] in ('小时','钟头') else 1)
    if not 1 <= amount <= maximum or amount != int(amount):
        raise ValueError(f'时长需为 1 到 {maximum} 的整数分钟。')
    return int(amount)


def _title(value):
    value = value.strip().strip('“”"').strip()
    if not value or len(value) > 200 or any(ord(char) < 32 for char in value):
        raise ValueError('标题需要 1 到 200 个字符，且不含换行或控制字符。')
    return value


def _wall_time(value, now):
    _zone_name(now)
    value = value.strip()
    offset = None
    for prefix, days in (('今天',0),('明天',1),('后天',2),('今晚',0),('今早',0)):
        if value.startswith(prefix):
            offset = days
            value = value[len(prefix):].strip()
            if prefix == '今晚':
                value = '晚上' + value
            elif prefix == '今早':
                value = '上午' + value
            break
    period = ''
    for prefix in ('凌晨','早上','上午','中午','下午','晚上'):
        if value.startswith(prefix):
            period = prefix
            value = value[len(prefix):].strip()
            break
    match = re.fullmatch(rf'({_NUM})\s*(?::|：|点|时)(?:(半)|\s*({_NUM})\s*分?)?', value)
    if not match:
        raise ValueError(REMINDER_HELP)
    hour = _number(match[1])
    minute = 30 if match[2] else _number(match[3]) if match[3] else 0
    if hour != int(hour) or minute != int(minute) or not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError('请填写有效时刻，例如 09:30 或下午3点半。')
    hour, minute = int(hour), int(minute)
    if period in ('下午','晚上'):
        if not 1 <= hour <= 12:
            raise ValueError('下午或晚上请使用 1 到 12 点，或直接填写 24 小时时刻。')
        if period == '晚上' and hour == 12:
            raise ValueError('“晚上12点”可能跨日，请明确使用明天00:00等时刻。')
        hour = hour % 12 + 12
    elif period in ('凌晨','早上','上午'):
        if not 0 <= hour <= 12:
            raise ValueError('上午请使用 0 到 12 点，或直接填写 24 小时时刻。')
        if period == '凌晨' and hour == 12:
            hour = 0
    elif period == '中午':
        if not 11 <= hour <= 13:
            raise ValueError('中午请使用 11 到 13 点，或直接填写 24 小时时刻。')
    day = now.date() + timedelta(days=offset or 0)
    candidate = datetime(day.year,day.month,day.day,hour,minute,tzinfo=now.tzinfo)
    if offset is None and candidate.timestamp() <= now.timestamp():
        candidate += timedelta(days=1)
    if candidate.timestamp() <= now.timestamp():
        raise ValueError('这个提醒时刻已经过去，请填写未来的时间。')
    # Reject nonexistent and ambiguous local times rather than silently moving a reminder.
    if datetime.fromtimestamp(candidate.timestamp(),now.tzinfo).replace(tzinfo=None) != candidate.replace(tzinfo=None):
        raise ValueError('该时刻在夏令时切换中不存在，请换一个明确时刻。')
    if candidate.replace(fold=0).utcoffset() != candidate.replace(fold=1).utcoffset():
        raise ValueError('该时刻在夏令时切换中重复，请换一个明确时刻。')
    return candidate


def parse_action(text, now):
    """Return a confirmation draft for an explicit supported user command only."""
    if not isinstance(text,str) or not text.strip():
        return None
    text = _PREFIX.sub('',text.strip()).rstrip('。！!').strip()
    if text in ('暂停专注','暂停番茄钟','先暂停专注'):
        return ActionDraft('focus_pause')
    if text in ('继续专注','恢复专注','恢复番茄钟','继续番茄钟'):
        return ActionDraft('focus_resume')
    match = re.fullmatch(rf'(?:陪我|帮我)?(?:开始)?专注\s*({_NUM}\s*(?:分钟|分|小时|钟头))',text)
    if not match:
        match = re.fullmatch(rf'开始\s*({_NUM}\s*(?:分钟|分|小时|钟头))\s*专注',text)
    if match:
        return ActionDraft('focus_start',minutes=_minutes(match[1],240))
    if text in ('开始专注','陪我专注'):
        raise ValueError('请写明本轮时长，例如“陪我专注25分钟”。')
    match = re.fullmatch(r'(?:把|将)(.+?)(?:加入|添加到)待办',text)
    if not match:
        match = re.fullmatch(r'(?:添加|新增|新建)待办\s*[:：]?\s*(.*)',text)
    if match:
        return ActionDraft('task_add',title=_title(match[1]))
    match = re.fullmatch(r'完成待办\s*[:：]?\s*(.*)',text)
    if not match:
        match = re.fullmatch(r'(?:把|将)待办\s*[“"「]?(.*?)[”"」]?\s*标记(?:为)?完成',text)
    if match:
        return ActionDraft('task_complete',title=_title(match[1]))
    match = re.fullmatch(r'(?:在)?(.{1,60}?)\s*提醒我\s*[:：]?\s*(.*)',text)
    if match and re.match(r'^(?:\d|[零〇一二两三四五六七八九十百半]|今天|明天|后天|今晚|今早|凌晨|上午|下午|早上|晚上|中午)',match[1]):
        _zone_name(now)
        timing = match[1].strip()
        if timing.endswith('后'):
            minutes = _minutes(timing[:-1],10080)
            when = datetime.fromtimestamp(now.timestamp()+minutes*60,now.tzinfo)
        else:
            when = _wall_time(timing,now)
        return ActionDraft('reminder',title=_title(match[2]),when=when)
    if text.startswith('提醒我'):
        raise ValueError(REMINDER_HELP)
    return None


def _refresh(c, kind=None):
    if hasattr(c,'content_changed'):
        c.content_changed()
    center = getattr(c,'center',None)
    if center and kind in getattr(center,'entries',{}):
        center.entries[kind].reload()


def execute_action(c, draft, *, now=None):
    """Execute a confirmed draft; revalidate time and current state at confirmation."""
    if not isinstance(draft,ActionDraft) or draft.kind not in _KINDS:
        raise ValueError('不支持的本地操作。')
    now = now or local_time(c.s)
    if draft.kind == 'reminder':
        title = _title(draft.title)
        zone = _zone_name(draft.when)
        if draft.when.timestamp() <= now.timestamp():
            raise ValueError('确认时提醒时间已过，请重新设置一个未来时刻。')
        if draft.when.timestamp()-now.timestamp() > 366*86400:
            raise ValueError('聊天提醒最多可设置到未来一年；更远日期请在日程页设置。')
        value = dict(title=title,day=draft.when.date().isoformat(),hour=draft.when.strftime('%H:%M:%S'),
                     zone=zone,annual=False,lead=0,notify=True,symbol='event',dress=False,body='',
                     chat_reminder=True,chat_reminder_delivered=False)
        Store.validate_entry(dict(value,id='preview',kind='event'))
        c.store.put('event',value)
        _refresh(c,'event')
        return f'已设置提醒：{title}。时间：{draft.when:%Y-%m-%d %H:%M:%S}（{zone}）。'
    if draft.kind == 'task_add':
        title = _title(draft.title)
        value = dict(title=title,day=now.date().isoformat(),body='',done=False)
        c.store.put('task',value)
        _refresh(c,'task')
        return f'已加入今天的待办：{title}。'
    if draft.kind == 'task_complete':
        title = _title(draft.title)
        entries = [entry for entry in c.store.rows('task') if entry['title'] == title]
        if not entries:
            raise ValueError('没有找到完全同名的待办，请到“日程与待办”确认标题。')
        if len(entries) != 1:
            raise ValueError('有多条同名待办，请到“日程与待办”选择要完成的那一条。')
        entry = entries[0]
        if entry.get('done'):
            return f'这项待办已经完成：{title}。'
        c.store.put('task',dict(entry,done=True),entry['id'])
        _refresh(c,'task')
        return f'已完成待办：{title}。'
    if draft.kind == 'focus_start':
        if type(draft.minutes) is not int or not 1 <= draft.minutes <= 240:
            raise ValueError('本轮专注需为 1 到 240 的整数分钟。')
        if c.focus.active:
            raise ValueError('已有进行中或暂停的计时。请先恢复它，或到专注面板结束后再开始新一轮。')
        c.focus.stop()
        c.focus.state = dict(phase='work',remaining=draft.minutes*60,total=draft.minutes*60)
        c.focus_start()
        return f'已开始 {draft.minutes} 分钟专注。'
    if draft.kind == 'focus_pause':
        if not c.focus.running:
            raise ValueError('当前没有正在运行的计时。')
        c.focus.pause()
        return '已暂停计时，剩余时间已保留。'
    if draft.kind == 'focus_resume':
        if c.focus.running:
            return '计时已经在运行。'
        if not c.focus.active:
            raise ValueError('当前没有可恢复的计时。可以说“陪我专注25分钟”。')
        c.focus_start()
        return '已恢复计时，继续剩余时间。'


def deliver_due_reminders(c, now):
    """Deliver persisted chat reminders once, aggregating missed reminders.

    Invoke on the existing event cadence and skip chat_reminder entries in the
    older calendar loop. Hidden/fullscreen/quiet/locked reminders stay pending
    on disk, including across process exit, and are delivered after recovery.
    """
    from .data import event_occurrence
    if (c.policy.hidden() or c.behavior.quiet or c.s['paused']):
        return 0
    due = []
    for entry in c.store.rows('event'):
        if not entry.get('chat_reminder') or not entry.get('notify'):
            continue
        try:
            when = event_occurrence(entry,now)
            # Editing an event's time in the normal calendar re-arms it. A
            # delivered occurrence must not permanently disable that entry.
            occurrence_key = when.isoformat()
            if (entry.get('chat_reminder_delivered_for') != occurrence_key
                    and when.timestamp() <= now.timestamp()):
                due.append((when,entry))
        except (ValueError,KeyError,TypeError):
            continue
    if not due:
        return 0
    due.sort(key=lambda row: row[0].timestamp())
    if len(due) == 1:
        when, entry = due[0]
        title = '提醒 · '+entry['title']
        body = f'设定时间：{when:%m-%d %H:%M}（{entry["zone"]}）'
    else:
        title = f'有 {len(due)} 项待送达提醒'
        body = '；'.join(entry['title'] for _,entry in due[:5])
        if len(due) > 5:
            body += '……可在日程中查看全部。'
    c.notify(title,body,'chat-reminders',retained=True)
    for when,entry in due:
        c.store.put('event',dict(entry,chat_reminder_delivered=True,
                                chat_reminder_delivered_for=when.isoformat(),
                                chat_reminder_delivered_at=now.isoformat()),entry['id'])
    chat = getattr(c,'chat',None)
    if chat:
        chat.add_local_message(title+'\n'+body,c.behavior.character,kind='task')
    _refresh(c,'event')
    return len(due)
