"""Controller weather reminder/capsule behavior with clearly injected forecasts."""
from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from check_companion_flow import controller
from lumi_friends.weather import normalize_snapshot
from lumi_friends.windows import Foreground


class WeatherControllerAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_future_rain_deduplicates_and_stale_disabled_quiet_data_never_notifies(self):
        with tempfile.TemporaryDirectory(prefix='Lumi-weather-reminder-') as root:
            c = controller(self.app, Path(root))
            try:
                now = time.time()
                city = dict(id='weather-audit-fixture', name='测试夹具城市', timezone='UTC', lat=0, lon=0)
                c.s.update(cities=[city], active_city=city['id'], quiet=False, paused=False)
                c.s['reminders']['dnd_enabled'] = False
                c.s['weather']['rain_reminder_enabled'] = True
                source = normalize_snapshot({'current':{'time':now,'weather_code':3,'is_day':1},
                          'current_units':{'time':'unixtime'},
                          'hourly':{'time':[now-300, now+3600], 'weather_code':[61,61],
                                    'precipitation_probability':[100,80], 'precipitation':[1,.4]},
                          'hourly_units':{'time':'unixtime','precipitation_probability':'%','precipitation':'mm'}})
                c.weather.cache[city['id']] = {'data':source, 'fetched':now}
                c.weather.update_environment()
                c.notify = Mock()
                def tick():
                    c.next_weather_ui = 0
                    c.tick()
                def rain_calls():
                    return [call for call in c.notify.call_args_list if call.args[0] == '可能降雨']
                with patch('lumi_friends.app.local_time', return_value=datetime.fromtimestamp(now, timezone.utc)), \
                     patch('lumi_friends.app.foreground', return_value=Foreground(desktop=True)), \
                     patch('lumi_friends.app.idle_seconds', return_value=0):
                    tick()
                    self.assertEqual(len(rain_calls()), 1)
                    self.assertIn('左右可能降雨', rain_calls()[0].args[1])
                    tick()
                    self.assertEqual(len(rain_calls()), 1)
                    for gate in ('disabled','quiet','stale','missing-probability'):
                        with self.subTest(gate=gate):
                            c.s['rain_notice'].clear()
                            c.s['weather']['rain_reminder_enabled'] = gate != 'disabled'
                            c.s['quiet'] = gate == 'quiet'
                            source['current']['time'] = now-1900 if gate == 'stale' else now
                            source['hourly']['precipitation_probability'][1] = None if gate == 'missing-probability' else 80
                            c.weather.update_environment()
                            tick()
                            self.assertEqual(len(rain_calls()), 1)
            finally:
                c.shutdown()


if __name__ == '__main__':
    unittest.main()
