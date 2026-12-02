"""Weather lifecycle regressions using deterministic, explicitly simulated HTTP.

The tests exercise real Weather/Store state transitions. They do not contact a
weather provider or claim a simulated code is today's actual weather.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

from lumi_friends.data import Store, config
from lumi_friends.weather import Environment, Weather, classify


NOW = datetime(2026, 12, 2, 12, tzinfo=timezone.utc).timestamp()


def snapshot(city, code=61, stamp=NOW):
    return dict(latitude=city['lat'], longitude=city['lon'], timezone=city['timezone'],
                utc_offset_seconds=28800,
                current=dict(time=stamp, weather_code=code, is_day=1,
                             temperature_2m=12.0, apparent_temperature=11.0,
                             wind_speed_10m=2.0, wind_gusts_10m=3.0, precipitation=.2),
                current_units=dict(time='unixtime', weather_code='wmo code', is_day='',
                                   temperature_2m='°C', apparent_temperature='°C',
                                   wind_speed_10m='m/s', wind_gusts_10m='m/s', precipitation='mm'),
                hourly=dict(time=[NOW+3600], temperature_2m=[13.0], weather_code=[61],
                            precipitation_probability=[75], precipitation=[.2]),
                hourly_units=dict(time='unixtime', temperature_2m='°C', weather_code='wmo code',
                                  precipitation_probability='%', precipitation='mm'),
                daily=dict(time=[NOW-20*3600], temperature_2m_min=[8.0], temperature_2m_max=[15.0],
                           weather_code=[61], sunrise=[NOW-6*3600], sunset=[NOW+6*3600]),
                daily_units=dict(time='unixtime', temperature_2m_min='°C', temperature_2m_max='°C',
                                 weather_code='wmo code', sunrise='unixtime', sunset='unixtime'))


class FixtureHttp:
    def __init__(self):
        self.active = {}
        self.calls = []

    def cancel(self, key):
        self.active.pop(key, None)

    def request(self, key, url, complete, **kwargs):
        self.calls.append(dict(key=key, url=url, complete=complete, **kwargs))
        self.active[key] = len(self.calls)-1

    def finish(self, index=-1, *, data=None, raw=None, code=200, error='', retry=''):
        index = index if index >= 0 else len(self.calls)+index
        call = self.calls[index]
        if self.active.get(call['key']) == index:
            self.active.pop(call['key'])
        # Calling a canceled callback deliberately tests Weather's own generation
        # guard in addition to the production Http active-reply guard.
        payload = raw if raw is not None else json.dumps(data).encode()
        call['complete'](payload, code, error, retry)


class WeatherLifecycleAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name))
        self.http = FixtureHttp()
        self.weather = Weather(self.http, self.store)
        self.weather.poll.stop()
        self.clock = patch('lumi_friends.weather.time.monotonic', return_value=1000.0)
        self.wall = patch('lumi_friends.weather.time.time', return_value=NOW)
        self.mono = self.clock.start()
        self.wall.start()
        self.first, self.second = (dict(city) for city in config('app_defaults')['weather']['suggested_cities'])

    def tearDown(self):
        self.weather.poll.stop()
        self.weather.active_retry.stop()
        self.http.active.clear()
        self.weather.deleteLater()
        self.store.close()
        self.wall.stop()
        self.clock.stop()
        self.temp.cleanup()

    def initial_success(self):
        self.weather.add(self.first)
        self.http.finish(data=snapshot(self.first))
        self.assertEqual(self.weather.record()[2], 'fresh')
        return self.weather.cache[self.first['id']]['fetched']

    def test_return_to_canceled_uncached_city_restarts_fetch_without_fifteen_minute_gap(self):
        self.weather.add(self.first)
        self.weather.add(self.second)
        self.weather.set_active(self.second['id'])
        self.weather.set_active(self.first['id'])
        self.weather.tick()
        self.assertEqual(self.weather.city()['id'], self.first['id'])
        self.assertTrue('weather-active' in self.http.active or self.weather.active_retry.isActive(),
                        'Canceled active-city request must be restarted or scheduled promptly')

    def test_late_canceled_city_response_cannot_replace_selected_city(self):
        self.weather.add(self.first)
        self.weather.add(self.second)
        self.weather.set_active(self.second['id'])
        self.http.finish(0, data=snapshot(self.first, 61))
        self.assertEqual(self.weather.city()['id'], self.second['id'])
        self.assertEqual(self.weather.environment, Environment())
        self.http.finish(1, data=snapshot(self.second, 71))
        self.assertEqual(self.weather.environment.category, 'snow')
        self.assertEqual(self.weather.record()[0]['latitude'], self.second['lat'])

    def test_repeated_refresh_is_coalesced_while_pending_and_for_thirty_seconds(self):
        self.weather.add(self.first)
        for _ in range(15):
            self.assertFalse(self.weather.refresh(manual=True))
        self.assertEqual(len(self.http.calls), 1)
        self.mono.return_value = 1100.0
        self.assertFalse(self.weather.refresh(manual=True), 'An in-flight request must remain coalesced')
        self.http.finish(data=snapshot(self.first))
        self.mono.return_value = 1029.0
        self.assertFalse(self.weather.refresh(manual=True))
        self.mono.return_value = 1031.0
        self.assertTrue(self.weather.refresh(manual=True))
        self.assertEqual(len(self.http.calls), 2)

    def test_failure_modes_preserve_success_timestamp_and_mark_cache_stale(self):
        fetched = self.initial_success()
        cases = ((0, '请求超时', b'', ''), (503, '服务返回 HTTP 503', b'', ''),
                 (429, '服务返回 HTTP 429', b'', '120'), (200, '', b'{malformed', ''))
        for index, (code, error, raw, retry) in enumerate(cases):
            with self.subTest(code=code):
                self.weather.active_retry.stop()
                self.mono.return_value = 2000.0+index*1000
                self.assertTrue(self.weather.refresh(manual=True))
                self.http.finish(code=code, error=error, raw=raw, retry=retry)
                self.assertEqual(self.weather.cache[self.first['id']]['fetched'], fetched)
                data, _, state = self.weather.record()
                self.assertEqual(state, 'stale')
                self.assertEqual(data['current']['temperature_2m'], 12.0)
                self.assertFalse(self.weather.environment.current)
                self.assertTrue(self.weather.error[self.first['id']])

    def test_rate_limit_honors_retry_after_and_stops_automatic_retry_after_two_attempts(self):
        self.weather.add(self.first)
        self.http.finish(raw=b'', code=429, error='服务返回 HTTP 429', retry='120')
        self.assertGreaterEqual(self.weather.retry_until[self.first['id']], 1120.0)
        self.assertTrue(self.weather.active_retry.isActive())
        self.mono.return_value = 1119.0
        self.assertFalse(self.weather.refresh(manual=True))
        for attempt in (2, 3):
            self.weather.active_retry.stop()  # Simulate single-shot timeout having fired.
            self.mono.return_value = 2000.0+attempt*1000
            self.assertTrue(self.weather.refresh())
            self.http.finish(raw=b'', code=503, error='服务返回 HTTP 503')
            self.assertEqual(self.weather.active_retry.isActive(), attempt <= 2)
        self.assertEqual(self.weather.record()[2], 'unavailable')

    def test_parameter_error_does_not_schedule_an_automatic_retry(self):
        self.weather.add(self.first)
        self.http.finish(raw=b'', code=400, error='服务返回 HTTP 400')
        self.assertFalse(self.weather.active_retry.isActive())
        self.assertEqual(self.weather.record()[2], 'unavailable')
        self.assertEqual(self.weather.environment, Environment())

    def test_malformed_weather_code_is_unknown_without_crashing_success_callback(self):
        self.weather.add(self.first)
        self.http.finish(data=snapshot(self.first, []))
        self.assertEqual(self.weather.environment.category, 'unknown')
        self.assertIsNone(self.weather.record()[0]['current']['weather_code'])

    def test_out_of_range_model_timestamp_cannot_replace_valid_cache(self):
        fetched = self.initial_success()
        self.mono.return_value = 1100.0
        self.assertTrue(self.weather.refresh(manual=True))
        self.http.finish(data=snapshot(self.first, stamp=1e200))
        self.assertEqual(self.weather.record()[2], 'stale')
        self.assertEqual(self.weather.record()[0]['current']['time'], NOW)
        self.assertEqual(self.weather.cache[self.first['id']]['fetched'], fetched)

    def test_untrusted_threshold_types_fall_back_to_safe_defaults(self):
        source = snapshot(self.first)
        source['current']['apparent_temperature'] = 4.0
        environment = classify(source, 0, custom=dict(cold='not-a-number', hot=[], wind=None, gust={}))
        self.assertTrue(environment.cold)
        self.assertFalse(environment.hot or environment.windy)


if __name__ == '__main__':
    unittest.main()
