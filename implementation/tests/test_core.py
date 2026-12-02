from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import struct
import tempfile
import unittest
from zoneinfo import ZoneInfo

from lumi_friends.app import VisibilityPolicy
from lumi_friends.behavior import Behavior, EGGS, matches
from lumi_friends.chat import Sse, endpoint
from lumi_friends.data import FocusTimer, Store, annual_date, default_settings, event_occurrence, quiet_hours
from lumi_friends.media import Energy
from lumi_friends.weather import CODE_CATEGORY, Environment, RULES, classify, provider_day, rain_hours, rows_by_time
from lumi_friends.data import config


def snapshot(fixture):
    return {'current': {
        'time': int(datetime(2026,12,1,tzinfo=timezone.utc).timestamp()),
        'weather_code': fixture.get('weather_code'),
        'is_day': fixture.get('is_day'),
        'apparent_temperature': fixture.get('apparent_temperature_c'),
        'temperature_2m': fixture.get('temperature_c'),
        'wind_speed_10m': fixture.get('wind_m_s'),
        'wind_gusts_10m': fixture.get('gust_m_s'),
    }, 'current_units': {'wind_speed_10m':'m/s','wind_gusts_10m':'m/s'}}


class Clock:
    def __init__(self):
        self.wall = 100000.
        self.tick = 1000.
    def advance(self, interval):
        self.wall += interval
        self.tick += interval


class Core(unittest.TestCase):
    def test_weather_fixtures(self):
        for fixture in config('weather_test_fixtures')['cases']:
            with self.subTest(id=fixture['id']):
                src = fixture['snapshot']
                expected = fixture['expected']
                e = classify(snapshot(src),src.get('age_seconds',0))
                if 'category' in expected:
                    self.assertEqual(e.category,expected['category'])
                for field in ('cold','hot','windy','night'):
                    if field in expected:
                        self.assertEqual(getattr(e,field),expected[field])

    def test_all_wmo_codes_and_unknown(self):
        for name,codes in RULES['categories'].items():
            for code in codes:
                self.assertEqual(classify(snapshot({'weather_code':code}),0).category,name)
        self.assertEqual(classify(snapshot({'weather_code':123}),0).category,'unknown')
        self.assertEqual(CODE_CATEGORY[97],'thunderstorm')

    def test_weather_hysteresis_and_staleness(self):
        initial = classify(snapshot({'weather_code':61,'apparent_temperature_c':4,
                                     'wind_m_s':8.5,'gust_m_s':12}),0)
        crossover = classify(snapshot({'weather_code':61,'apparent_temperature_c':6,
                                       'wind_m_s':6.5,'gust_m_s':10.3}),1801,initial)
        self.assertTrue(crossover.cold and crossover.windy and not crossover.current)
        reset = classify(snapshot({'weather_code':61,'apparent_temperature_c':7,
                                   'wind_m_s':5.9,'gust_m_s':9.9}),90,crossover)
        self.assertFalse(reset.cold or reset.windy)
        self.assertEqual(classify(snapshot({'weather_code':61}),3601),Environment())

    def test_rain_probability_amount_and_correction_for_snow(self):
        panel = {'hourly':dict(time=[100,800,900,1000,1001,1002,19000],
                               precipitation_probability=[80,59,60,80,80,100,90],
                               precipitation=[.2,.2,.099,.1,.3,None,.3],
                               weather_code=[61,61,61,61,71,61,61])}
        self.assertEqual([row['time'] for row in rain_hours(panel,101)], [1000])

    def test_timestamp_dst_and_provider_day(self):
        spring = datetime(2026,3,8,9,30,tzinfo=timezone.utc)
        vancouver = ZoneInfo('America/Vancouver')
        self.assertEqual(spring.astimezone(vancouver).strftime('%H:%M'),'01:30')
        self.assertEqual((spring+timedelta(hours=1)).astimezone(vancouver).strftime('%H:%M'),'03:30')
        autumn = datetime(2026,10,25,0,30,tzinfo=timezone.utc)
        london = ZoneInfo('Europe/London')
        self.assertEqual(autumn.astimezone(london).strftime('%H:%M %Z'),'01:30 BST')
        self.assertEqual((autumn+timedelta(hours=1)).astimezone(london).strftime('%H:%M %Z'),'01:30 GMT')
        self.assertEqual(provider_day(1767196800,{'utc_offset_seconds':28800}),'01-01')

    def test_focus_pause_reboot_wall_clock_and_at_most_once(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            store = Store(directory)
            store.settings['focus']['work_minutes'] = 1
            clock = Clock()
            outcomes = []
            focus = FocusTimer(store.settings,store.save,outcomes.append,lambda:clock.wall,lambda:clock.tick)
            focus.start('关联待办')
            clock.advance(19)
            focus.pause()
            self.assertAlmostEqual(focus.remaining(),41)
            store.close()
            store = Store(directory)
            focus = FocusTimer(store.settings,store.save,outcomes.append,lambda:clock.wall,lambda:clock.tick)
            self.assertAlmostEqual(focus.remaining(),41)
            focus.start()
            clock.wall -= 10800
            clock.advance(3)
            focus.tick()
            self.assertAlmostEqual(focus.remaining(),38)
            clock.wall += 60
            focus.resumed()
            focus.tick()
            self.assertEqual([result['task'] for result in outcomes],['关联待办'])
            self.assertEqual(focus.phase,'short')
            store.close()

    def test_backup_and_local_content(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            source = Store(p/'源数据')
            target = Store(p/'目标数据')
            entry = source.put('note',{'title':'你好','body':'原始内容'})
            target.put('note',{'title':'已有','body':'保留'},entry)
            source.put('task',{'title':'待办','day':'2026-12-01'})
            source.settings['ai']['api_key'] = 'a-test-value-not-a-real-secret'
            source.settings['character']['active_id'] = 'lumi'
            backup = p/'资料.json'
            source.export(backup)
            settings,rows = Store.read_backup(backup)
            self.assertNotIn('api_key',settings['ai'])
            invalid = json.loads(backup.read_text(encoding='utf-8'))
            invalid['entries'].append(dict(kind='event',id='invalid',title='Bad date',updated=1,day='Bad'))
            malformed = p/'malformed.json'
            malformed.write_text(json.dumps(invalid),encoding='utf-8')
            with self.assertRaises(ValueError):
                Store.read_backup(malformed)
            self.assertEqual(target.import_backup(settings,rows,True),1)
            self.assertEqual(target.rows('note')[0]['body'],'保留')
            self.assertEqual(target.settings['character']['active_id'],'lumi')
            self.assertEqual(target.import_backup(settings,rows,False),0)
            source.close()
            target.close()

    def test_recurring_dates_and_quiet_hours(self):
        leap = datetime(2024,2,29).date()
        self.assertEqual(str(annual_date(leap,2025)),'2025-02-28')
        date = dict(day='2024-02-29',zone='America/Vancouver',annual=True,hour='')
        self.assertEqual(str(event_occurrence(date,datetime(2025,2,28,12,tzinfo=timezone.utc)).date()),'2025-02-28')
        self.assertTrue(quiet_hours(datetime(2026,12,1,3),'22:00','08:00'))
        self.assertFalse(quiet_hours(datetime(2026,12,1,10),'22:00','08:00'))

    def test_visibility_causes_independent(self):
        p = VisibilityPolicy(user=True,fullscreen=True)
        p.fullscreen = False
        self.assertTrue(p.hidden())
        p.user,p.locked = False,True
        self.assertTrue(p.hidden())
        p.locked = False
        self.assertFalse(p.hidden())

    def test_easter_trigger_preview_and_interrupt(self):
        clock = Clock()
        found = []
        b = Behavior('otter',default_settings(),found.append,random.Random(12),lambda:clock.tick)
        for _ in range(3):
            b.pet('day')
            clock.advance(.25)
        self.assertEqual(b.pending[0]['id'],'otter.precious_pebble')
        clock.advance(3)
        b.tick('day')
        self.assertEqual(found[0]['id'],'otter.precious_pebble')
        b.start_drag()
        self.assertEqual(b.action.name,'drag')
        self.assertFalse(b.preview('otter.floating_break'))
        b.drop()
        clock.advance(.5)
        b.tick('day')
        self.assertTrue(b.preview('otter.floating_break'))
        self.assertEqual(len(EGGS),16)
        self.assertFalse(matches({'var':'weather.wind','op':'gte','value':3},{}))
        b.set_visible(False)
        self.assertIsNone(b.action)

    def test_energy_features_silence_and_real_impulse(self):
        detector = Energy()
        low = struct.pack('<100h', *([0]*100))
        high = struct.pack('<100h', *([15000,-15000]*50))
        for index in range(23):
            self.assertEqual(detector.read(low,index/20),(0.,False))
        level,onset = detector.read(high,2.)
        self.assertGreater(level,.5)
        self.assertTrue(onset)
        self.assertFalse(detector.read(high,2.05)[1])

    def test_utf8_sse_partial_chunks_and_endpoint(self):
        text = 'data: {"choices":[{"delta":{"content":"你"}}]}\r\n\r\ndata: [DONE]\n\n'.encode()
        chunks = []
        sse = Sse(chunks.append)
        for index in range(0,len(text),3):
            sse.feed(text[index:index+3])
        sse.finish()
        self.assertEqual(chunks,['你'])
        self.assertTrue(sse.completed)
        self.assertFalse(sse.protocol_error)
        self.assertEqual(endpoint('http://127.0.0.1:11434/v1/'),'http://127.0.0.1:11434/v1/chat/completions')
        with self.assertRaises(ValueError):
            endpoint('http://example.com/v1')


if __name__ == '__main__':
    unittest.main(verbosity=2)
