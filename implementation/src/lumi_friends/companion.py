"""Local, occasional companion messages; no model calls or background uploads.

The controller decides when talking is appropriate. Only eligible foreground
time advances this clock, so returning from a long pause never produces a
backlog of messages. A fresh interval is chosen after every message or reset.
"""
import math
import random


INTERVALS = {
    'quiet': (120 * 60, 180 * 60),
    'moderate': (45 * 60, 90 * 60),
    'lively': (15 * 60, 30 * 60),
}

LINES = {
    'penguin': (
        '我把围巾整理好啦。今天有什么小事，想和我一起完成？',
        '给今天攒一点小小的开心吧。你最近遇到什么有趣的事？',
        '我有个小提议：挑一件十分钟能做完的事，一起开个头？',
        '小企鹅路过，留下一枚问号：你现在最想聊什么？',
        '要不要给今天起个名字？我的备选是“慢慢也能到达”。',
        '想法不用排好队再来。乱糟糟的也可以讲给我听。',
        '双击我就能聊天。我已经给你的新点子留好位置啦。',
    ),
    'otter': (
        '我捧着杯子，陪你待一会儿。有想说的，慢慢讲就好。',
        '事情多的时候，可以只选下一小步。要一起理一理吗？',
        '给自己留一点松快的空隙吧。不用每一分钟都塞满。',
        '如果有个念头总在绕圈，写成一句话，可能就好拿住了。',
        '我收好小石头了。你有什么想记下的，我可以陪你整理。',
        '想聊天就双击我。今天没有必须聊出结论的规定。',
        '休息也可以很小：放松一下肩膀，再决定下一步。',
    ),
    'dragon': (
        '我给书页夹了个书签。你有没有一个想慢慢弄懂的问题？',
        '把一件难事写成三个小问题，常常会更容易开始。要试试吗？',
        '今天有没有一句话，让你想停下来多读一遍？',
        '先写一个不完美的开头也好。修改，总比面对空白容易一些。',
        '有时候，换一种问法就能找到新方向。想一起琢磨什么？',
        '我的小书还开着。双击我，我们可以接着聊。',
        '想读一点，还是想做一点？选一个小目标就够了。',
    ),
    'lumi': (
        '给思绪留一点空白吧。想说话时，我在这里。',
        '今天有什么小片刻，是你想留下来的？',
        '不用急着把所有事情想明白。先说眼前这一件，好吗？',
        '我把尾巴轻轻收好，给你留个安静的位置。',
        '如果想把一个念头写下来，我可以陪你找到第一句话。',
        '路可以慢慢走。你愿意的话，我们一起看看下一小步。',
        '双击我，就能把话接起来。短短一句也可以。',
    ),
}

PERIOD_LINES = {
    'morning': {
        'penguin': '早上好。给今天挑一个小小的起点吧，我陪你出发。',
        'otter': '早上好，先慢慢进入状态。今天想从哪一件事开始？',
        'dragon': '新的一天翻开了。要不要先写下今天最想完成的一件事？',
        'lumi': '早上好。愿今天有一段属于你自己的从容时间。',
    },
    'evening': {
        'penguin': '傍晚啦。今天有没有一件小事，值得我们碰一下翅膀？',
        'otter': '到傍晚了。要不要把剩下的事情理一理，给自己轻一点的安排？',
        'dragon': '傍晚适合放一枚书签。今天有什么想记住的收获？',
        'lumi': '傍晚了。今天的故事，有哪一小段想说给我听？',
    },
}

WEATHER_LINES = {
    'rain': {
        'penguin': '你关注的城市现在有雨。我先备好小伞，你出门前也可以看看天气。',
        'otter': '天气数据里，你关注的城市正在下雨。若要去那里，记得带把伞。',
        'dragon': '你关注的城市显示有雨。出门前，可以再确认一下当地预报。',
        'lumi': '你关注的城市有雨。若要出门，给伞留个位置吧。',
    },
    'snow': {
        'penguin': '你关注的城市显示有雪！先看看天气页，再决定要不要添件衣服。',
        'otter': '你关注的城市显示有雪。若要去那里，出行前看看当地情况吧。',
        'dragon': '天气数据里，你关注的城市有雪。出行安排可以多留一点余地。',
        'lumi': '你关注的城市显示有雪。若要去那里，记得照顾好自己。',
    },
    'hot': {
        'penguin': '你关注的城市体感偏热。我的小围巾先松一松，你也可以看看天气页。',
        'otter': '你关注的城市体感偏热。若身在当地，休息时可以补点水。',
        'dragon': '你关注的城市体感偏热。若要在那里活动，可以避开最热的时候。',
        'lumi': '你关注的城市体感偏热。若身在当地，给自己留些阴凉与休息吧。',
    },
    'cold': {
        'penguin': '你关注的城市体感偏凉。小企鹅的围巾就位啦，出门前也看看温度吧。',
        'otter': '你关注的城市体感偏凉。若身在当地，出门前记得添件合适的衣服。',
        'dragon': '你关注的城市体感偏凉。衣服是否合适，可以先看天气页再决定。',
        'lumi': '你关注的城市体感偏凉。若要去那里，给自己多留一分暖意。',
    },
}


def _weather_kind(weather):
    """Only fresh real observations may add a weather-specific sentence."""
    if weather is None:
        return None
    field = weather.get if isinstance(weather, dict) else lambda key, default=None: getattr(weather, key, default)
    if not field('available') or not field('current'):
        return None
    category = field('category')
    if category in ('rain', 'drizzle', 'freezing_rain', 'thunderstorm'):
        return 'rain'
    if category == 'snow':
        return 'snow'
    if field('hot'):
        return 'hot'
    if field('cold'):
        return 'cold'
    return None


class Companion:
    """An active-time clock for authored, local companion messages.

    ``tick`` receives seconds since the last controller tick; its ``eligible``
    gate must include visibility, quiet/focus/sleep state and user settings.
    Call ``reset`` after user chat to give the conversation room to breathe.
    Changing the selected character does not restart the clock.
    """

    def __init__(self, frequency='moderate', rng=None):
        self.rng = rng if rng is not None else random.Random()
        self.frequency = frequency if frequency in INTERVALS else 'moderate'
        self.last_by_role = {}
        self.remaining = 0.
        self.reset()

    def configure(self, frequency):
        frequency = frequency if frequency in INTERVALS else 'moderate'
        if frequency != self.frequency:
            self.frequency = frequency
            self.reset()

    def reset(self):
        """Defer the next message by a complete interval."""
        self.remaining = self.rng.uniform(*INTERVALS[self.frequency])

    def tick(self, dt, *, eligible, character, period='day', weather=None):
        if not eligible:
            return None
        if not isinstance(dt, (int, float)) or not math.isfinite(dt) or dt <= 0:
            return None
        self.remaining -= dt
        if self.remaining > 0:
            return None
        self.reset()
        role = character if character in LINES else 'penguin'
        candidates = list(LINES[role])
        if period in PERIOD_LINES:
            candidates.append(PERIOD_LINES[period][role])
        if weather_kind := _weather_kind(weather):
            candidates.append(WEATHER_LINES[weather_kind][role])
        previous = self.last_by_role.get(role)
        candidates = [line for line in candidates if line != previous]
        text = self.rng.choice(candidates)
        self.last_by_role[role] = text
        return text
