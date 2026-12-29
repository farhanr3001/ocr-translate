"""Watch areas that translate only while one chosen app is what they show."""
import ctypes as C
from ctypes import wintypes as W
import ntpath
import os
import re
import time
from .app_catalog import clean_apps, executable_for_window, path_key
from .windows import user32

user32.FindWindowExW.argtypes = [W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR]
user32.FindWindowExW.restype = W.HWND
version = C.WinDLL('version')
version.GetFileVersionInfoSizeW.argtypes = [W.LPCWSTR, C.POINTER(W.DWORD)]
version.GetFileVersionInfoW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p]
version.VerQueryValueW.argtypes = [C.c_void_p, W.LPCWSTR, C.POINTER(C.c_void_p), C.POINTER(W.UINT)]

FRAME = 'applicationframehost.exe'  # Draws the window frame of Store apps.
SHELL = {'shellexperiencehost.exe', 'startmenuexperiencehost.exe', 'searchhost.exe', 'textinputhost.exe',
         'lockapp.exe'}
# What an engine or runtime calls itself says nothing about the game it runs.
GENERIC = re.compile(r'java|openjdk|electron|unity|bootstrap|unreal|nw\.?js|python|chromium embedded|\.exe$', re.I)


def app_key(path):
    """An app's identity. Many apps move to a folder named after each new version."""
    return re.sub(r'\d+(?:\.\d+)+', '#', path_key(path))


def clean_app(app):
    """A saved choice as {'name', 'path'}, or {} for all apps."""
    return (clean_apps([app]) or [{}])[0]


def app_path(hwnd):
    path = executable_for_window(hwnd)
    if ntpath.basename(path).casefold() == FRAME:
        inside = user32.FindWindowExW(hwnd, None, 'Windows.UI.Core.CoreWindow', None)
        path = executable_for_window(inside) if inside else ''
    return path


def app_name(path, title=''):
    """The name an app gives itself, or its window's title."""
    name = ''
    size = version.GetFileVersionInfoSizeW(path, None)
    if size:
        data, value, length = C.create_string_buffer(size), C.c_void_p(), W.UINT()
        if version.GetFileVersionInfoW(path, 0, size, data) and version.VerQueryValueW(
                data, r'\VarFileInfo\Translation', C.byref(value), C.byref(length)) and length.value >= 4:
            language, page = C.cast(value, C.POINTER(W.WORD))[:2]
            if version.VerQueryValueW(data, rf'\StringFileInfo\{language:04x}{page:04x}\FileDescription',
                                      C.byref(value), C.byref(length)) and length.value:
                name = C.wstring_at(value).strip()
    if name and not GENERIC.search(name):
        return name
    stem, title = ntpath.splitext(ntpath.basename(path))[0], title.strip()
    last = re.split(r' [-–—] ', title)[-1]
    if re.sub(r'\W', '', stem).casefold() in re.sub(r'\W', '', last).casefold():
        return last  # "Shopping list - Notepad"
    return title or name or stem


def choosable_apps():
    """Every app with an open window, minimized ones too, once each."""
    dwm = C.windll.dwmapi
    found, seen = [], set()
    callback_type = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

    def visit(hwnd, _unused):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindowLongW(hwnd, -20) & 0x80:  # Tool window.
            return True
        pid, hidden = W.DWORD(), W.DWORD()
        user32.GetWindowThreadProcessId(hwnd, C.byref(pid))
        dwm.DwmGetWindowAttribute(W.HWND(hwnd), 14, C.byref(hidden), 4)
        title, kind = C.create_unicode_buffer(512), C.create_unicode_buffer(128)
        user32.GetWindowTextW(hwnd, title, 512)
        user32.GetClassNameW(hwnd, kind, 128)
        if pid.value == os.getpid() or hidden.value or not title.value.strip() or kind.value in {'Progman', 'WorkerW'}:
            return True
        path = app_path(hwnd)
        if not path or ntpath.basename(path).casefold() in SHELL or app_key(path) in seen:
            return True
        seen.add(app_key(path))
        store = kind.value == 'ApplicationFrameWindow'
        found.append({'name': title.value.strip() if store else app_name(path, title.value), 'path': path})
        return True

    callback = callback_type(visit)
    user32.EnumWindows.argtypes = [callback_type, W.LPARAM]
    user32.EnumWindows(callback, 0)
    return clean_apps(found)


def window_at(x, y):
    """The top-level window seen at a point; clicks pass through our overlays."""
    return user32.GetAncestor(user32.WindowFromPoint(W.POINT(x, y)), 2)


class AppScope:
    def __init__(self, settings, at=window_at, resolver=app_path):
        self.settings, self.at, self.resolver = settings, at, resolver
        self.paths = {}
        self.last = {}

    def _key(self, hwnd):
        """The app of a window; None for one of our own."""
        pid = W.DWORD()
        user32.GetWindowThreadProcessId(hwnd, C.byref(pid))
        if pid.value == os.getpid():
            return None
        known = self.paths.get((hwnd, pid.value))
        if known is None or not known[1] and time.monotonic() - known[0] > 2:
            if len(self.paths) >= 128:
                self.paths.clear()
            path = self.resolver(hwnd)
            known = self.paths[hwnd, pid.value] = time.monotonic(), app_key(path) if path else ''
        return known[1]

    def showing(self, area):
        """Whether the chosen app is what most of this area shows. Focus does not matter."""
        app = self.settings.watch_only_app
        if not app:
            return True
        now = time.monotonic()
        if area in self.last and now - self.last[area][0] < .03:
            return self.last[area][1]
        chosen, mine, others = app_key(app['path']), 0, 0
        for row in (1, 3, 5):
            for column in (1, 3, 5):
                hwnd = self.at(area.x + area.w * column // 6, area.y + area.h * row // 6)
                key = self._key(hwnd) if hwnd else ''
                if key == chosen:
                    mine += 1
                elif key is not None:
                    others += 1
        # Under our own window nothing is known: it stays as it was.
        seen = mine > others if mine or others else self.last.get(area, (0, False))[1]
        self.last[area] = now, seen
        return seen

    def reset(self):
        self.last.clear()
