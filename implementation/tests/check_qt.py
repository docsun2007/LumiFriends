"""Qt integration and evidence capture. Run from the implementation directory."""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from lumi_friends.app import Controller, SingleInstance
from lumi_friends.behavior import EGGS
from lumi_friends.data import init_logging
from lumi_friends.weather import Environment, rows_by_time


def until(condition, seconds=10):
    start = time.monotonic()
    while not condition():
        if time.monotonic()-start >= seconds:
            raise AssertionError('Condition was not met before timeout')
        QTest.qWait(35)


def grab(widget, name):
    output = EVIDENCE/f'{name}.png'
    assert widget.grab().save(str(output)), output


class CompatibleHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.calls.append(body)
        if body.get('stream'):
            wire = ('data: {"choices":[{"delta":{"content":"夹具回复"}}]}\r\n\r\n'
                    'data: [DONE]\r\n\r\n').encode()
            content_type = 'text/event-stream'
        else:
            wire = json.dumps({'choices':[{'message':{'content':'夹具连接成功'}}]}).encode()
            content_type = 'application/json'
        self.send_response(200)
        self.send_header('Content-Type',content_type)
        self.send_header('Content-Length',str(len(wire)))
        self.end_headers()
        if body.get('messages', [])[-1]['content'] == '验证取消':
            self.server.allow_delayed.wait(4)
        try:
            self.wfile.write(wire)
        except (BrokenPipeError,ConnectionResetError):
            pass


def verify(controller):
    c = controller
    pet = c.pet
    assert c.center.stack.currentWidget() == c.center.pages['weather']
    assert c.center.city_setup.isVisible()
    assert c.weather.city() is None
    assert not any(key.startswith('weather-') for key in c.http.active)
    grab(c.center,'first-city-choice')
    search_panel = c.center.weather_tabs.widget(1)
    shanghai = next(b for b in search_panel.findChildren(QPushButton) if b.text() == '上海')
    QTest.mouseClick(shanghai,Qt.MouseButton.LeftButton)
    assert c.center.search.text() == 'Shanghai'
    c.center.search.clear()
    choose = next(b for b in c.center.city_setup.findChildren(QPushButton) if b.text() == '青岛')
    QTest.mouseClick(choose,Qt.MouseButton.LeftButton)
    assert c.weather.city()['id'] == '1797929'
    assert not c.center.city_setup.isVisible()
    c.open_center('home')
    assert pet.isVisible()
    assert c.behavior.character == 'penguin'
    c.center.activateWindow()
    QTest.qWait(250)
    default_pos = pet.pos()
    r = pet.current_target
    local = QPoint(round(r.x()+.57*r.width()),round(r.y()+.54*r.height()))
    assert pet.hit_body(local)
    QTest.mousePress(pet,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,local)
    QTest.mouseMove(pet,local-QPoint(110,90),120)
    assert pet.dragging
    QTest.mouseRelease(pet,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,local)
    QTest.qWait(540)
    assert pet.pos() != default_pos and c.s['position']
    assert not pet.dragging and c.behavior.action is None
    real,_,quality = c.weather.record()
    if ARGS.live:
        until(lambda: c.weather.record()[2]=='fresh',18)
        real,_,quality = c.weather.record()
        assert len(list(rows_by_time(real.get('daily')))) == 7
        assert len(list(rows_by_time(real.get('hourly')))) >= 7*24
        assert c.weather.environment.available
        assert c.weather.city()['id']=='1797929'
        c.open_center('weather')
        QTest.qWait(100)
        grab(c.center,'live-weather')
        snap = {
            'at_utc':datetime.now(timezone.utc).isoformat(), 'city': c.weather.city(),
            'quality':quality, 'model':real['current'], 'units':real['current_units'],
            'animation_environment':vars(c.weather.environment),
            'hours':len(list(rows_by_time(real.get('hourly')))),
            'days':len(list(rows_by_time(real.get('daily')))),
        }
        (EVIDENCE/'live-weather.json').write_text(json.dumps(snap,ensure_ascii=False,indent=2),encoding='utf-8')
    clock = c.focus
    c.s['focus']['work_minutes'] = 2
    task = c.store.put('task',{'title':'测试关联任务','day':datetime.now().date().isoformat()})
    c.focus_start(task)
    assert clock.running and c.behavior.focus
    QTest.qWait(350)
    grab(pet,'reading')
    c.open_center('focus')
    assert '专注' in c.center.focus_label.text()
    clock.pause()
    assert clock.remaining() < 120 and not clock.running
    clock.stop()
    c.tick()
    c.policy.user = True
    c.policy.fullscreen = True
    c.apply_visibility()
    assert not pet.isVisible() and not pet.timer.isActive()
    c.policy.fullscreen = False
    c.apply_visibility()
    assert not pet.isVisible()
    c.show_pet()
    assert pet.isVisible() and pet.timer.isActive()
    c.center.apply_fixture()
    assert c.weather.record()[2]=='test'
    c.center.route('debug')
    c.center.route('home')
    assert c.weather.preview is None
    c.behavior.action = None
    mock_tray = c.tray_available
    original_tray = mock_tray()
    if not original_tray:
        c.tray_available = lambda: True
    c.center.close()
    assert not c.center.isVisible() and pet.isVisible()
    pet.close()
    assert not pet.isVisible() and not c.exiting
    c.tray_clicked(c.tray.ActivationReason.Trigger)
    assert pet.isVisible()
    c.tray_available = mock_tray
    c.behavior.action = None
    for role in ('penguin','otter','dragon','lumi'):
        c.switch_role(role)
        for state in ('clear','rain','snow','wind','night'):
            c.behavior.environment = Environment(category={'wind':'cloudy','night':'clear'}.get(state,state),
                                                  current=True,available=True,windy=state=='wind',night=state=='night')
            pet.weather_text = '测试夹具 · '+state
            pet.update()
            QTest.qWait(180)
            grab(pet,f'fixture-{role}-{state}')
    for code,egg in EGGS.items():
        c.behavior.action = None
        c.behavior.preview_at = -1000
        c.preview_egg(code)
        assert c.behavior.action and c.behavior.action.egg['id'] == code
        c.behavior.action.start -= 2
        c.behavior.action.end -= 2
        QTest.qWait(180)
        grab(pet,'preview-'+code)
    c.behavior.action = None
    c.sync_weather()
    with ThreadingHTTPServer(('127.0.0.1',0),CompatibleHandler) as server:
        server.calls = []
        server.allow_delayed = threading.Event()
        worker = threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        c.s['ai'].update(enabled=True,provider='local',model='mock-test-only',
                         base_url=f'http://127.0.0.1:{server.server_port}/v1',stream=True)
        c.chat.request('',c.behavior.character,test=True)
        until(lambda:not c.chat.busy)
        assert len(server.calls)==1 and not c.chat.history
        c.chat.request('测试流式',c.behavior.character)
        until(lambda:not c.chat.busy)
        assert c.chat.history[-1]['content']=='夹具回复'
        c.chat.request('验证取消',c.behavior.character)
        until(lambda:len(server.calls)==3)
        c.chat.cancel()
        assert not c.chat.busy
        server.allow_delayed.set()
        server.shutdown()
    c.shutdown()
    assert not pet.isVisible() and not c.tray.isVisible()
    print(json.dumps({
        'default':'penguin','drag':True,'focus':True,'pet_render_combinations':20,
        'egg_preview_paths':len(EGGS),'ai_simulated_requests':3,'explicit_exit':True,
        'tray_api_available':original_tray,'live_weather':ARGS.live,'platform':sys.platform,
        'qt_platform':QApplication.platformName(),'status':'PASS'
    },ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--evidence',type=Path,default=Path('reports/evidence/qt'))
    ARGS = parser.parse_args()
    EVIDENCE = ARGS.evidence
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory(prefix='Lumi-验证-') as temp:
        root = Path(temp)
        init_logging(root)
        i = SingleInstance(root)
        assert i.acquire('show')
        c = Controller(app,root,i,SimpleNamespace(developer=True,background=False,center=True))
        try:
            verify(c)
        finally:
            if not c.exiting:
                c.shutdown()
