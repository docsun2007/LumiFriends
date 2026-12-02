"""Verify visible window state of a running packaged build from a Windows shell."""
import argparse
import ctypes
from ctypes import wintypes as w
import json
import time

user32 = ctypes.WinDLL('user32', use_last_error=True)


def api(name, result, *arguments):
    function = getattr(user32, name)
    function.restype, function.argtypes = result, arguments
    return function


find = api('FindWindowW', w.HWND, w.LPCWSTR, w.LPCWSTR)
visible = api('IsWindowVisible', w.BOOL, w.HWND)
post = api('PostMessageW', w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
position = api('GetWindowRect', w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
text = api('GetWindowTextW', ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
callback = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
enumerate_windows = api('EnumWindows', w.BOOL, callback, w.LPARAM)
process = api('GetWindowThreadProcessId', w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))


def state(title):
    if isinstance(title, tuple):
        window = next((handle for candidate in title if (handle := find(None,candidate))), None)
    else:
        window = find(None,title)
    if title == 'Lumi & Friends':
        candidates = []
        @callback
        def choose(hwnd,data):
            name = ctypes.create_unicode_buffer(120)
            if text(hwnd,name,len(name)) and name.value == title:
                bounds = w.RECT()
                position(hwnd,ctypes.byref(bounds))
                width,height = bounds.right-bounds.left,bounds.bottom-bounds.top
                if height >= 150 and .68 < width/height < 1.2:
                    candidates.append(hwnd)
            return True
        enumerate_windows(choose,0)
        window = candidates[0] if candidates else None
    if not window:
        return None
    bounds, pid = w.RECT(), w.DWORD()
    position(window, ctypes.byref(bounds))
    process(window, ctypes.byref(pid))
    return dict(hwnd=window, pid=pid.value, visible=bool(visible(window)),
                bounds=[bounds.left,bounds.top,bounds.right,bounds.bottom])


def main():
    arguments = argparse.ArgumentParser()
    arguments.add_argument('--close', choices=('center','pet','chat'))
    arguments.add_argument('--pet-visible', choices=('yes','no'))
    arguments.add_argument('--center-visible', choices=('yes','no'))
    arguments.add_argument('--chat-visible', choices=('yes','no'))
    arguments.add_argument('--expect-exited',action='store_true')
    args = arguments.parse_args()
    roles = dict(center='Lumi & Friends · 控制中心',pet='Lumi & Friends',tray='QTrayIconMessageWindow',
                 chat=('Lumi & Friends · 对话','Nori 小企鹅 · 对话','Milo 小水獭 · 对话',
                       'Sora 小龙 · 对话','Lumi 北极狐 · 对话'))
    initial = {role:state(title) for role,title in roles.items()}
    if args.close:
        handle = initial[args.close]
        assert handle and handle['visible'], initial
        assert post(handle['hwnd'],0x0010,0,0)
        time.sleep(.45)
    result = {role:state(title) for role,title in roles.items()}
    if args.expect_exited:
        deadline = time.monotonic() + 5
        while any(result.values()) and time.monotonic() < deadline:
            time.sleep(.1)
            result = {role:state(title) for role,title in roles.items()}
    for role,expect in (('pet',args.pet_visible),('center',args.center_visible),('chat',args.chat_visible)):
        if expect:
            assert bool(result[role] and result[role]['visible']) == (expect == 'yes'), result
    if args.expect_exited:
        assert not any(result.values()), result
    elif args.close:
        assert not result[args.close]['visible'] and result['pet'] and result['tray'], result
    print(json.dumps(result,ensure_ascii=True))


if __name__ == '__main__':
    main()
