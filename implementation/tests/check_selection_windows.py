"""Manual native capture probe: ``python tests/check_selection_windows.py``.

Run in an isolated Windows desktop or Wine desktop with classic Notepad installed
and Ctrl+Alt+T free. The test foregrounds its own Notepad fixture, sends the actual
hotkey, verifies selected text and rich clipboard restoration, then closes it.
It performs no AI/network requests. Windows 11's modern tabbed Notepad may lack
the classic Edit control and is not covered by this probe. Close LumiFriends
first, because its registered Ctrl+Alt+T would conflict with this test instance.
"""
import ctypes as C
from ctypes import wintypes as W
import json, os, subprocess, sys, tempfile
from pathlib import Path
from uuid import uuid4
if os.name != 'nt':
    raise SystemExit('This manual probe requires Windows Python (native or Wine).')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PySide6.QtCore import QTimer, QMimeData
from PySide6.QtWidgets import QApplication, QWidget
from lumi_friends.selection import SelectionCapture, snapshot_mime, mime_from_snapshot
app = QApplication([])
user = C.WinDLL('user32', use_last_error=True)
for name, restype, args in (
    ('FindWindowW', W.HWND, [W.LPCWSTR,W.LPCWSTR]),
    ('FindWindowExW', W.HWND, [W.HWND,W.HWND,W.LPCWSTR,W.LPCWSTR]),
    ('SetForegroundWindow', W.BOOL, [W.HWND]),
    ('GetForegroundWindow', W.HWND, []),
    ('ShowWindow', W.BOOL, [W.HWND,C.c_int]),
    ('SendMessageW', C.c_ssize_t, [W.HWND,W.UINT,W.WPARAM,W.LPARAM]),
    ('PostMessageW', W.BOOL, [W.HWND,W.UINT,W.WPARAM,W.LPARAM]),
    ('keybd_event', None, [W.BYTE,W.BYTE,W.DWORD,C.c_size_t]),
):
    f=getattr(user,name); f.restype=restype; f.argtypes=args
fixture = f'LumiSelectionNativeProbe-{uuid4().hex[:8]}.txt'
path=Path(tempfile.gettempdir())/fixture
selected='Lumi native selection fixture.\r\nOnly the explicitly selected text.'
path.write_text(selected,encoding='utf-8')
original=snapshot_mime(app.clipboard().mimeData())
prior=QMimeData();prior.setText('PREVIOUS CLIPBOARD FIXTURE');prior.setHtml('<b>PREVIOUS CLIPBOARD FIXTURE</b>')
prior.setData('application/x-selection-test',b'original-rich-format')
app.clipboard().setMimeData(prior)
state={'platform':sys.platform,'qt_platform':app.platformName(),'native_windows_validation':False,
       'fixture_app':'classic Notepad','registered':False,'foreground':False,'callback':False,
       'selected_matches':False,'restored_text':False,'restored_html':False,'restored_custom':False}
window=QWidget()
notepad=None
finished=False

def done(text=None):
    global finished
    if finished:return
    finished=True
    if text is not None:
        state['callback']=True
        state['selected_matches']=text.replace('\r\n','\n')==selected.replace('\r\n','\n')
    mime=app.clipboard().mimeData()
    state['restored_text']=mime.text()=='PREVIOUS CLIPBOARD FIXTURE'
    state['restored_html']='PREVIOUS CLIPBOARD FIXTURE' in mime.html()
    state['restored_custom']=bytes(mime.data('application/x-selection-test'))==b'original-rich-format'
    state['status']=capture.status
    capture.close()
    # Avoid replacing a clipboard changed independently while the probe ran.
    if all(state[key] for key in ('restored_text','restored_html','restored_custom')):
        app.clipboard().setMimeData(mime_from_snapshot(original))
    if notepad:user.PostMessageW(notepad,0x0010,0,0)
    print(json.dumps(state,ensure_ascii=True),flush=True)
    QTimer.singleShot(100,app.quit)

capture=SelectionCapture(done)
state['registered']=capture.attach(int(window.winId()))
proc=subprocess.Popen(['notepad.exe',str(path)])
attempts=0

def prepare():
    global attempts,notepad
    attempts+=1
    notepad=user.FindWindowW('Notepad',fixture+' - Notepad')
    if not notepad:
        notepad=user.FindWindowW('Notepad',str(path)+' - Notepad')
    if not notepad:
        if attempts<30:QTimer.singleShot(100,prepare)
        else:done()
        return
    edit=user.FindWindowExW(notepad,None,'Edit',None)
    state['edit_found']=bool(edit)
    if not edit:
        done()
        return
    user.SendMessageW(edit,0x00B1,0,-1)
    user.ShowWindow(notepad,5)
    user.SetForegroundWindow(notepad)
    QTimer.singleShot(150,trigger)

def trigger():
    state['foreground']=user.GetForegroundWindow()==notepad
    if not state['registered'] or not state['foreground']:
        done()
        return
    for key,flags in ((0x11,0),(0x12,0),(ord('T'),0),(ord('T'),2),(0x12,2),(0x11,2)):
        user.keybd_event(key,0,flags,0)

QTimer.singleShot(300,prepare)
QTimer.singleShot(8000,done)
app.exec()
try:path.unlink()
except OSError:pass
sys.exit(0 if all(state.get(k) for k in ('registered','foreground','callback','selected_matches','restored_text','restored_html','restored_custom')) else 1)
