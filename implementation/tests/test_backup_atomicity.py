"""Disk-error and invalid-number boundaries for restoring user content."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lumi_friends.data import Store


class BackupAtomicityTests(unittest.TestCase):
    def test_legacy_string_coordinates_normalize_and_weather_city_requires_location(self):
        raw={'version':1,'cities':[{'id':'sydney','name':'悉尼','timezone':'Australia/Sydney',
                                   'lat':'-33.8','lon':'151.2'}],'active_city':'sydney'}
        normalized=Store._settings(raw)
        self.assertEqual(normalized['cities'][0]['lat'],-33.8)
        self.assertEqual(normalized['cities'][0]['lon'],151.2)
        del raw['cities'][0]['lat']
        with self.assertRaises(ValueError):
            Store._settings(raw)

    def test_settings_write_failure_rolls_back_new_entries(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            source,target=Store(root/'source'),Store(root/'target')
            try:
                source.put('note',{'title':'待导入','body':'不会部分写入'})
                source.settings['character']['active_id']='lumi'
                backup=root/'backup.json'
                source.export(backup)
                settings,entries=Store.read_backup(backup)
                original=copy.deepcopy(target.settings)
                with patch('lumi_friends.data.atomic_json',side_effect=OSError('disk full')):
                    with self.assertRaises(OSError):
                        target.import_backup(settings,entries,True)
                self.assertEqual(target.rows(),[])
                self.assertEqual(target.settings,original)
            finally:
                source.close()
                target.close()

    def test_nonfinite_backup_rejected_before_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            store=Store(root/'data')
            try:
                path=root/'backup.json'
                store.put('note',{'title':'保留','body':'内容'})
                store.export(path)
                raw=json.loads(path.read_text(encoding='utf-8'))
                raw['entries'][0]['updated']=float('nan')
                path.write_text(json.dumps(raw),encoding='utf-8')
                with self.assertRaises(ValueError):
                    Store.read_backup(path)
                self.assertEqual(store.rows('note')[0]['title'],'保留')
            finally:
                store.close()


if __name__=='__main__':
    unittest.main()
