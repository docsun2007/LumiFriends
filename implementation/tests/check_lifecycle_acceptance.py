"""Source Qt lifecycle acceptance, not native Windows proof.

From implementation run with PYTHONPATH=src QT_QPA_PLATFORM=offscreen.
Uses isolated data, actual IPC child processes, simulated foreground/monitor
adapters and Qt controls. No real user's content, registry or AI is accessed.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import json, logging, subprocess, sys, tempfile, time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from PySide6.QtCore import QPoint,QRect,QSize,Qt
from PySide6.QtTest import QSignalSpy,QTest
from PySide6.QtWidgets import QApplication
from lumi_friends.app import Controller,SingleInstance
from lumi_friends.data import Store,init_logging
from lumi_friends.pet import constrained
from lumi_friends.windows import Foreground


def until(check):
    start=time.monotonic()
    while not check():
        if time.monotonic()-start>10: raise AssertionError('Local IPC timeout')
        QTest.qWait(20)


def verify(c,app):
    facts={};pet=c.pet
    c.timer.stop();c.weather.poll.stop()
    c.s['behavior']['automatic_walk']=False;c.behavior.action=None
    c.tray_available=lambda:True # explicitly simulated shell availability
    c.windows=True
    c.open_center('home');QTest.qWait(60)
    c.center.home_button.click()
    assert not pet.isVisible() and not c.exiting
    c.center.home_button.click()
    assert pet.isVisible() and c.center.home_button.text()=='隐藏桌宠'
    facts['F003']='PASS: real button hides/shows same controller'
    c.focus.start();remaining=c.focus.remaining()
    c.center.close();assert not c.center.isVisible() and pet.isVisible() and not c.exiting
    pet.close();QTest.qWait(90)
    assert not pet.isVisible() and not c.exiting and c.focus.running
    assert c.focus.remaining()<remaining and not pet.timer.isActive()
    c.focus.stop()
    facts['F004']='PASS: closing Qt windows preserves controller/focus; tray availability simulated'
    labels=[a.text() for a in c.tray_menu.actions()]
    assert set(['显示桌宠','隐藏桌宠','找回桌宠','打开控制中心','切换角色','天气与时钟',
                '开始／暂停专注','日程与今日待办','我的书架','装扮与彩蛋','安静模式',
                '始终置顶','鼠标穿透','设置','退出程序'])<=set(labels)
    roles=c.tray_menu.controls[7]
    for action in roles.actions():
        action.trigger()
        assert c.behavior.character==action.data()
    c.switch_role('penguin')
    c.s['window']['mode']='desktop';c.policy.away=True
    c.tray_clicked(c.tray.ActivationReason.Trigger)
    assert pet.isVisible() and not c.policy.away and c.desktop_revealed_until>time.monotonic()
    c.policy.user=True;c.policy.away=True;c.apply_visibility();c.wake_existing(False)
    assert pet.isVisible() and not c.policy.user and not c.policy.away
    facts['F005']='PASS: required menu actions, four real role actions, tray Trigger desktop-only recovery; native icon pending'
    c.s['window']['mode']='always_on_top'
    for _ in range(3):
        c.hide_pet()
        process=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--secondary',str(c.store.directory)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        until(lambda:process.poll() is not None)
        output,error=process.communicate()
        assert process.returncode==0,(output,error)
        assert output.strip()==b'EXISTING_INSTANCE';until(pet.isVisible)
    until(lambda:not c.instance.sockets)
    facts['F007']='PASS: 3 actual child processes use primary lock/IPC, wake and exit'
    assert pet.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert pet.windowFlags()&Qt.WindowType.FramelessWindowHint
    facts['F011']='PASS: Qt transparency/borderless flags; real wallpaper compositing pending'
    for height in (80,160,300):
        c.s['character']['visible_height_dip']=height;pet.set_size();pet.update();QTest.qWait(45)
        assert pet.current_target.height()>height*.5
        assert pet.current_frame and not pet.current_frame.isNull()
        assert pet.current_target.intersects(pet.rect())
    c.reset_position();assert c.s['character']['visible_height_dip']==160
    facts['F014']='PASS: 80/160/300 actual rendered character frames; native DPI quality pending'
    for mode,top in (('floating',False),('always_on_top',True),('desktop',True)):
        c.s['window']['mode']=mode;pet.set_mode()
        assert bool(pet.windowFlags()&Qt.WindowType.WindowStaysOnTopHint)==top
    facts['F015']='PASS: topmost flag; external window stacking pending'
    facts['F016']='PASS: floating flag; external window stacking pending'
    c.desktop_revealed_until=0;c.desktop_misses=0
    with patch('lumi_friends.app.foreground',return_value=Foreground(desktop=False)):c.tick();c.tick()
    assert c.policy.away and not pet.isVisible()
    with patch('lumi_friends.app.foreground',return_value=Foreground(desktop=True)):c.tick()
    assert not c.policy.away and pet.isVisible()
    facts['F017']='PASS: injected foreground transition/debounce; Explorer/Win+D pending'
    c.s['window'].update(mode='always_on_top',click_through=True);pet.set_mode()
    assert pet.windowFlags()&Qt.WindowType.WindowTransparentForInput
    c.policy.user=True;pet.move(-100000,-100000);c.recover()
    assert pet.isVisible() and not c.s['window']['click_through']
    assert not pet.windowFlags()&Qt.WindowType.WindowTransparentForInput
    assert app.primaryScreen().availableGeometry().intersects(pet.geometry())
    facts['F018']='PASS: transparent-input flag and recovery; external-process click pending'
    facts['F019']='PASS: recover hidden/offscreen/click-through and reset default size'
    area=QRect(-1920,-200,1920,1080)
    for origin in (QPoint(-9999,-9999),QPoint(9999,9999),QPoint(-1800,-100)):
        assert area.contains(QRect(constrained(origin,QSize(311,322),area),QSize(311,322)))
    facts['F013']='PASS: negative monitor clamp math; physical multi-monitor/DPI/hotplug NOT_RUN'
    screen=SimpleNamespace(geometry=lambda:QRect(0,0,1000,800));work=QRect(0,0,1000,760)
    action=SimpleNamespace(name='walk');c.s['activity']='range';c.s['activity_rect']=[100,120,700,600]
    pet.move(790,500);pet.facing=1
    with patch('lumi_friends.pet.work_area',return_value=work):pet.walk(.1,action)
    assert QRect(100,120,700,600).contains(pet.geometry()) and pet.facing==-1
    c.s['activity']='nearby';c.s['behavior']['wander_radius_dip']=50;pet.move(300,200);pet.anchored=pet.pos()
    with patch('lumi_friends.pet.work_area',return_value=work):
        for _ in range(100):pet.walk(.1,action)
    assert abs(pet.x()-300)<=50 and pet.y()==200
    facts['F020']='PASS: rectangle/nearby bounds and edge turn; drag checked in companion flow'
    c.s['activity']='edge'
    for work,edge in ((QRect(0,0,1000,760),'bottom'),(QRect(40,0,960,800),'left'),(QRect(0,40,1000,760),'top'),(QRect(0,0,960,800),'right')):
        pet.move(300,200)
        with patch('lumi_friends.pet.work_area',return_value=work),patch('lumi_friends.pet.QGuiApplication.screenAt',return_value=screen):pet.walk(.1,action)
        assert work.contains(pet.geometry())
        assert {'bottom':pet.geometry().bottom()==work.bottom(),'left':pet.x()==work.left(),
                'top':pet.y()==work.top(),'right':pet.geometry().right()==work.right()}[edge]
    facts['F021']='PASS: all four simulated taskbar edges; real auto-hide pending'
    c.s['window'].update(mode='always_on_top',fullscreen_auto_hide=True,maximize_auto_hide=False)
    c.policy.user=False;c.fullscreen_misses=0
    with patch('lumi_friends.app.foreground',return_value=Foreground(desktop=False,fullscreen=True)):c.tick();c.tick()
    assert c.policy.fullscreen and not pet.isVisible()
    c.policy.user=True
    with patch('lumi_friends.app.foreground',return_value=Foreground(desktop=False,maximized=True)):c.tick()
    assert not c.policy.fullscreen and not pet.isVisible()
    c.show_pet();assert pet.isVisible();c.s['maximized_exclusions']=['fixture.exe']
    with patch('lumi_friends.app.foreground',return_value=Foreground(desktop=False,fullscreen=True,image='fixture.exe')):c.tick();c.tick()
    assert not c.policy.fullscreen and pet.isVisible()
    facts['F022']='PASS: fullscreen/maximized/manual-hidden/excluded app adapters'
    assert pet.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert pet.windowFlags()&Qt.WindowType.WindowDoesNotAcceptFocus
    c.behavior.action=None;pet.notify('这是一条可以单独关闭的气泡。',force=True);QTest.qWait(60)
    assert not pet.bubble_close_rect.isEmpty()
    chats=QSignalSpy(pet.chat_requested)
    QTest.mouseClick(pet,Qt.MouseButton.LeftButton,pos=pet.bubble_close_rect.center().toPoint())
    assert not pet.bubble_text and pet.isVisible() and chats.count()==0
    facts['F024']='PASS: nonactivating/no-focus flags and separate bubble dismissal; editor focus/native IME pending'
    c.s['activity']='fixed';c.s['quiet']=True;c.switch_role('otter');pet.restore_position(True);pet.save_position();c.store.save()
    expected={key:c.s[key] for key in ('position','activity','quiet')};expected['character']=dict(c.s['character'])
    c.shutdown()
    assert not c.tray.isVisible() and not pet.isVisible()
    assert not any(timer.isActive() for timer in (c.timer,c.weather.poll,pet.timer,c.quick_menu.timer))
    assert not c.selection.registered and not c.http.active and not c.instance.sockets
    facts['F006']='PASS: shutdown stops timers/IPC/services and visible windows'
    saved=Store(c.store.directory)
    try:
        for key,value in expected.items():assert saved.settings[key]==value,key
    finally:saved.close()
    facts['F008']='PASS: role/size/activity/position/settings reopen from disk; hotplug pending'
    return facts


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--secondary',type=Path)
    parser.add_argument('--evidence',type=Path,default=Path('reports/v1.1.1/lifecycle-source.json'));args=parser.parse_args()
    app=QApplication([]);app.setQuitOnLastWindowClosed(False)
    if args.secondary:
        instance=SingleInstance(args.secondary)
        if not instance.acquire('show'):print('EXISTING_INSTANCE');return
        instance.close();raise SystemExit('ERROR: acquired second instance')
    with tempfile.TemporaryDirectory(prefix='Lumi-lifecycle-验收-') as tmp,ExitStack() as stack:
        root=Path(tmp);init_logging(root);stack.callback(logging.shutdown)
        stack.enter_context(patch('lumi_friends.app.local_time',return_value=datetime(2026,12,3,12,tzinfo=timezone.utc)))
        stack.enter_context(patch('lumi_friends.app.idle_seconds',return_value=0))
        stack.enter_context(patch('lumi_friends.app.foreground',return_value=Foreground(desktop=True)))
        instance=SingleInstance(root);assert instance.acquire('show')
        c=Controller(app,root,instance,SimpleNamespace(developer=False,background=False,center=True))
        try:facts=verify(c,app)
        finally:
            if not c.exiting:c.shutdown()
    result=dict(status='PASS',environment=f'{sys.platform} / Qt {app.platformName()}',native_windows_validation=False,
                foreground_and_monitors='injected adapters',tray_availability='simulated True',results=facts)
    args.evidence.parent.mkdir(parents=True,exist_ok=True);args.evidence.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
if __name__=='__main__':main()
