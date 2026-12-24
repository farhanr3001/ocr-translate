"""Which ways of hiding an overlay from capture does this Windows build accept?

Every row uses a fresh window. `capture` is the share of backdrop pixels our own
GDI capture sees covered: it must be >0 for the control (really on screen) and
0 once excluded. Raw Win32 rows separate Windows' behaviour from Qt's.
"""
import ctypes as C
from ctypes import wintypes as W
import os
import sys
import time

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

import arabic_lens.overlay as ov
from arabic_lens.config import Settings
from arabic_lens.models import Rect, Translation
from arabic_lens.windows import CaptureService, exclude_capture, user32

LAYERED, CLICK, TOOL, NOACT, TOP = 0x80000, 0x20, 0x80, 0x8000000, 0x8
user32.CreateWindowExW.restype = W.HWND
user32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD] + [C.c_int] * 4 + [W.HWND, W.HANDLE, W.HANDLE, C.c_void_p]
user32.SetLayeredWindowAttributes.argtypes = [W.HWND, W.DWORD, C.c_ubyte, W.DWORD]
user32.DestroyWindow.argtypes = [W.HWND]
GREEN = np.array([0x5a, 0x8f, 0x3c])


def affinity(hwnd, value=0x11):
    C.set_last_error(0)
    ok = bool(user32.SetWindowDisplayAffinity(hwnd, value))
    return ok, 0 if ok else C.get_last_error()


def reveal(hwnd):
    """Undo exclusion. Older builds refuse that on a layered window as well."""
    direct = affinity(hwnd, 0)
    if direct[0]:
        return 'direct'
    style = user32.GetWindowLongW(hwnd, -20)
    user32.SetWindowLongW(hwnd, -20, style & ~LAYERED)
    aside = affinity(hwnd, 0)
    user32.SetWindowLongW(hwnd, -20, style)
    return f'direct err{direct[1]}, layered aside {aside}'


def raw(ex, attributes=False, later=0):
    hwnd = user32.CreateWindowExW(ex | TOOL | NOACT | TOP, 'STATIC', '', 0x80000000, 50, 50, 80, 40, None, None, None, None)
    if attributes:
        user32.SetLayeredWindowAttributes(hwnd, 0, 255, 2)
    ok, error = affinity(hwnd)
    if later:
        user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | later)
    kept = W.DWORD(); user32.GetWindowDisplayAffinity(hwnd, C.byref(kept))
    user32.DestroyWindow(hwnd)
    return f'{"ok" if ok else "err" + str(error)}/{kept.value:#x}'


qt = QApplication([])


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qt.processEvents(); time.sleep(.01)


back = QWidget()
back.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
back.setAttribute(Qt.WA_ShowWithoutActivating)
back.setStyleSheet('background:#3c8f5a'); back.setGeometry(120, 120, 700, 200); back.show()
pump(.5)
capture = CaptureService()
region = ov.logical_to_physical(back.screen(), Rect(140, 140, 660, 160))
source = ov.logical_to_physical(back.screen(), Rect(240, 190, 300, 30))


def covered():
    pixels = capture.capture(region)[..., :3].astype(int)
    return round(float((np.abs(pixels - GREEN) > 6).any(axis=2).mean()), 3)


def overlay_row(name, during, after_paint=None):
    """Show a real Replace overlay whose exclusion call is `during`."""
    log = []
    ov.exclude_capture = lambda widget: (log.append(during(widget)), bool(log[-1][0]) or during is none)[1]
    settings = Settings(); settings.overlay.fade_ms = 0; settings.overlay.position = 'Replace'
    manager = ov.OverlayManager(settings, lambda *_: None)
    manager.show(Translation('t', 'You need to find the key.', '\u0639\u0644\u064a\u0643 \u0627\u0644\u0639\u062b\u0648\u0631 \u0639\u0644\u0649 \u0627\u0644\u0645\u0641\u062a\u0627\u062d.', source, line_height=24))
    pump(.5)
    window = manager.windows['t']
    hwnd = int(window.winId())
    if after_paint:
        log.append(after_paint(window)); pump(.3)
    first = covered()
    undone = reveal(hwnd); pump(.4)
    cleared = covered()
    window.repaint(); pump(.4)
    repainted = covered()
    style = user32.GetWindowLongW(hwnd, -20)
    manager.clear(immediate=True); pump(.2)
    return f'{name}: calls={log} position={window.appearance.position} capture={first} undo=[{undone}] cleared={cleared} repainted={repainted} style={style & 0xffffffff:#x}'


def none(widget):
    return True, 0


def naive(widget):
    return affinity(int(widget.winId()))


def first(widget):
    return exclude_capture(widget), 0


def faded(widget):
    widget.appearance.fade_ms = 180
    return exclude_capture(widget), 0


rows = [f'raw: plain={raw(0)} layered={raw(LAYERED)} layered+attr={raw(LAYERED, True)} '
        f'layered+click={raw(LAYERED | CLICK)} plain-then-layered={raw(0, later=LAYERED | CLICK)}',
        overlay_row('control', none), overlay_row('naive', naive), overlay_row('exclude-first', first), overlay_row('exclude-first-faded', faded),
        overlay_row('after-paint', none, naive)]
for row in rows:
    line = f'build {sys.getwindowsversion().build} {row}'
    print(f'::notice::{line}' if os.environ.get('GITHUB_ACTIONS') else line, flush=True)
back.close()
