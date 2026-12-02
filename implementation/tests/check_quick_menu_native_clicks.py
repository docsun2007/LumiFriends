"""Native Win32 clicks on every ring button, including scaled HWND hit tests.

Run with QT_SCALE_FACTOR=1/1.25/1.5/2 under Windows Qt. --legacy is a
mechanism control reproducing the old screen-pixel/DIP conversion.
"""
import argparse,ctypes,json,tempfile,os
from ctypes import wintypes as w
from pathlib import Path
import sys
sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parents[1]/"src")]
from PySide6.QtCore import QPoint
from PySide6.QtTest import QSignalSpy,QTest
from PySide6.QtWidgets import QApplication,QWidget
from check_companion_flow import controller,body_point
from lumi_friends.quick_menu import QuickMenu
p=argparse.ArgumentParser();p.add_argument('--scale',default='1');p.add_argument('--legacy',action='store_true');p.add_argument('--out',type=Path,required=True);args=p.parse_args();os.environ["QT_SCALE_FACTOR"]=args.scale
u=ctypes.WinDLL('user32');u.GetClientRect.argtypes=[w.HWND,ctypes.POINTER(w.RECT)];u.ClientToScreen.argtypes=[w.HWND,ctypes.POINTER(w.POINT)]
if args.legacy:
 def legacy(self,event_type,message):
  msg=w.MSG.from_address(int(message))
  if msg.message==0x84:
   point=QPoint(ctypes.c_short(msg.lParam&0xffff).value,ctypes.c_short((msg.lParam>>16)&0xffff).value)
   if not self.mask().contains(self.mapFromGlobal(point)):return True,-1
  return QWidget.nativeEvent(self,event_type,message)
 QuickMenu.nativeEvent=legacy
app=QApplication([]);app.setQuitOnLastWindowClosed(False);results=[]
with tempfile.TemporaryDirectory(prefix='Lumi-native-buttons-') as root:
 c=controller(app,Path(root));c.pet.move(250,170)
 try:
  for index in range(6):
   if c.chat_window:c.chat_window.hide()
   c.center.hide();c.quick_menu.close_notes()
   for dialog in c.tool_dialogs.values():dialog.hide()
   c.quick_menu.hide();c.pet.pressed=None;c.behavior.action=None;c.pet.update();QTest.qWait(100)
   point=c.pet.mapToGlobal(body_point(c.pet));c.quick_menu.poll(100,point);c.quick_menu.poll(100.5,point);QTest.qWait(50)
   menu=c.quick_menu;assert menu.isVisible();button=menu.buttons[index];spy=QSignalSpy(button.clicked)
   bounds=w.RECT();assert u.GetClientRect(int(menu.winId()),ctypes.byref(bounds))
   center=button.geometry().center();native=w.POINT(round(center.x()*bounds.right/menu.width()),round(center.y()*bounds.bottom/menu.height()))
   assert u.ClientToScreen(int(menu.winId()),ctypes.byref(native));u.SetCursorPos(native.x,native.y);QTest.qWait(100)
   u.mouse_event(2,0,0,0,0);QTest.qWait(60);u.mouse_event(4,0,0,0,0);QTest.qWait(200)
   targets=[bool(c.chat_window and c.chat_window.isVisible()),c.center.isVisible(),c.center.isVisible(),bool(c.quick_menu._notes),any(d.isVisible() for d in c.tool_dialogs.values()),c.center.isVisible()]
   results.append({'index':index,'label':button.text(),'clicked':spy.count(),'opened':targets[index]})
 finally:c.shutdown()
args.out.parent.mkdir(parents=True,exist_ok=True)
record={'legacy_control':args.legacy,'dpr':app.primaryScreen().devicePixelRatio(),'backend':app.platformName(),'buttons':results,'native_windows_validation':False}
args.out.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(record,ensure_ascii=False),flush=True)
assert all(r['clicked']==1 and r['opened'] for r in results),results
