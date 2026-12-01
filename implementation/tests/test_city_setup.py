"""City consent, persistence and migration of earlier automatic presets."""
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PySide6.QtCore import QCoreApplication

from lumi_friends.data import Store, config
from lumi_friends.weather import Weather


class RecordingHttp:
    def __init__(self):
        self.active = {}
        self.requests = []

    def cancel(self, key):
        self.active.pop(key, None)

    def request(self, key, url, complete, **kwargs):
        self.active[key] = url
        self.requests.append((key, url))


class CitySetup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root)
        self.http = RecordingHttp()
        self.weather = Weather(self.http, self.store)
        self.weather.poll.stop()

    def tearDown(self):
        self.weather.active_retry.stop()
        self.weather.deleteLater()
        self.app.processEvents()
        self.store.db.close()
        self.temp.cleanup()

    def test_no_forecast_until_explicit_choice_and_choice_survives_restart(self):
        self.weather.bootstrap()
        self.weather.tick()
        self.assertEqual(self.http.requests, [])
        self.assertIsNone(self.weather.city())
        city = dict(config('app_defaults')['weather']['suggested_cities'][0])
        self.weather.add(city)
        self.assertEqual(len(self.http.requests), 1)
        params = parse_qs(urlsplit(self.http.requests[0][1]).query)
        self.assertEqual(float(params['latitude'][0]), city['lat'])
        self.assertEqual(float(params['longitude'][0]), city['lon'])
        reopened = Store(self.root)
        try:
            self.assertEqual(reopened.settings['active_city'], city['id'])
            self.assertEqual(reopened.settings['cities'], [city])
        finally:
            reopened.db.close()

    def test_removing_active_city_waits_for_a_new_choice(self):
        first, second = config('app_defaults')['weather']['suggested_cities']
        self.weather.add(dict(first))
        self.weather.add(dict(second))
        self.http.requests.clear()
        self.weather.remove(first['id'])
        self.weather.tick()
        self.assertIsNone(self.weather.city())
        self.assertEqual(self.http.requests, [])
        self.assertEqual(self.weather.cities(), [second])
        self.weather.set_active(second['id'])
        self.assertEqual(self.weather.city(), second)
        self.assertEqual(len(self.http.requests), 1)

    def test_upgrade_and_backup_retire_only_automatic_presets(self):
        old = dict(id='1810458', name='高密', lat=36.38333, lon=119.75278,
                   timezone='Asia/Shanghai', preset=True)
        manual = dict(id='manual-kept', name='临沂', lat=35.05, lon=118.35,
                      timezone='Asia/Shanghai')
        self.store.settings.update(cities=[old, manual], active_city=old['id'],
                                   clocks=[dict(manual)])
        note = self.store.put('note', dict(title='保留我的便签', body='升级前内容'))
        self.store.save()
        backup = self.root/'backup.json'
        self.store.export(backup)
        reopened = Store(self.root)
        try:
            self.assertEqual(reopened.settings['cities'], [manual])
            self.assertIsNone(reopened.settings['active_city'])
            self.assertEqual(reopened.settings['clocks'], [manual])
            self.assertEqual(reopened.rows('note')[0]['id'], note)
        finally:
            reopened.db.close()
        settings, entries = Store.read_backup(backup)
        self.assertEqual(settings['cities'], [manual])
        self.assertIsNone(settings['active_city'])
        self.assertEqual(entries[0]['id'], note)

    def test_manually_saved_city_is_not_mistaken_for_old_default(self):
        city = dict(id='1810458', name='高密', lat=36.38333, lon=119.75278,
                    timezone='Asia/Shanghai')
        self.store.settings.update(cities=[city], active_city=city['id'])
        self.store.save()
        reopened = Store(self.root)
        try:
            self.assertEqual(reopened.settings['cities'], [city])
            self.assertEqual(reopened.settings['active_city'], city['id'])
        finally:
            reopened.db.close()
