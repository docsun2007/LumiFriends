"""Boundary contracts with injected native adapters; no native Windows claim."""
import ctypes as C
from ctypes import wintypes as W
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from lumi_friends import windows


class RuntimeContracts(unittest.TestCase):
    def test_autostart_is_user_scoped_quoted_and_removes_only_owned_value(self):
        key=Mock();registry=SimpleNamespace(HKEY_CURRENT_USER='HKCU',REG_SZ=1,
            CreateKey=Mock(),SetValueEx=Mock(),DeleteValue=Mock())
        registry.CreateKey.return_value.__enter__=Mock(return_value=key)
        registry.CreateKey.return_value.__exit__=Mock(return_value=False)
        with patch.object(windows,'WINDOWS',True),patch.object(windows,'winreg',registry,create=True),\
             patch.object(windows,'launch_command',return_value=[r'C:\中文 用户\Lumi Friends\LumiFriends.exe']):
            windows.set_autostart(True)
            registry.CreateKey.assert_called_with('HKCU',r'Software\Microsoft\Windows\CurrentVersion\Run')
            registry.SetValueEx.assert_called_once_with(key,'LumiFriends',0,1,
                '"C:\\中文 用户\\Lumi Friends\\LumiFriends.exe" --background')
            windows.set_autostart(False)
            registry.DeleteValue.assert_called_once_with(key,'LumiFriends')
            registry.DeleteValue.side_effect=FileNotFoundError
            windows.set_autostart(False) # repeat disabling is idempotent

    def test_foreground_distinguishes_shell_own_process_maximized_and_other_monitor(self):
        state={'class':'FixtureApp','pid':os.getpid()+1,'maximized':False,'monitor':1,
               'rect':(0,0,1920,1080)}
        def get_class(handle,buf,length):buf.value=state['class'];return len(buf.value)
        def get_pid(handle,pointer):C.cast(pointer,C.POINTER(W.DWORD)).contents.value=state['pid'];return 1
        def monitor_info(handle,pointer):
            value=C.cast(pointer,C.POINTER(windows.MonitorInfo)).contents
            value.rcMonitor=W.RECT(0,0,1920,1080);value.rcWork=W.RECT(0,0,1920,1040)
            return True
        def rect(handle,attribute,pointer,length):
            value=C.cast(pointer,C.POINTER(W.RECT)).contents
            value.left,value.top,value.right,value.bottom=state['rect'];return 0
        values=dict(WINDOWS=True,get_foreground=Mock(return_value=1),get_shell=Mock(return_value=2),
            get_class=get_class,get_pid=get_pid,is_visible=Mock(return_value=True),
            is_iconic=Mock(return_value=False),is_zoomed=lambda h:state['maximized'],
            monitor_from_window=lambda h,flags:1 if h==99 else state['monitor'],
            monitor_info=monitor_info,dwm_rect=rect,get_rect=Mock(return_value=False))
        with patch.multiple(windows,create=True,**values):
            info=windows.foreground(99);self.assertTrue(info.fullscreen);self.assertFalse(info.maximized)
            state['maximized']=True
            info=windows.foreground(99);self.assertFalse(info.fullscreen);self.assertTrue(info.maximized)
            state['class']='Shell_TrayWnd';self.assertTrue(windows.foreground(99).desktop)
            state['class']='FixtureApp';state['pid']=os.getpid()
            self.assertIsNone(windows.foreground(99).desktop)
            state['pid']+=1;state['monitor']=3
            info=windows.foreground(99);self.assertFalse(info.fullscreen);self.assertFalse(info.desktop)
            state['monitor']=1;state['maximized']=False;state['rect']=(0,0,1910,1040)
            self.assertFalse(windows.foreground(99).fullscreen)

if __name__=='__main__':unittest.main()
