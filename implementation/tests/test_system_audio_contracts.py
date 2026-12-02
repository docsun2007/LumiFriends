"""System sampling, policy and privacy contracts without Windows device access."""
from datetime import datetime
import json
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

from lumi_friends.app import Controller, VisibilityPolicy
from lumi_friends.data import Store, default_settings, quiet_hours


class SystemAudioContractsTests(unittest.TestCase):
    def controller(self,shown=True,sensitive=True):
        page=object()
        center=SimpleNamespace(isVisible=lambda:shown,stack=SimpleNamespace(currentWidget=lambda:page),pages={'media':page})
        return SimpleNamespace(center=center,s=default_settings(),last_system=0,system_text='',battery_low=False,notify=Mock())

    def test_system_panel_first_sample_timestamp_and_low_frequency(self):
        c=self.controller()
        memory=SimpleNamespace(percent=37,used=4*1024**3,total=16*1024**3)
        with patch('lumi_friends.app.psutil.cpu_percent',return_value=18) as cpu,patch('lumi_friends.app.psutil.virtual_memory',return_value=memory),patch('lumi_friends.app.psutil.sensors_battery',return_value=None):
            Controller.system_sample(c,100)
            self.assertIn('采样中',c.system_text)
            self.assertIn('37%',c.system_text)
            self.assertIn('4.0 / 16.0 GiB',c.system_text)
            self.assertIn('未检测到电池',c.system_text)
            self.assertIn('更新于',c.system_text)
            Controller.system_sample(c,101)
            self.assertEqual(cpu.call_count,1)
            Controller.system_sample(c,103)
            self.assertIn('18%',c.system_text)
            self.assertEqual(cpu.call_count,2)
            self.assertEqual(cpu.call_args.kwargs,{'interval':None})

    def test_hidden_panel_sampling_and_no_battery_alert(self):
        c=self.controller(shown=False)
        c.s['monitoring']['battery_alert_enabled']=False
        with patch('lumi_friends.app.psutil.cpu_percent') as cpu:
            Controller.system_sample(c,100)
            cpu.assert_not_called()
        c.s['monitoring']['battery_alert_enabled']=True
        memory=SimpleNamespace(percent=10,used=1,total=10)
        with patch('lumi_friends.app.psutil.cpu_percent',return_value=2) as cpu,patch('lumi_friends.app.psutil.virtual_memory',return_value=memory),patch('lumi_friends.app.psutil.sensors_battery',return_value=None):
            Controller.system_sample(c,100)
            Controller.system_sample(c,105)
            self.assertEqual(cpu.call_count,1)
            Controller.system_sample(c,130)
            self.assertEqual(cpu.call_count,2)
            c.notify.assert_not_called()

    def test_battery_low_charging_missing_and_single_notification(self):
        c=self.controller()
        c.s['monitoring']['battery_alert_enabled']=True
        memory=SimpleNamespace(percent=20,used=1,total=10)
        with patch('lumi_friends.app.psutil.cpu_percent',return_value=5),patch('lumi_friends.app.psutil.virtual_memory',return_value=memory),patch('lumi_friends.app.psutil.sensors_battery') as battery:
            battery.return_value=SimpleNamespace(percent=12,power_plugged=False)
            Controller.system_sample(c,100)
            Controller.system_sample(c,103)
            self.assertTrue(c.battery_low)
            self.assertEqual(c.notify.call_count,1)
            self.assertIn('12%',c.system_text)
            self.assertIn('电池供电',c.system_text)
            battery.return_value=SimpleNamespace(percent=12,power_plugged=True)
            Controller.system_sample(c,106)
            self.assertFalse(c.battery_low)
            self.assertIn('接通电源',c.system_text)
            battery.return_value=None
            Controller.system_sample(c,109)
            self.assertFalse(c.battery_low)
            self.assertIn('未检测到电池',c.system_text)

    def test_media_policy_disabled_hidden_quiet_paused_is_off(self):
        c=SimpleNamespace(s=default_settings(),policy=VisibilityPolicy(),behavior=SimpleNamespace(quiet=False),media=SimpleNamespace(configure=Mock()))
        Controller.configure_media(c)
        c.media.configure.assert_called_with('off')
        c.s['music']['enabled']=True
        c.s['music']['mode']='loopback_energy_rhythm'
        Controller.configure_media(c)
        c.media.configure.assert_called_with('loopback_energy_rhythm')
        for field in ('user','fullscreen','away','locked','suspended','exiting'):
            c.policy=VisibilityPolicy(**{field:True})
            Controller.configure_media(c)
            c.media.configure.assert_called_with('off')
        c.policy=VisibilityPolicy()
        c.behavior.quiet=True
        Controller.configure_media(c)
        c.media.configure.assert_called_with('off')
        c.behavior.quiet=False
        c.s['paused']=True
        Controller.configure_media(c)
        c.media.configure.assert_called_with('off')

    def test_cross_midnight_quiet_boundaries_and_defaults(self):
        for hour,minute,expected in ((21,59,False),(22,0,True),(0,0,True),(7,59,True),(8,0,False)):
            self.assertEqual(quiet_hours(datetime(2026,12,2,hour,minute),'22:00','08:00'),expected)
        defaults=default_settings()
        self.assertFalse(defaults['music']['enabled'])
        self.assertFalse(defaults['behavior']['sound_enabled'])
        self.assertFalse(defaults['voice']['enabled'])
        self.assertFalse(defaults['voice']['auto_read'])

    def test_voice_secrets_audio_and_origin_files_never_enter_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp)
            store=Store(directory/'user')
            try:
                voice=store.directory/'voice'
                voice.mkdir()
                (voice/'ai.dpapi').write_bytes(b'TEST-ONLY-SECRET-BYTES')
                (voice/'key-origin.json').write_text('"https://private.example:443"')
                (voice/'recording.wav').write_bytes(b'TEST-ONLY-RECORDING-NOT-A-REAL-FILE')
                store.settings['voice']['api_key']='TEST-ONLY-INJECTED-SECRET'
                target=directory/'backup.json'
                store.export(target)
                text=target.read_text(encoding='utf-8')
                self.assertNotIn('TEST-ONLY',text)
                self.assertNotIn('key-origin',text)
                self.assertNotIn('private.example',text)
                values=json.loads(text)
                self.assertIn('voices',values['settings']['voice'])
                self.assertNotIn('api_key',values['settings']['voice'])
            finally:store.close()


if __name__=='__main__':unittest.main()
