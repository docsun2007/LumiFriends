"""Provider measurement contracts and stale-model boundaries, not live weather."""
import copy
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from lumi_friends.data import Store, config
from lumi_friends.weather import Environment, Weather, classify, normalize_snapshot, provider_day


def response():
    stamp = int(time.time())
    return {'current': {'time': stamp, 'temperature_2m': 86, 'apparent_temperature': 86,
                        'wind_speed_10m': 36, 'precipitation': 1, 'snowfall': 10,
                        'weather_code': 61, 'is_day': 1},
            'current_units': {'time':'unixtime','temperature_2m':'°F','apparent_temperature':'°F',
                              'wind_speed_10m':'km/h','precipitation':'inch','snowfall':'mm'},
            'hourly': {'time':[stamp+3600], 'temperature_2m':[68], 'precipitation':[.1],
                       'precipitation_probability':[65], 'weather_code':[61]},
            'hourly_units': {'time':'unixtime','temperature_2m':'°F','precipitation':'inch',
                             'precipitation_probability':'%'},
            'daily': {'time':[stamp], 'temperature_2m_max':[104], 'temperature_2m_min':[32],
                      'precipitation_sum':[1], 'sunrise':[None], 'sunset':[None]},
            'daily_units': {'time':'unixtime','temperature_2m_max':'°F','temperature_2m_min':'°F',
                            'precipitation_sum':'inch','sunrise':'unixtime','sunset':'unixtime'}}


class WeatherUnits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_all_display_and_behavior_consumers_receive_canonical_units(self):
        source = response()
        normalized = normalize_snapshot(source)
        self.assertEqual(source['current']['temperature_2m'], 86)
        self.assertAlmostEqual(normalized['current']['temperature_2m'], 30)
        self.assertAlmostEqual(normalized['current']['wind_speed_10m'], 10)
        self.assertAlmostEqual(normalized['current']['precipitation'], 25.4)
        self.assertAlmostEqual(normalized['current']['snowfall'], 1)
        self.assertEqual(normalized['hourly']['temperature_2m'], [20])
        self.assertAlmostEqual(normalized['hourly']['precipitation'][0], 2.54)
        self.assertEqual(normalized['daily']['temperature_2m_min'], [0])
        self.assertEqual(normalized['daily']['temperature_2m_max'], [40])
        self.assertEqual(normalized['source_units']['current']['temperature_2m'], '°F')
        self.assertEqual(normalize_snapshot(normalized), normalized)
        environment = classify(normalized, 0)
        self.assertTrue(environment.hot and environment.windy)
        self.assertEqual(environment.category, 'rain')

    def test_missing_units_bad_values_and_unknown_codes_remain_unknown(self):
        source = response()
        source['current_units']['temperature_2m'] = 'Kelvin-unrecognized'
        del source['current_units']['apparent_temperature']
        source['current'].update(weather_code=[], is_day=True, precipitation=float('nan'))
        source['daily']['sunrise'] = [1e200]
        normalized = normalize_snapshot(source)
        self.assertIsNone(normalized['current']['temperature_2m'])
        self.assertIsNone(normalized['current']['apparent_temperature'])
        self.assertIsNone(normalized['current']['precipitation'])
        self.assertIsNone(normalized['current']['weather_code'])
        self.assertIsNone(normalized['current']['is_day'])
        self.assertEqual(normalized['daily']['sunrise'], [None])
        environment = classify(normalized, 0)
        self.assertEqual(environment.category, 'unknown')
        self.assertFalse(environment.hot or environment.cold)
        self.assertIsNone(environment.night)

    def test_recent_fetch_of_old_model_data_is_stale_and_cannot_drive_actions(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root))
            city = dict(config('app_defaults')['weather']['suggested_cities'][0])
            store.settings.update(cities=[city], active_city=city['id'])
            weather = Weather(type('Http', (), {'active':{}, 'cancel':lambda *_:None})(), store)
            weather.poll.stop()
            try:
                source = normalize_snapshot(response())
                fetched = time.time()
                source['current']['time'] = fetched-3700
                weather.cache[city['id']] = {'data':source, 'fetched':fetched}
                data, age, state = weather.record()
                self.assertEqual(state, 'stale')
                self.assertGreaterEqual(age, 3700)
                weather.update_environment()
                self.assertEqual(weather.environment, Environment())
                source['current']['time'] = fetched-86500
                self.assertEqual(weather.record()[2], 'unavailable')
            finally:
                weather.active_retry.stop()
                store.close()

    def test_sunrise_fallback_uses_current_provider_day_and_unknown_stays_unknown(self):
        day = 1764547200
        source = {'current':{'time':day+86400+12*3600,'is_day':None,'weather_code':0},
                  'current_units':{}, 'utc_offset_seconds':0,
                  'daily':{'time':[day,day+86400],
                           'sunrise':[day+6*3600,day+86400+6*3600],
                           'sunset':[day+18*3600,day+86400+18*3600]}}
        self.assertFalse(classify(source,0).night)
        source['current']['time'] += 86400
        self.assertIsNone(classify(source,0).night)
        self.assertEqual(provider_day(1767196800, {'utc_offset_seconds':28800}, '%Y-%m-%d'), '2026-01-01')


if __name__ == '__main__':
    unittest.main()
