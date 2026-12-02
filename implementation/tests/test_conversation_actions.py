import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import unittest
from zoneinfo import ZoneInfo

from lumi_friends.conversation_actions import (ActionDraft, deliver_due_reminders,
                                               execute_action, parse_action)
from lumi_friends.data import FocusTimer, Store, event_occurrence


SHANGHAI = ZoneInfo('Asia/Shanghai')
NOW = datetime(2026,12,2,14,15,42,tzinfo=SHANGHAI)


class ConversationActions(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root)
        self.wall = [NOW.timestamp()]
        self.mono = [100.]
        self.notices = []
        self.messages = []
        self.c = SimpleNamespace(store=self.store,s=self.store.settings,center=None,
                                 policy=SimpleNamespace(hidden=lambda:False),
                                 behavior=SimpleNamespace(quiet=False,character='penguin'),
                                 notify=lambda *args,**kwargs:self.notices.append((args,kwargs)),
                                 chat=SimpleNamespace(add_local_message=lambda *args,**kwargs:self.messages.append((args,kwargs))))
        self.c.focus = FocusTimer(self.c.s,self.store.save,lambda _:None,
                                 now=lambda:self.wall[0],mono=lambda:self.mono[0])
        self.c.focus_start = lambda:self.c.focus.start()

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_parser_requires_explicit_intent_and_never_mutates_store(self):
        for text in ('今天过得怎么样','如何设置提醒','我完成了好多任务','帮我分析专注方法',
                     '请解释添加待办的功能','模型说：20分钟后提醒我取快递'):
            with self.subTest(text=text):
                self.assertIsNone(parse_action(text,NOW))
        self.assertEqual(parse_action('把写报告加入待办',NOW),ActionDraft('task_add',title='写报告'))
        self.assertEqual(parse_action('添加待办：写报告',NOW),ActionDraft('task_add',title='写报告'))
        self.assertEqual(parse_action('完成待办：写报告',NOW),ActionDraft('task_complete',title='写报告'))
        self.assertEqual(parse_action('把待办“写报告”标记为完成',NOW),ActionDraft('task_complete',title='写报告'))
        self.assertEqual(parse_action('陪我专注二十五分钟',NOW),ActionDraft('focus_start',minutes=25))
        self.assertEqual(parse_action('开始半小时专注',NOW),ActionDraft('focus_start',minutes=30))
        self.assertEqual(self.store.rows(),[])
        self.assertFalse(self.c.focus.active)

    def test_reminder_relative_absolute_timezone_and_dst(self):
        draft = parse_action('请20分钟后提醒我取快递',NOW)
        self.assertEqual(draft.when,NOW+timedelta(minutes=20))
        self.assertIn('Asia/Shanghai',draft.summary)
        self.assertEqual(draft.title,'取快递')
        tomorrow = parse_action('明天上午9点提醒我开会',NOW)
        self.assertEqual(tomorrow.when,datetime(2026,12,3,9,tzinfo=SHANGHAI))
        next_clock = parse_action('9:30提醒我出门',NOW)
        self.assertEqual(next_clock.when,datetime(2026,12,3,9,30,tzinfo=SHANGHAI))
        afternoon = parse_action('下午3点半提醒我伸展',NOW)
        self.assertEqual(afternoon.when,datetime(2026,12,2,15,30,tzinfo=SHANGHAI))
        ny = ZoneInfo('America/New_York')
        spring = datetime(2026,3,8,1,50,tzinfo=ny)
        later = parse_action('20分钟后提醒我休息',spring)
        self.assertEqual(later.when.hour,3)
        self.assertEqual(later.when.timestamp()-spring.timestamp(),1200)
        with self.assertRaisesRegex(ValueError,'不存在'):
            parse_action('今天2:30提醒我休息',spring)
        with self.assertRaisesRegex(ValueError,'重复'):
            parse_action('今天1:30提醒我休息',datetime(2026,11,1,0,30,tzinfo=ny))

    def test_invalid_or_expired_commands_do_not_silently_change_time(self):
        for text in ('0分钟后提醒我取快递','0.5分钟后提醒我取快递','明天25点提醒我出门',
                     '今天上午9点提醒我开会','明天上午9点提醒我','提醒我吃饭','陪我专注',
                     '陪我专注999分钟','今晚12点提醒我出门','添加待办：'):
            with self.subTest(text=text),self.assertRaises(ValueError):
                parse_action(text,NOW)
        draft = parse_action('1分钟后提醒我出门',NOW)
        with self.assertRaisesRegex(ValueError,'时间已过'):
            execute_action(self.c,draft,now=NOW+timedelta(minutes=2))
        self.assertEqual(self.store.rows(),[])

    def test_reminders_persist_and_deliver_after_restart_without_three_minute_loss(self):
        for title in ('取快递','关窗'):
            execute_action(self.c,parse_action(f'20分钟后提醒我{title}',NOW),now=NOW)
        entries = self.store.rows('event')
        self.assertEqual(len(entries),2)
        self.assertTrue(all(e['notify'] and not e['annual'] and e['chat_reminder'] for e in entries))
        self.assertEqual(event_occurrence(entries[0],NOW),NOW+timedelta(minutes=20))
        self.assertEqual(deliver_due_reminders(self.c,NOW),0)
        self.store.close()
        self.store = Store(self.root)
        self.c.store,self.c.s = self.store,self.store.settings
        self.assertEqual(deliver_due_reminders(self.c,NOW+timedelta(hours=2)),2)
        self.assertEqual(len(self.notices),1)
        self.assertIn('2',self.notices[0][0][0])
        self.assertEqual(len(self.messages),1)
        self.assertEqual(self.messages[0][1]['kind'],'task')
        self.assertEqual(deliver_due_reminders(self.c,NOW+timedelta(hours=3)),0)
        self.store.close()
        self.store = Store(self.root)
        self.c.store,self.c.s = self.store,self.store.settings
        self.assertEqual(deliver_due_reminders(self.c,NOW+timedelta(days=1)),0)

    def test_quiet_hidden_and_paused_reminders_stay_pending_on_disk(self):
        execute_action(self.c,parse_action('1分钟后提醒我休息',NOW),now=NOW)
        due = NOW+timedelta(minutes=5)
        self.c.behavior.quiet = True
        self.assertEqual(deliver_due_reminders(self.c,due),0)
        self.c.behavior.quiet = False
        self.c.policy.hidden = lambda:True
        self.assertEqual(deliver_due_reminders(self.c,due),0)
        self.c.policy.hidden = lambda:False
        self.c.s['paused'] = True
        self.assertEqual(deliver_due_reminders(self.c,due),0)
        self.assertFalse(self.store.rows('event')[0]['chat_reminder_delivered'])
        self.c.s['paused'] = False
        self.assertEqual(deliver_due_reminders(self.c,due),1)
        self.assertTrue(self.store.rows('event')[0]['chat_reminder_delivered'])

    def test_editing_event_time_rearms_but_notify_off_prevents_delivery(self):
        execute_action(self.c,parse_action('1分钟后提醒我喝水',NOW),now=NOW)
        self.assertEqual(deliver_due_reminders(self.c,NOW+timedelta(minutes=2)),1)
        entry = self.store.rows('event')[0]
        self.store.put('event',dict(entry,hour='15:30:00',notify=False),entry['id'])
        later = NOW+timedelta(hours=2)
        self.assertEqual(deliver_due_reminders(self.c,later),0)
        entry = self.store.rows('event')[0]
        self.store.put('event',dict(entry,notify=True),entry['id'])
        self.assertEqual(deliver_due_reminders(self.c,later),1)

    def test_task_completion_exact_and_duplicate_titles_are_not_guessed(self):
        draft = parse_action('添加待办：写报告',NOW)
        execute_action(self.c,draft,now=NOW)
        row = self.store.rows('task')[0]
        self.assertEqual(row['day'],'2026-12-02')
        self.assertFalse(row['done'])
        with self.assertRaisesRegex(ValueError,'完全同名'):
            execute_action(self.c,ActionDraft('task_complete',title='报告'),now=NOW)
        execute_action(self.c,ActionDraft('task_complete',title='写报告'),now=NOW)
        self.assertTrue(self.store.rows('task')[0]['done'])
        execute_action(self.c,draft,now=NOW)
        with self.assertRaisesRegex(ValueError,'多条同名'):
            execute_action(self.c,ActionDraft('task_complete',title='写报告'),now=NOW)
        self.assertEqual(sum(bool(e['done']) for e in self.store.rows('task')),1)

    def test_focus_one_round_duration_pause_resume_and_existing_timer_protection(self):
        default = self.c.s['focus']['work_minutes']
        execute_action(self.c,ActionDraft('focus_start',minutes=17),now=NOW)
        self.assertTrue(self.c.focus.running)
        self.assertEqual(self.c.focus.remaining(),17*60)
        self.assertEqual(self.c.s['focus']['work_minutes'],default)
        active = dict(self.c.focus.state)
        with self.assertRaisesRegex(ValueError,'已有'):
            execute_action(self.c,ActionDraft('focus_start',minutes=5),now=NOW)
        self.assertEqual(self.c.focus.state,active)
        self.wall[0] += 100
        self.mono[0] += 100
        execute_action(self.c,parse_action('暂停专注',NOW),now=NOW)
        self.assertFalse(self.c.focus.running)
        self.assertEqual(self.c.focus.remaining(),920)
        with self.assertRaises(ValueError):
            execute_action(self.c,ActionDraft('focus_start',minutes=5),now=NOW)
        self.wall[0] += 50
        self.mono[0] += 50
        execute_action(self.c,parse_action('恢复专注',NOW),now=NOW)
        self.assertTrue(self.c.focus.running)
        self.assertEqual(self.c.focus.remaining(),920)
        self.assertEqual(self.c.focus.state['id'],active['id'])

    def test_execute_revalidates_manually_constructed_drafts_and_backup_roundtrip(self):
        for draft in (ActionDraft('shell',title='anything'),ActionDraft('focus_start',minutes=True),
                      ActionDraft('task_add',title=''),ActionDraft('reminder',title='x',when=NOW.replace(tzinfo=None))):
            with self.subTest(draft=draft),self.assertRaises(ValueError):
                execute_action(self.c,draft,now=NOW)
        execute_action(self.c,parse_action('20分钟后提醒我取快递',NOW),now=NOW)
        target = self.root/'backup.json'
        self.store.export(target)
        _, entries = Store.read_backup(target)
        self.assertEqual(len(entries),1)
        self.assertTrue(entries[0]['chat_reminder'])
        self.assertEqual(entries[0]['hour'],'14:35:42')


if __name__ == '__main__':
    unittest.main()
