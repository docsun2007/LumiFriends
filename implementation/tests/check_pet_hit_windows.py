"""T021/T023 real cross-process Win32 mouse test (run only on a free desktop).

Windows Python: python -X utf8 tests/check_pet_hit_windows.py --evidence PATH
--disable-mask --expect-blank blocked is a controlled pre-fix-mechanism baseline,
not a claim to have run an old EXE. Receiver is a separate native Win32 process;
no HTTRANSPARENT return value is accepted as evidence of a delivered click.
"""
import argparse
import ctypes as C
from ctypes import wintypes as W
import json,os,subprocess,sys,tempfile,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))

def api(dll,name,result,*args):
    fn=getattr(dll,name);fn.restype=result;fn.argtypes=args;return fn

def receiver(path,bounds):
    user=C.WinDLL('user32',use_last_error=True);kernel=C.WinDLL('kernel32')
    try:
        api(user,'SetProcessDpiAwarenessContext',W.BOOL,W.HANDLE)(C.c_void_p(-4))
    except AttributeError:pass
    proc=C.WINFUNCTYPE(C.c_ssize_t,W.HWND,W.UINT,W.WPARAM,W.LPARAM)
    default=api(user,'DefWindowProcW',C.c_ssize_t,W.HWND,W.UINT,W.WPARAM,W.LPARAM)
    destroy=api(user,'DestroyWindow',W.BOOL,W.HWND)
    quit_=api(user,'PostQuitMessage',None,C.c_int)
    state={'pid':os.getpid(),'hwnd':None,'clicks':0,'last_click':None}
    def write():
        temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(state),encoding='utf-8');temporary.replace(path)
    @proc
    def callback(hwnd,msg,wp,lp):
        if msg==0x0201:
            state['clicks']+=1
            state['last_click']=[C.c_short(lp&0xffff).value,C.c_short((lp>>16)&0xffff).value]
            write();return 0
        if msg==0x0010:destroy(hwnd);return 0
        if msg==0x0002:quit_(0);return 0
        return default(hwnd,msg,wp,lp)
    class Class(C.Structure):
        _fields_=[('style',W.UINT),('proc',proc),('extra',C.c_int),('window_extra',C.c_int),
                  ('instance',W.HINSTANCE),('icon',W.HICON),('cursor',W.HANDLE),('brush',W.HBRUSH),
                  ('menu',W.LPCWSTR),('name',W.LPCWSTR)]
    instance=api(kernel,'GetModuleHandleW',W.HMODULE,W.LPCWSTR)(None)
    name=f'LumiHitReceiver{os.getpid()}'
    definition=Class(0,callback,0,0,instance,None,None,6,None,name)
    assert api(user,'RegisterClassW',W.WORD,C.POINTER(Class))(C.byref(definition))
    create=api(user,'CreateWindowExW',W.HWND,W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,C.c_int,C.c_int,C.c_int,C.c_int,W.HWND,W.HMENU,W.HINSTANCE,W.LPVOID)
    hwnd=create(0x80,name,'Lumi cross-process click receiver',0x80000000|0x10000000,*bounds,None,None,instance,None)
    assert hwnd
    state['hwnd']=int(hwnd);write()
    api(user,'ShowWindow',W.BOOL,W.HWND,C.c_int)(hwnd,5)
    api(user,'UpdateWindow',W.BOOL,W.HWND)(hwnd)
    get=api(user,'GetMessageW',W.BOOL,C.POINTER(W.MSG),W.HWND,W.UINT,W.UINT)
    translate=api(user,'TranslateMessage',W.BOOL,C.POINTER(W.MSG))
    dispatch=api(user,'DispatchMessageW',C.c_ssize_t,C.POINTER(W.MSG))
    msg=W.MSG()
    while get(C.byref(msg),None,0,0)>0:translate(C.byref(msg));dispatch(C.byref(msg))


def parent(args):
    from PySide6.QtCore import QPoint,Qt
    from PySide6.QtGui import QColor,QPainter,QPen
    from PySide6.QtTest import QSignalSpy,QTest
    from PySide6.QtWidgets import QApplication,QPushButton,QWidget
    from lumi_friends.behavior import Behavior
    from lumi_friends.data import default_settings
    from lumi_friends.pet import Pet
    app=QApplication([]);app.setQuitOnLastWindowClosed(False)
    assert app.platformName()=='windows','Requires actual Windows QPA, not offscreen'
    user=C.WinDLL('user32',use_last_error=True)
    rect_=api(user,'GetWindowRect',W.BOOL,W.HWND,C.POINTER(W.RECT))
    pos=api(user,'SetWindowPos',W.BOOL,W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT)
    foreground=api(user,'SetForegroundWindow',W.BOOL,W.HWND)
    move=api(user,'SetCursorPos',W.BOOL,C.c_int,C.c_int)
    mouse=api(user,'mouse_event',None,W.DWORD,W.DWORD,W.DWORD,W.DWORD,C.c_size_t)
    window_at=api(user,'WindowFromPoint',W.HWND,W.POINT)
    get_pid=api(user,'GetWindowThreadProcessId',W.DWORD,W.HWND,C.POINTER(W.DWORD))
    post=api(user,'PostMessageW',W.BOOL,W.HWND,W.UINT,W.WPARAM,W.LPARAM)
    show=api(user,'ShowWindow',W.BOOL,W.HWND,C.c_int)
    settings=default_settings();settings['paused']=True;settings['behavior']['automatic_walk']=False
    settings['window'].update(mode='always_on_top',click_through=False)
    behavior=Behavior('penguin',settings,lambda _:None);behavior.paused=True
    pet=Pet(behavior,settings)
    if args.disable_mask:pet.setMask=lambda region:None
    pet.set_mode();area=app.primaryScreen().availableGeometry()
    pet.move(area.center()-pet.rect().center());pet.set_visible_policy(True)
    pet.timer.stop();pet.update();QTest.qWait(200)
    if args.disable_mask:pet.clearMask()
    image=pet.rendered_image;dpr=pet.devicePixelRatioF()
    assert not image.isNull()
    def alpha(point):return image.pixelColor(round(point.x()*dpr),round(point.y()*dpr)).alpha()
    blanks=[QPoint(8,pet.height()//2),QPoint(pet.width()-9,pet.height()//2),QPoint(pet.width()//2,8)]
    assert all(alpha(p)==0 for p in blanks),[(p.x(),p.y(),alpha(p)) for p in blanks]
    opaque=next(QPoint(x,y) for y in range(20,pet.height()-20,3) for x in range(20,pet.width()-20,3)
                if alpha(QPoint(x,y))>=230 and pet.hit_body(QPoint(x,y)))
    bounds=W.RECT();rect_(int(pet.winId()),C.byref(bounds))
    receiver_bounds=[bounds.left-40,bounds.top-40,bounds.right-bounds.left+80,bounds.bottom-bounds.top+80]
    def global_point(local):
        rect_(int(pet.winId()),C.byref(bounds))
        return (bounds.left+round(local.x()*dpr),bounds.top+round(local.y()*dpr))
    def click(local):
        x,y=global_point(local);move(x,y);QTest.qWait(70)
        hwnd=window_at(W.POINT(x,y));pid=W.DWORD();get_pid(hwnd,C.byref(pid))
        mouse(2,0,0,0,0);mouse(4,0,0,0,0);QTest.qWait(QApplication.doubleClickInterval()+90)
        return {'point':[x,y],'window_at_point':int(hwnd or 0),'window_pid':pid.value}
    args.evidence.mkdir(parents=True,exist_ok=True)
    def screenshot(name):
        picture=app.primaryScreen().grabWindow(0).toImage()
        painter=QPainter(picture)
        for local,color in [(p,'#ef4444') for p in blanks]+[(opaque,'#10b981')]:
            x,y=global_point(local);painter.setPen(QPen(QColor(color),3));painter.drawEllipse(QPoint(x,y),7,7)
        painter.end();assert picture.save(str(args.evidence/name))
    result=dict(status='RUNNING',platform=sys.platform,qt_platform=app.platformName(),native_windows_validation=False,
                mask_disabled=args.disable_mask,expected_blank=args.expect_blank,dpr=dpr,source_process=os.getpid(),cases=[])
    child=None;receiver_handle=None;same=None
    with tempfile.TemporaryDirectory(prefix='Lumi-hit-test-') as temporary:
        state_path=Path(temporary)/'receiver.json'
        try:
            child=subprocess.Popen([sys.executable,'-X','utf8',str(Path(__file__).resolve()),'--receiver',str(state_path),'--bounds',json.dumps(receiver_bounds)])
            start=time.monotonic()
            while not state_path.exists():
                if child.poll() is not None or time.monotonic()-start>8:raise AssertionError('Receiver failed to start')
                QTest.qWait(30)
            def state():return json.loads(state_path.read_text(encoding='utf-8'))
            initial=state();receiver_handle=initial['hwnd'];result['receiver_process']=initial['pid']
            assert initial['pid']!=os.getpid()
            foreground(receiver_handle);QTest.qWait(80)
            pos(int(pet.winId()),C.c_void_p(-1),0,0,0,0,0x1|0x2|0x10|0x40)
            QTest.qWait(100);screenshot('cross-process-targets.png')
            for index,point in enumerate(blanks):
                previous=state()['clicks'];fact=click(point);delta=state()['clicks']-previous
                expected=0 if args.expect_blank=='blocked' else 1
                fact.update(name=f'transparent-{index}',alpha=alpha(point),receiver_delta=delta,expected=expected)
                result['cases'].append(fact);assert delta==expected,fact
            previous=state()['clicks'];spy=QSignalSpy(pet.interaction);fact=click(opaque)
            fact.update(name='opaque-body',alpha=alpha(opaque),receiver_delta=state()['clicks']-previous,pet_interactions=spy.count())
            result['cases'].append(fact);assert fact['receiver_delta']==0 and spy.count()==1,fact
            settings['window']['click_through']=True;pet.set_mode();QTest.qWait(120)
            previous=state()['clicks'];fact=click(opaque);fact.update(name='global-click-through',receiver_delta=state()['clicks']-previous)
            result['cases'].append(fact);assert fact['receiver_delta']==1,fact
            settings['window']['click_through']=False;pet.set_mode();pet.update();QTest.qWait(120)
            show(receiver_handle,0)
            same=QWidget(None,Qt.WindowType.Window|Qt.WindowType.FramelessWindowHint)
            same.setGeometry(pet.geometry().adjusted(-40,-40,40,40))
            button=QPushButton('本进程真实后方按钮',same);button.setGeometry(same.rect())
            count=[];button.clicked.connect(lambda:count.append(True));same.show();same.raise_();same.activateWindow()
            pos(int(pet.winId()),C.c_void_p(-1),0,0,0,0,0x1|0x2|0x10|0x40);QTest.qWait(120)
            screenshot('same-process-button-targets.png')
            fact=click(blanks[0]);fact.update(name='same-process-button',button_clicks=len(count),expected=0 if args.expect_blank=='blocked' else 1)
            result['cases'].append(fact);assert len(count)==fact['expected'],fact
            result['status']='PASS'
        finally:
            if result['status']!='PASS':result['status']='FAIL'
            if same:same.close()
            pet.hide();pet.deleteLater();QTest.qWait(30)
            if receiver_handle:post(receiver_handle,0x0010,0,0)
            if child:
                try:child.wait(timeout=3)
                except subprocess.TimeoutExpired:child.terminate();child.wait(timeout=3)
            (args.evidence/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--receiver',type=Path);parser.add_argument('--bounds')
    parser.add_argument('--evidence',type=Path,default=Path('reports/v1.1.1/pet-cross-process-hit'))
    parser.add_argument('--disable-mask',action='store_true');parser.add_argument('--expect-blank',choices=('pass','blocked'),default='pass')
    args=parser.parse_args()
    if os.name!='nt':raise SystemExit('Windows Python required')
    if args.receiver:receiver(args.receiver,json.loads(args.bounds))
    else:parent(args)
if __name__=='__main__':main()
