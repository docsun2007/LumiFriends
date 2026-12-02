"""Read-only activity inspection and user-scoped Windows integration."""
import ctypes as C
from ctypes import wintypes as W
from dataclasses import dataclass
import os
import subprocess
import sys

from PySide6.QtCore import QAbstractNativeEventFilter, Qt
from PySide6.QtGui import QKeySequence

WINDOWS = os.name == 'nt'
HOTKEY_ID = 401
if WINDOWS:
    import winreg
    USER = C.WinDLL('user32', use_last_error=True)
    KERNEL = C.WinDLL('kernel32', use_last_error=True)
    DWM = C.WinDLL('dwmapi')
    CRYPT = C.WinDLL('crypt32', use_last_error=True)


def signature(dll, key, result, *arguments):
    fn = getattr(dll, key)
    fn.restype = result
    fn.argtypes = arguments
    return fn


@dataclass(frozen=True)
class Foreground:
    desktop: bool | None = None
    fullscreen: bool = False
    maximized: bool = False
    image: str = ''
    locked: bool = False


class MonitorInfo(C.Structure):
    _fields_ = [('cbSize', W.DWORD), ('rcMonitor', W.RECT), ('rcWork', W.RECT), ('flags', W.DWORD)]


class LastInput(C.Structure):
    _fields_ = [('cbSize', W.UINT), ('dwTime', W.DWORD)]


class Blob(C.Structure):
    _fields_ = [('size', W.DWORD), ('data', C.POINTER(C.c_ubyte))]


if WINDOWS:
    get_foreground = signature(USER, 'GetForegroundWindow', W.HWND)
    get_shell = signature(USER, 'GetShellWindow', W.HWND)
    is_visible = signature(USER, 'IsWindowVisible', W.BOOL, W.HWND)
    is_iconic = signature(USER, 'IsIconic', W.BOOL, W.HWND)
    is_zoomed = signature(USER, 'IsZoomed', W.BOOL, W.HWND)
    get_class = signature(USER, 'GetClassNameW', C.c_int, W.HWND, W.LPWSTR, C.c_int)
    get_pid = signature(USER, 'GetWindowThreadProcessId', W.DWORD, W.HWND, C.POINTER(W.DWORD))
    get_rect = signature(USER, 'GetWindowRect', W.BOOL, W.HWND, C.POINTER(W.RECT))
    monitor_from_window = signature(USER, 'MonitorFromWindow', W.HANDLE, W.HWND, W.DWORD)
    monitor_info = signature(USER, 'GetMonitorInfoW', W.BOOL, W.HANDLE, C.POINTER(MonitorInfo))
    dwm_rect = signature(DWM, 'DwmGetWindowAttribute', C.c_long, W.HWND, W.DWORD, W.LPVOID, W.DWORD)
    get_last_input = signature(USER, 'GetLastInputInfo', W.BOOL, C.POINTER(LastInput))
    tick_count = signature(KERNEL, 'GetTickCount', W.DWORD)
    register_hotkey = signature(USER, 'RegisterHotKey', W.BOOL, W.HWND, C.c_int, W.UINT, W.UINT)
    unregister_hotkey = signature(USER, 'UnregisterHotKey', W.BOOL, W.HWND, C.c_int)
    create_mutex = signature(KERNEL,'CreateMutexW',W.HANDLE,W.LPVOID,W.BOOL,W.LPCWSTR)
    close_handle = signature(KERNEL,'CloseHandle',W.BOOL,W.HANDLE)
    register_message = signature(USER, 'RegisterWindowMessageW', W.UINT, W.LPCWSTR)
    release = signature(KERNEL, 'LocalFree', W.HLOCAL, W.HLOCAL)
    protect = signature(CRYPT, 'CryptProtectData', W.BOOL, C.POINTER(Blob), W.LPCWSTR,
                        C.POINTER(Blob), W.LPVOID, W.LPVOID, W.DWORD, C.POINTER(Blob))
    unprotect = signature(CRYPT, 'CryptUnprotectData', W.BOOL, C.POINTER(Blob), W.LPVOID,
                          C.POINTER(Blob), W.LPVOID, W.LPVOID, W.DWORD, C.POINTER(Blob))
    WTS = C.WinDLL('wtsapi32', use_last_error=True)
    notify_session = signature(WTS, 'WTSRegisterSessionNotification', W.BOOL, W.HWND, W.DWORD)
    unnotify_session = signature(WTS, 'WTSUnRegisterSessionNotification', W.BOOL, W.HWND)


class InstallerGuard:
    def __init__(self):
        self.handle = create_mutex(None,False,r'Local\LumiFriendsInstallerGuard') if WINDOWS else None

    def close(self):
        if self.handle:
            close_handle(self.handle)
            self.handle = None


def idle_seconds():
    if WINDOWS:
        info = LastInput(C.sizeof(LastInput))
        if get_last_input(C.byref(info)):
            return ((tick_count() - info.dwTime) & 0xFFFFFFFF) / 1000
    return None


def foreground(pet_handle, identify_image=False):
    if not WINDOWS:
        return Foreground()
    hwnd = get_foreground()
    if not hwnd:
        return Foreground()
    label = C.create_unicode_buffer(130)
    get_class(hwnd, label, len(label))
    if hwnd == get_shell() or label.value in (
            'Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd'):
        return Foreground(desktop=True)
    pid = W.DWORD()
    get_pid(hwnd, C.byref(pid))
    if pid.value == os.getpid():
        return Foreground()
    if not is_visible(hwnd) or is_iconic(hwnd):
        return Foreground()
    same_monitor = monitor_from_window(hwnd, 2) == monitor_from_window(pet_handle, 2)
    if not same_monitor:
        return Foreground(desktop=False)
    info = MonitorInfo(C.sizeof(MonitorInfo))
    if not monitor_info(monitor_from_window(hwnd, 2), C.byref(info)):
        return Foreground(desktop=False)
    rect = W.RECT()
    if dwm_rect(hwnd, 9, C.byref(rect), C.sizeof(rect)) and not get_rect(hwnd, C.byref(rect)):
        return Foreground(desktop=False)
    area = info.rcMonitor
    covers = (rect.left <= area.left + 2 and rect.top <= area.top + 2
              and rect.right >= area.right - 2 and rect.bottom >= area.bottom - 2)
    zoomed = bool(is_zoomed(hwnd))
    image = ''
    if identify_image and (covers or zoomed):
        import psutil
        try:
            image = psutil.Process(pid.value).name().lower()
        except (psutil.Error, OSError):
            pass
    return Foreground(desktop=False, fullscreen=covers and not zoomed, maximized=zoomed, image=image)


def launch_command():
    if getattr(sys, 'frozen', False):
        return [sys.executable]
    from pathlib import Path
    return [sys.executable, str(Path(__file__).resolve().parents[1] / 'launch_lumi.py')]


def set_autostart(enabled):
    if not WINDOWS:
        raise OSError('开机启动需要 Windows')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
        if enabled:
            winreg.SetValueEx(key, 'LumiFriends', 0, winreg.REG_SZ,
                              subprocess.list2cmdline(launch_command() + ['--background']))
        else:
            try:
                winreg.DeleteValue(key, 'LumiFriends')
            except FileNotFoundError:
                pass


def autostart_status():
    if not WINDOWS:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
            value, _ = winreg.QueryValueEx(key, 'LumiFriends')
            return bool(value)
    except FileNotFoundError:
        return False


def dpapi(data, encrypt):
    if not WINDOWS:
        raise OSError('安全保存密钥需要 Windows。当前可在会话内使用密钥。')
    raw = (C.c_ubyte * len(data)).from_buffer_copy(data)
    incoming, out = Blob(len(data), raw), Blob()
    result = (protect(C.byref(incoming), 'Lumi & Friends', None, None, None, 1, C.byref(out))
              if encrypt else unprotect(C.byref(incoming), None, None, None, None, 1, C.byref(out)))
    if not result:
        raise OSError('Windows 当前用户凭据保护失败')
    try:
        return C.string_at(out.data, out.size)
    finally:
        C.memset(out.data, 0, out.size)
        release(C.cast(out.data, W.HLOCAL))


class Credential:
    def __init__(self, directory):
        self.file = directory / 'ai.dpapi'
        self.session = ''
        if self.file.exists():
            try:
                self.session = dpapi(self.file.read_bytes(), False).decode()
            except (OSError, UnicodeError):
                pass

    def set(self, value, persistent):
        if persistent:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            temp = self.file.with_suffix('.tmp')
            try:
                temp.write_bytes(dpapi(value.encode(), True))
                temp.replace(self.file)
            finally:
                temp.unlink(missing_ok=True)
        else:
            # Session-only replacement must not resurrect an older persisted key
            # on the next launch, including a different AI profile's credential.
            self.file.unlink(missing_ok=True)
        self.session = value

    def delete(self):
        self.file.unlink(missing_ok=True)
        self.session = ''


class NativeEvents(QAbstractNativeEventFilter):
    def __init__(self, restore, taskbar, lock, suspend):
        super().__init__()
        self.restore, self.taskbar, self.lock, self.suspend = restore, taskbar, lock, suspend
        self.shell_message = register_message('TaskbarCreated') if WINDOWS else -1
        self.hotkey = False
        self.handle = None

    def attach(self, handle):
        self.handle = handle
        if WINDOWS:
            notify_session(handle, 0)

    def set_hotkey(self, shortcut):
        if not WINDOWS:
            return False
        key = QKeySequence.fromString(shortcut, QKeySequence.SequenceFormat.PortableText)
        if key.count() != 1 or key.isEmpty():
            return False
        combination = key[0]
        letter = combination.key().value
        if not (0x30 <= letter <= 0x39 or 0x41 <= letter <= 0x5A):
            return False
        mods = combination.keyboardModifiers()
        mask = 0
        for flag, bit in ((Qt.KeyboardModifier.AltModifier, 1), (Qt.KeyboardModifier.ControlModifier, 2),
                          (Qt.KeyboardModifier.ShiftModifier, 4), (Qt.KeyboardModifier.MetaModifier, 8)):
            if mods & flag:
                mask |= bit
        if not mask & 0xB:
            return False
        if self.hotkey:
            unregister_hotkey(None, HOTKEY_ID)
        self.hotkey = bool(register_hotkey(None, HOTKEY_ID, mask | 0x4000, letter))
        return self.hotkey

    def close(self):
        if WINDOWS and self.hotkey:
            unregister_hotkey(None, HOTKEY_ID)
            self.hotkey = False
        if WINDOWS and self.handle:
            unnotify_session(self.handle)

    def nativeEventFilter(self, event_type, message):
        if not WINDOWS:
            return False, 0
        msg = W.MSG.from_address(int(message))
        if msg.message == 0x312 and msg.wParam == HOTKEY_ID:
            self.restore()
            return True, 0
        if msg.message == self.shell_message:
            self.taskbar()
        if msg.message == 0x02B1 and msg.wParam in (7, 8):
            self.lock(msg.wParam == 7)
        if msg.message == 0x0218 and msg.wParam in (4, 7, 18):
            self.suspend(msg.wParam == 4)
        return False, 0
