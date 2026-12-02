"""Regression cases discovered during the 105-feature acceptance audit."""
from datetime import datetime, timezone
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
from check_companion_flow import controller
from lumi_friends.weather import Environment


class AcceptanceControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='Lumi-audit-')
        self.c=controller(self.app,Path(self.temp.name))

    def tearDown(self):
        self.c.shutdown()
        self.app.processEvents()
        self.temp.cleanup()

    def test_independent_resource_failures_and_quiet_cancel(self):
        c=self.c
        c.s['monitoring']['battery_alert_enabled']=True
        battery=SimpleNamespace(percent=10,power_plugged=False)
        with patch('lumi_friends.app.psutil.cpu_percent',side_effect=OSError), \
             patch('lumi_friends.app.psutil.virtual_memory',side_effect=OSError), \
             patch('lumi_friends.app.psutil.sensors_battery',return_value=battery):
            c.system_sample(1000)
        self.assertTrue(c.battery_low)
        self.assertIn('电池供电',c.system_text)
        self.assertIn('暂不可用',c.system_text)
        with patch('lumi_friends.app.psutil.sensors_battery',side_effect=OSError):
            c.system_sample(1031)
        self.assertFalse(c.battery_low)
        c.voice._phase='recording'
        c.s['quiet']=True
        with patch.object(c.voice,'cancel') as cancel:
            c.tick()
            cancel.assert_called()
        c.voice._phase='idle'

    def test_literary_calendar_change_button_keeps_stable_daily_choice(self):
        c=self.c
        c.store.put('quote',{'title':'自己的摘录一','body':'第一段文字','author':'作者甲'})
        c.store.put('quote',{'title':'自己的摘录二','body':'第二段文字','author':'作者乙'})
        c.center.update_quote(force=True)
        initial=c.center.quote.text()
        button=next(b for b in c.center.pages['notebook'].findChildren(QPushButton) if b.text()=='换一句')
        button.click()
        changed=c.center.quote.text()
        self.assertNotEqual(initial,changed)
        c.center.update_quote()
        self.assertEqual(changed,c.center.quote.text())

    def test_old_forecast_rows_filtered_and_cached_capsule_explained(self):
        c=self.c
        now=int(datetime.now(timezone.utc).timestamp())
        city={'id':'audit','name':'验收城市','timezone':'UTC','lat':1,'lon':2}
        c.s['cities']=[city]
        c.s['active_city']='audit'
        c.center.watch='audit'
        daily={'time':[now-86400,now,now+86400], 'weather_code':[1,1,1],
               'sunrise':[now-86400,now,now+86400],'sunset':[now-72000,now+20000,now+100000]}
        data={'current':{'time':now-7200,'weather_code':61,'temperature_2m':10},
              'current_units':{},'daily':daily,'hourly':{'time':[now-3600,now+3600],
              'weather_code':[61,61]},'utc_offset_seconds':0}
        c.weather.environment=Environment()
        with patch.object(c.weather,'record',return_value=(data,7200,'stale')):
            c.center.render_weather()
            c.sync_weather()
        self.assertEqual(c.center.hour_table.rowCount(),1)
        self.assertEqual(c.center.day_table.rowCount(),2)
        self.assertIn('未来 2 天、1 个小时',c.center.weather_card.text())
        self.assertIn('雨',c.pet.weather_text)
        self.assertIn('缓存',c.pet.weather_text)
        self.assertFalse(c.weather.environment.available)

    def test_event_themes_differ_and_disabled_stays_clear(self):
        c=self.c
        now=datetime.now(timezone.utc)
        entry={'title':'出发旅行','day':now.date().isoformat(),'hour':'','zone':'UTC',
               'dress':True,'symbol':'travel','notify':False}
        c.store.put('event',entry)
        self.assertEqual(c.events(now),'travel')
        c.store.put('event',dict(entry,title='生日',symbol='birthday'))
        self.assertEqual(c.events(now),'party')
        c.s['celebrations']=False
        self.assertEqual(c.events(now),'')

    def test_clear_content_erases_deferred_private_reminders_across_restart(self):
        c=self.c
        c.s['notification_mode']='defer'
        c.policy.user=True
        c.notify('私人的已删除日程','不应在重启后出现','private-event',True)
        self.assertEqual(len(c.deferred),1)
        with patch('lumi_friends.control.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes):
            c.center.clear_content()
        self.assertEqual(c.deferred,{})
        self.assertEqual(c.s['deferred_notifications'],{})
        self.assertEqual(c.reminder_text,'')
        c.shutdown()
        self.c=controller(self.app,Path(self.temp.name))
        self.assertEqual(self.c.deferred,{})
        with patch.object(self.c,'notify') as notify:
            self.c.reminders(1,datetime.now(timezone.utc),0)
            notify.assert_not_called()


if __name__=='__main__':
    unittest.main()
