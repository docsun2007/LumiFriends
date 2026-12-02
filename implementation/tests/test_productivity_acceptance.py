"""F067–F089 regression evidence using isolated data, injected time and real Qt widgets.

This exercises source Qt, not native Windows hardware or subjective animation
quality. Run with LUMI_PRODUCTIVITY_EVIDENCE to choose screenshot destination.
"""
from contextlib import ExitStack
import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QDate, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox

from check_companion_flow import controller
from lumi_friends.behavior import CHARACTERS, EGGS
from lumi_friends.control import HATS
from lumi_friends.conversation_actions import deliver_due_reminders
from lumi_friends.data import (BUNDLE, FocusTimer, Store, annual_date, default_settings,
                               event_label, event_occurrence)
from lumi_friends.notebook import EntryEditor, EntryList, Note, daily_sentence
from lumi_friends.windows import Foreground


NOW = datetime(2026,12,2,12,tzinfo=ZoneInfo('Asia/Shanghai'))


class ProductivityAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.evidence = Path(os.environ.get('LUMI_PRODUCTIVITY_EVIDENCE','reports/v1.1.1/productivity-qt-linux'))
        cls.evidence.mkdir(parents=True,exist_ok=True)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='Lumi-productivity-')
        self.root = Path(self.temp.name)
        self.stack = ExitStack()
        self.stack.enter_context(patch('lumi_friends.app.local_time',return_value=NOW))
        self.stack.enter_context(patch('lumi_friends.notebook.local_time',return_value=NOW))
        self.stack.enter_context(patch('lumi_friends.conversation_actions.local_time',return_value=NOW))
        self.stack.enter_context(patch('lumi_friends.app.idle_seconds',return_value=0))
        self.stack.enter_context(patch('lumi_friends.app.foreground',return_value=Foreground(desktop=True)))
        self.c = controller(self.app,self.root)
        self.c.s['schedule_zone'] = 'Asia/Shanghai'
        self.c.s['companion']['enabled'] = False
        self.c.pet.timer.stop()
        self.windows = []

    def tearDown(self):
        for widget in self.windows:
            widget.close()
        self.c.shutdown()
        self.stack.close()
        self.app.processEvents()
        self.temp.cleanup()

    def capture(self, widget, name):
        widget.repaint()
        QTest.qWait(180)  # Let the pet's 150 ms role/pose transition settle.
        widget.repaint()
        self.assertTrue(widget.grab().save(str(self.evidence/(name+'.png'))))

    def editor(self, kind, values, old=None):
        widget = EntryEditor(kind,old,self.c.store,self.c.center)
        self.windows.append(widget)
        for field,value in values.items():
            typ,w = widget.widgets[field]
            if typ == 'text':
                w.setPlainText(value)
            elif typ == 'date':
                w.setDate(QDate.fromString(value,Qt.DateFormat.ISODate))
            elif typ == 'check':
                w.setChecked(value)
            elif typ == 'spin':
                w.setValue(value)
            elif typ in ('reading','book','event_type'):
                w.setCurrentIndex(w.findData(value))
            else:
                w.setText(value)
        widget.save()
        self.assertEqual(widget.result(),widget.DialogCode.Accepted)
        return widget

    def test_F067_F068_world_clock_dst_independent_order_and_reopen(self):
        center = self.c.center
        cities = [dict(id='clock-qd',name='青岛',timezone='Asia/Shanghai'),
                  dict(id='clock-vancouver',name='温哥华',timezone='America/Vancouver'),
                  dict(id='clock-london',name='伦敦',timezone='Europe/London')]
        for city in cities:
            center.add_clock_value(city)
        self.assertEqual(self.c.s['cities'],[])
        self.assertIsNone(self.c.s['active_city'])
        center.clocklist.setCurrentRow(2)
        center.move_clock(-1)
        self.assertEqual([c['id'] for c in self.c.s['clocks']],['clock-qd','clock-london','clock-vancouver'])
        instant = datetime(2026,3,8,9,30,tzinfo=timezone.utc)
        class ClockDateTime(datetime):
            current = instant
            @classmethod
            def now(cls,tz=None):
                return cls.current.astimezone(tz)
        with patch('lumi_friends.control.datetime',ClockDateTime):
            center.update_clocks()
            first = [center.clocklist.item(i).text() for i in range(3)]
            self.assertIn('01:30:00 PST',first[2])
            self.assertIn('深夜',first[2])
            ClockDateTime.current += timedelta(hours=1)
            center.update_clocks()
            second = [center.clocklist.item(i).text() for i in range(3)]
            self.assertIn('03:30:00 PDT',second[2])
            self.assertIn('18:30:00',second[0])
            ClockDateTime.current = datetime(2026,10,25,0,30,tzinfo=timezone.utc)
            center.update_clocks()
            self.assertIn('01:30:00 BST',center.clocklist.item(1).text())
            ClockDateTime.current += timedelta(hours=1)
            center.update_clocks()
            self.assertIn('01:30:00 GMT',center.clocklist.item(1).text())
            self.capture(center.clocklist,'F067-world-clocks-dst')
        self.c.store.save()
        restored = Store(self.root)
        try:
            self.assertEqual(restored.settings['clocks'],self.c.s['clocks'])
        finally:
            restored.close()
        center.clocklist.setCurrentRow(1)
        center.remove_clock()
        self.assertEqual(len(self.c.s['clocks']),2)

    def test_F069_F071_F072_F077_focus_full_rounds_suspend_reboot_and_task_history(self):
        store = self.c.store
        wall,mono = [NOW.timestamp()],[10.]
        self.c.s['focus'].update(work_minutes=1,short_break_minutes=1,long_break_minutes=2,
                                 rounds_before_long_break=2,auto_start_next=False)
        self.c.focus = FocusTimer(self.c.s,store.save,self.c.focus_complete,
                                 now=lambda:wall[0],mono=lambda:mono[0])
        task = store.put('task',dict(title='专注验收任务',day=NOW.date().isoformat(),done=False))
        notices = []
        self.c.notify = lambda *args,**kwargs:notices.append((args,kwargs))
        self.c.focus.start(task)
        wall[0] += 10; mono[0] += 10
        self.c.focus.pause()
        self.assertEqual(self.c.focus.remaining(),50)
        frozen = self.c.focus.state['id']
        reopened = Store(self.root)
        try:
            paused = FocusTimer(reopened.settings,reopened.save,lambda _:None,
                                now=lambda:wall[0],mono=lambda:mono[0])
            self.assertFalse(paused.running)
            self.assertEqual(paused.remaining(),50)
        finally:
            reopened.close()
        self.c.focus.start()
        wall[0] += 3600  # real suspend: monotonic did not advance.
        self.c.policy.user = True
        self.c.focus.resumed()
        self.c.focus.tick()
        self.assertEqual(self.c.focus.phase,'short')
        self.assertFalse(self.c.focus.running)
        rows = store.rows('focus')
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['task'],task)
        self.assertEqual(rows[0]['total'],60)
        self.assertFalse(store.rows('task')[0]['done'])
        self.assertEqual(len(notices),1)
        self.c.policy.user = False
        self.c.focus_complete(dict(id=frozen,phase='work',total=60,task=task))
        self.assertEqual(len(store.rows('focus')),1)
        self.assertEqual(len(notices),1)
        self.c.focus.start()
        wall[0] += 60; mono[0] += 60
        self.c.focus.tick()
        self.assertEqual(self.c.focus.phase,'work')
        self.c.focus.start()
        wall[0] += 60; mono[0] += 60
        self.c.focus.tick()
        self.assertEqual(self.c.focus.phase,'long')
        self.assertEqual(self.c.focus.duration(),120)
        self.c.focus.advance(False)
        self.assertEqual(self.c.focus.phase,'work')
        self.c.focus.stop()
        self.assertFalse(self.c.focus.active)
        self.c.s['focus']['auto_start_next'] = True
        self.c.focus.start()
        wall[0] += 61; mono[0] += 61
        self.c.focus.tick()
        self.assertEqual(self.c.focus.phase,'short')
        self.assertTrue(self.c.focus.running)
        store.delete(task)
        self.c.center.task_choices()
        self.assertGreaterEqual(len(store.rows('focus')),3)

        # Running timer crosses midnight while the process is absent, then
        # completes exactly once when reconstructed from the saved deadline.
        reboot_store = Store(self.root/'running-reboot')
        reboot_store.settings['focus']['work_minutes'] = 1
        reboot_wall = [datetime(2026,12,2,23,59,30,tzinfo=NOW.tzinfo).timestamp()]
        complete = []
        active = FocusTimer(reboot_store.settings,reboot_store.save,complete.append,
                            now=lambda:reboot_wall[0],mono=lambda:100.)
        active.start()
        reboot_store.close()
        reboot_wall[0] += 90
        reboot_store = Store(self.root/'running-reboot')
        try:
            restored = FocusTimer(reboot_store.settings,reboot_store.save,complete.append,
                                  now=lambda:reboot_wall[0],mono=lambda:500.)
            restored.tick()
            restored.tick()
            self.assertEqual(len(complete),1)
            self.assertEqual(restored.phase,'short')
            self.assertFalse(restored.running)
        finally:
            reboot_store.close()

    def test_F070_four_role_reading_capsule_and_focus_hidden_continuation(self):
        self.c.focus.start()
        for role in CHARACTERS:
            self.c.switch_role(role)
            self.c.behavior.action = None
            self.c.tick()
            self.c.pet.timer.stop()
            state,frame,*_ = self.c.pet.sprites(time.monotonic())
            self.assertEqual(state,'read')
            self.assertFalse(frame.isNull())
            self.assertIn('专注',self.c.pet.focus_text)
            self.capture(self.c.pet,'F070-reading-'+role)
        self.c.s['focus_capsule'] = False
        before = self.c.focus.remaining()
        self.c.hide_pet()
        QTest.qWait(50)
        self.assertTrue(self.c.focus.running)
        self.assertLess(self.c.focus.remaining(),before)
        self.c.show_pet()
        self.c.focus.pause()
        self.c.behavior.action = None
        self.c.tick()
        self.assertNotEqual(self.c.pet.sprites(time.monotonic())[0],'read')

    def test_F073_F074_F078_date_only_leap_repeat_zones_and_event_editor(self):
        self.editor('event',dict(title='跨日验收',day='2026-12-03',hour='',zone='Asia/Shanghai',
                                 annual=False,notify=True,lead=0,body='纯测试记录'))
        event = self.c.store.rows('event')[0]
        edge = datetime(2026,12,2,16,30,tzinfo=timezone.utc)
        self.assertEqual(event_label(event,edge),'今天')
        self.assertEqual(event_occurrence(event,edge).date().isoformat(),'2026-12-03')
        self.editor('event',dict(hour='09:20',zone='America/Vancouver'),event)
        edited = self.c.store.rows('event')[0]
        self.assertEqual(edited['hour'],'09:20')
        leap = dict(title='闰日生日',day='2000-02-29',hour='',zone='Asia/Shanghai',annual=True)
        self.assertEqual(event_occurrence(leap,datetime(2025,2,28,12,tzinfo=ZoneInfo('Asia/Shanghai'))).date().isoformat(),'2025-02-28')
        self.assertEqual(event_occurrence(leap,datetime(2025,3,1,12,tzinfo=ZoneInfo('Asia/Shanghai'))).date().isoformat(),'2026-02-28')
        self.assertEqual(event_occurrence(leap,datetime(2028,1,1,12,tzinfo=ZoneInfo('Asia/Shanghai'))).date().isoformat(),'2028-02-29')
        year = dict(leap,day='2000-01-01')
        self.assertEqual(event_occurrence(year,datetime(2026,12,31,12,tzinfo=ZoneInfo('Asia/Shanghai'))).date().isoformat(),'2027-01-01')
        self.assertEqual(event_label(dict(leap,annual=False),NOW),'已过 9773 天')
        panel = self.c.center.entries['event']
        panel.reload()
        self.capture(panel,'F073-calendar-event')
        self.c.store.delete(event['id'])
        panel.reload()
        self.assertEqual(panel.list.count(),0)

    def test_F075_F078_event_reminder_once_delete_and_manual_outfit_lock(self):
        event = dict(title='明日旅行验收',day=NOW.date().isoformat(),hour='12:00',zone='Asia/Shanghai',
                     annual=False,notify=True,lead=10,dress=True,symbol='travel')
        item_id = self.c.store.put('event',event)
        notices = []
        self.c.notify = lambda *args,**kwargs:notices.append(args)
        self.assertEqual(self.c.events(NOW-timedelta(minutes=9)),'travel')
        self.c.events(NOW-timedelta(minutes=8))
        self.assertEqual(len(notices),1)
        self.c.store.delete(item_id)
        self.c.events(NOW)
        self.assertEqual(len(notices),1)
        self.c.s['appearance']['penguin'] = dict(hat='autumn_leaf',lock=True)
        self.c.behavior.action = None
        self.c.behavior.environment = None
        self.c.pet.theme = 'party'
        props = []
        image = QImage(320,340,QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        with patch.object(self.c.pet,'prop',side_effect=lambda p,name,*args:props.append(name)):
            self.c.pet.effect(painter,QRectF(20,20,270,270),'idle',0,time.monotonic(),False)
        painter.end()
        self.assertIn('autumn_leaf',props)
        self.assertNotIn('party_hat',props)

    def test_F068_calendar_editor_rejects_dst_gap_overlap_but_accepts_date_only(self):
        for day,hour in (('2026-03-08','02:30'),('2026-11-01','01:30')):
            editor = EntryEditor('event',None,self.c.store,self.c.center)
            self.windows.append(editor)
            editor.widgets['title'][1].setText('夏令时验收')
            editor.widgets['day'][1].setDate(QDate.fromString(day,Qt.DateFormat.ISODate))
            editor.widgets['hour'][1].setText(hour)
            editor.widgets['zone'][1].setText('America/New_York')
            with patch('lumi_friends.notebook.QMessageBox.warning') as warning:
                editor.save()
                warning.assert_called_once()
            self.assertNotEqual(editor.result(),editor.DialogCode.Accepted)
        self.assertEqual(self.c.store.rows('event'),[])
        self.editor('event',dict(title='夏令时当天日期事件',day='2026-03-08',hour='',zone='America/New_York'))
        self.assertEqual(len(self.c.store.rows('event')),1)

    def test_F078_F086_deferred_events_survive_restart_and_merge_once(self):
        with patch('lumi_friends.app.time.time',return_value=NOW.timestamp()):
            self.c.policy.user = True
            self.c.s['notification_mode'] = 'defer'
            for title in ('延期事件一','延期事件二'):
                self.c.store.put('event',dict(title=title,day=NOW.date().isoformat(),hour='12:00',
                    zone='Asia/Shanghai',annual=False,notify=True,lead=0,dress=False))
            self.c.events(NOW)
            self.c.events(NOW)
            self.assertEqual(len(self.c.deferred),2)
            self.assertEqual(len(self.c.s['deferred_notifications']),2)
            self.c.s['quiet'] = True
            backup = self.root/'queue-backup.json'
            self.c.store.export(backup)
            self.assertNotIn('deferred_notifications',json.loads(backup.read_text(encoding='utf-8'))['settings'])
            self.c.shutdown()
            self.c = controller(self.app,self.root)
            self.c.timer.stop()
            self.assertTrue(self.c.behavior.quiet)
            self.assertEqual(len(self.c.deferred),2)
            calls = []
            self.c.notify = lambda *args,**kwargs:calls.append(args)
            self.c.behavior.quiet = False
            self.c.s['quiet'] = False
            self.c.policy.user = False
            self.c.reminders(0,NOW,0)
            self.assertEqual(len(calls),1)
            self.assertIn('2',calls[0][0])
            self.assertIn('延期事件一',calls[0][1])
            self.assertIn('延期事件二',calls[0][1])
            self.assertEqual(self.c.deferred,{})
            self.assertEqual(self.c.s['deferred_notifications'],{})
            self.c.reminders(0,NOW,0)
            self.assertEqual(len(calls),1)
            self.c.s['deferred_notifications'] = {'old':(NOW.timestamp()-1,'过期','不再提示')}
            self.c.restore_deferred()
            self.assertEqual(self.c.deferred,{})

    def test_F088_all_hat_options_have_renderable_art_on_all_roles(self):
        hats = [(title,code) for title,code in HATS if code] + [('陪伴星徽','growth_star')]
        for _,code in hats:
            if code not in ('none','spring','growth_star'):
                image = QImage(str(BUNDLE/'assets'/'props'/f'{code}.png'))
                self.assertFalse(image.isNull(),code)
        width,height = self.c.pet.width(),self.c.pet.height()
        sheet = QImage(width*4,(height+24)*len(hats),QImage.Format.Format_ARGB32)
        sheet.fill(Qt.GlobalColor.white)
        painter = QPainter(sheet)
        for column,role in enumerate(CHARACTERS):
            self.c.switch_role(role)
            self.c.behavior.focus = self.c.behavior.sleep = False
            self.c.behavior.paused = True
            self.c.behavior.action = None
            self.c.behavior.environment = None
            self.c.pet.timer.stop()
            self.c.pet.repaint()
            QTest.qWait(180)
            for row,(title,hat) in enumerate(hats):
                self.c.s['appearance'][role] = dict(hat=hat,lock=True)
                self.c.pet.bubble_text = self.c.pet.weather_text = self.c.pet.focus_text = ''
                self.c.pet.update()
                pixmap = self.c.pet.grab()
                self.assertFalse(pixmap.isNull())
                painter.drawPixmap(column*width,row*(height+24),pixmap)
        painter.end()
        self.assertTrue(sheet.save(str(self.evidence/'F088-wardrobe-render-contact-sheet.png')))
        (self.evidence/'F088-wardrobe-layout.json').write_text(json.dumps(
            dict(columns=list(CHARACTERS),rows=[dict(label=label,hat=code) for label,code in hats],
                 screenshot_kind='Qt source render contact sheet; static art presence only'),
            ensure_ascii=False,indent=2),encoding='utf-8')

    def test_F076_task_ui_edit_complete_restore_filter_delete_and_restart(self):
        self.editor('task',dict(title='中文待办验收',day='2026-12-02',body='第一行\n第二行'))
        task = self.c.store.rows('task')[0]
        self.editor('task',dict(title='修改后的待办'),task)
        panel = self.c.center.entries['task']
        panel.reload()
        self.assertEqual(panel.list.count(),1)
        panel.toggle()
        self.assertTrue(self.c.store.rows('task')[0]['done'])
        panel.toggle()
        self.assertFalse(self.c.store.rows('task')[0]['done'])
        self.c.store.put('task',dict(title='明天的待办',day='2026-12-03',done=False))
        panel.reload()
        self.assertEqual(panel.list.count(),1)
        panel.only_today.setChecked(False)
        self.assertEqual(panel.list.count(),2)
        self.c.store.save()
        restored = Store(self.root)
        try:
            matching = next(x for x in restored.rows('task') if x['id']==task['id'])
            self.assertEqual(matching['title'],'修改后的待办')
            self.assertEqual(matching['body'],'第一行\n第二行')
        finally:
            restored.close()
        panel.list.setCurrentRow(0)
        selected = panel.selected()['id']
        with patch('lumi_friends.notebook.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes):
            panel.remove()
        self.assertNotIn(selected,[x['id'] for x in self.c.store.rows('task')])
        self.capture(panel,'F076-task-list')

    def test_F079_note_autosave_close_pin_and_deleted_record_not_recreated(self):
        item = self.c.store.put('note',dict(title='便签验收',body=''))
        note = Note(self.c.store.rows('note')[0],self.c.store)
        self.windows.append(note)
        note.show()
        text = '中文第一行\n第二行：<&>\n第三行\n'
        note.body.setPlainText(text)
        note.pin.setChecked(True)
        QTest.qWait(500)
        self.assertEqual(note.status.text(),'已保存')
        self.assertEqual(self.c.store.rows('note')[0]['body'],text)
        self.assertTrue(self.c.store.rows('note')[0]['pinned'])
        self.capture(note,'F079-note-autosave')
        note.body.setPlainText(text+'关闭前刚输入')
        note.close()
        self.windows.remove(note)
        self.assertEqual(self.c.store.rows('note')[0]['body'],text+'关闭前刚输入')
        restored = Store(self.root)
        try:
            self.assertEqual(restored.rows('note')[0]['body'],text+'关闭前刚输入')
        finally:
            restored.close()
        note2 = Note(self.c.store.rows('note')[0],self.c.store)
        self.windows.append(note2)
        self.c.store.delete(item)
        note2.body.setPlainText('不得复活已删除便签')
        note2.save()
        self.assertEqual(self.c.store.rows('note'),[])

    def test_F080_F081_F082_F083_books_quotes_daily_switch_and_backup(self):
        self.editor('book',dict(title='测试书目',author='测试作者',reading='在读',score=4,body='多行感想\n第二行'))
        book = self.c.store.rows('book')[0]
        cover_path = self.root/'test-book-cover.png'
        cover = QImage(480,640,QImage.Format.Format_RGB32)
        cover.fill(Qt.GlobalColor.darkCyan)
        self.assertTrue(cover.save(str(cover_path)))
        editor = EntryEditor('book',book,self.c.store,self.c.center)
        self.windows.append(editor)
        with patch('lumi_friends.notebook.QFileDialog.getOpenFileName',return_value=(str(cover_path),'')):
            editor.choose_cover()
        editor.save()
        stored_cover = self.c.store.rows('book')[0]['cover']
        thumb = QImage.fromData(base64.b64decode(stored_cover))
        self.assertFalse(thumb.isNull())
        self.assertLessEqual(thumb.width(),240)
        self.assertLessEqual(thumb.height(),320)
        self.editor('quote',dict(title='',author='',body='第一条原创测试摘录',page='第 12 页',memo='测试备注',book=book['id']))
        quote = self.c.store.rows('quote')[0]
        self.assertEqual(quote['title'],'出处未填写')
        first = daily_sentence(self.c.store)
        self.assertIn('作者未填写',first[1])
        self.assertIn('出处未填写',first[1])
        self.editor('quote',dict(title='测试来源二',author='测试作者二',body='第二条原创测试摘录',book=book['id']))
        self.assertEqual(daily_sentence(self.c.store),first)
        next_value = daily_sentence(self.c.store,force=True)
        self.assertNotEqual(first[0],next_value[0])
        self.assertEqual(daily_sentence(self.c.store),next_value)
        selected = self.c.store.settings['daily_quote']['id']
        selected_row = next(x for x in self.c.store.rows('quote') if x['id']==selected)
        self.editor('quote',dict(body='编辑后的摘录内容'),selected_row)
        self.assertEqual(daily_sentence(self.c.store)[0],'编辑后的摘录内容')
        self.editor('reflection',dict(title='读书感悟验收',day='2026-12-02',book=book['id'],body='感悟正文\n换行保留'))
        self.editor('idea',dict(title='独立灵感验收',day='2026-12-02',body='没有关联书目的灵感'))
        book_panel = self.c.center.entries['book']
        book_panel.reload()
        self.assertIn('读书感悟验收',book_panel.summary.text())
        book_panel.search.setText('测试作者')
        self.assertEqual(book_panel.list.count(),1)
        self.capture(book_panel,'F080-book-links')
        quotes_panel = self.c.center.entries['quote']
        quotes_panel.reload()
        self.capture(quotes_panel,'F081-quote-metadata')
        backup = self.root/'personal-data.json'
        self.c.store.export(backup)
        settings,entries = Store.read_backup(backup)
        target = Store(self.root/'roundtrip')
        try:
            target.import_backup(settings,entries,True)
            for kind in ('book','quote','reflection','idea'):
                original = {r['id']:r for r in self.c.store.rows(kind)}
                self.assertEqual({r['id']:r for r in target.rows(kind)},original)
        finally:
            target.close()
        self.c.store.delete(book['id'])
        self.c.center.entries['reflection'].reload()
        self.assertEqual(len(self.c.store.rows('reflection')),1)
        self.assertEqual(len(self.c.store.rows('idea')),1)

    def test_F084_F085_F086_reminder_suppression_snooze_idle_and_no_burst(self):
        settings = self.c.s['reminders']
        settings.update(active_start='08:00',active_end='22:00',movement_enabled=True,
                        hydration_enabled=True,eye_rest_enabled=True,movement_interval_minutes=1,
                        hydration_interval_minutes=1,eye_rest_interval_minutes=1)
        sent = []
        self.c.notify = lambda *args,**kwargs:sent.append(args)
        self.c.reminder_active = dict(movement=59.,hydration=59.,eye_rest=59.)
        self.c.reminders(2,NOW,0)
        self.assertEqual(len(sent),1)
        self.c.reminders(1,NOW+timedelta(seconds=1),0)
        self.assertEqual(len(sent),1)
        self.c.reminder_active['movement'] = 59
        self.c.reminders(1,NOW+timedelta(seconds=2),200)
        self.assertEqual(self.c.reminder_active['movement'],0)
        self.c.last_reminder = -1e8
        self.c.behavior.quiet = True
        self.c.reminders(100,NOW,0)
        self.assertEqual(len(sent),1)
        self.c.behavior.quiet = False
        self.c.reminder_snooze = NOW.timestamp()+900
        self.c.reminders(100,NOW,0)
        self.assertEqual(len(sent),1)
        settings.update(movement_enabled=False,hydration_enabled=False,eye_rest_enabled=False)
        self.c.reminders(100,NOW,0)
        self.assertEqual(self.c.reminder_active,dict(movement=0.,hydration=0.,eye_rest=0.))

    def test_F087_F088_F089_growth_costume_per_role_restore_and_hemisphere(self):
        self.c.s['days'] = []
        for day in ('2026-12-01','2026-12-01','2026-12-02','2026-12-03'):
            self.c.record_day(day)
        self.assertEqual(len(self.c.s['days']),3)
        self.c.center.wardrobe_update()
        self.assertGreaterEqual(self.c.center.hats.findData('growth_star'),0)
        self.c.behavior.action = None
        self.c.growth_action()
        self.assertTrue(self.c.s['growth_bonus'])
        self.assertEqual(self.c.behavior.action.name,'bonus')
        appearances = {}
        for role in CHARACTERS:
            self.c.switch_role(role)
            center = self.c.center
            center.hats.setCurrentIndex(center.hats.findData('snowflake'))
            center.outfit_lock.setChecked(True)
            center.save_outfit()
            appearances[role] = dict(self.c.s['appearance'][role])
        self.c.store.save()
        restored = Store(self.root)
        try:
            self.assertEqual(restored.settings['appearance'],appearances)
            self.assertEqual(len(restored.settings['days']),3)
            self.assertTrue(restored.settings['growth_bonus'])
        finally:
            restored.close()
        self.c.center.reset_outfit()
        self.assertNotIn(self.c.behavior.character,self.c.s['appearance'])
        self.assertEqual(len(self.c.s['appearance']),3)
        self.c.s['theme'] = 'auto'
        self.c.s['hemisphere'] = 'north'
        self.c.tick()
        self.assertEqual(self.c.pet.theme,'winter')
        self.c.s['hemisphere'] = 'south'
        self.c.tick()
        self.assertEqual(self.c.pet.theme,'summer')
        self.c.s['hemisphere'] = 'auto'
        self.c.s['cities'] = [dict(id='sydney-test',name='Sydney test',lat=-33.8688,lon=151.2093,
                                   timezone='Australia/Sydney')]
        self.c.s['active_city'] = 'sydney-test'
        self.c.tick()
        self.assertEqual(self.c.pet.theme,'summer')
        self.c.s['cities'] = [dict(id='vancouver-test',name='Vancouver test',lat=49.2827,lon=-123.1207,
                                   timezone='America/Vancouver')]
        self.c.s['active_city'] = 'vancouver-test'
        # At March 1 UTC, Vancouver is still in February: city-local month matters.
        with patch('lumi_friends.app.local_time',return_value=datetime(2026,3,1,1,tzinfo=timezone.utc)):
            self.c.tick()
            self.assertEqual(self.c.pet.theme,'winter')
        self.c.s['theme'] = 'off'
        self.c.tick()
        self.assertEqual(self.c.pet.theme,'off')
        before = self.c.store.put('note',dict(title='成长重置保留',body='正文'))
        self.c.reset_growth()
        self.assertEqual(self.c.s['days'],[])
        self.assertFalse(self.c.s['growth_bonus'])
        self.assertIn(before,[r['id'] for r in self.c.store.rows('note')])
        self.assertEqual(len(EGGS),16)

    def test_new_chat_action_confirmation_and_memory_opt_in_integration(self):
        self.c.s['ai']['enabled'] = False
        self.assertTrue(self.c.send_chat('添加待办：聊天确认验收'))
        self.assertEqual(self.c.store.rows('task'),[])
        dialog = self.c.action_dialog
        self.capture(dialog,'new-action-confirmation')
        QTest.mouseClick(dialog.button(QMessageBox.StandardButton.Cancel),Qt.MouseButton.LeftButton)
        self.assertEqual(self.c.store.rows('task'),[])
        self.assertTrue(self.c.send_chat('添加待办：聊天确认验收'))
        QTest.mouseClick(self.c.action_dialog.button(QMessageBox.StandardButton.Ok),Qt.MouseButton.LeftButton)
        self.assertEqual(self.c.store.rows('task')[0]['title'],'聊天确认验收')
        self.assertTrue(self.c.send_chat('20分钟后提醒我取快递'))
        QTest.mouseClick(self.c.action_dialog.button(QMessageBox.StandardButton.Ok),Qt.MouseButton.LeftButton)
        self.assertEqual(len(self.c.store.rows('event')),1)
        notices = []
        self.c.notify = lambda *args,**kwargs:notices.append(args)
        self.assertEqual(deliver_due_reminders(self.c,NOW+timedelta(hours=2)),1)
        self.assertEqual(deliver_due_reminders(self.c,NOW+timedelta(hours=3)),0)
        self.assertTrue(self.c.send_chat('陪我专注25分钟'))
        QTest.mouseClick(self.c.action_dialog.button(QMessageBox.StandardButton.Ok),Qt.MouseButton.LeftButton)
        self.assertTrue(self.c.focus.running)
        self.assertTrue(self.c.send_chat('记住：我喜欢简短的回答。'))
        memory = self.c.tool_dialogs['memory-draft']
        self.assertEqual(self.c.memory.rows(),[])
        memory.save_entry()
        self.assertEqual(len(self.c.memory.rows()),1)
        self.assertEqual(self.c.memory.context(),'')
        self.c.memory.set_enabled(True)
        self.assertIn('我喜欢简短的回答',self.c.memory.context())
        self.c.chat._context = [dict(role='assistant',content='旧上下文')]
        self.c.memory.set_enabled(False)
        self.assertEqual(self.c.chat._context,[])
        self.assertEqual(self.c.memory.context(),'')
        self.assertGreater(len(self.c.chat.history),0)
        self.capture(memory,'new-memory-consent')


if __name__ == '__main__':
    unittest.main()
