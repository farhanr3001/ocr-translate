"""Windows' own list of what changed on screen (DXGI desktop duplication).

Only ever used to skip a look at an unchanged screen, or to look sooner. No
picture is taken from it. Where it is unavailable (some laptops with two
graphics chips, remote sessions, a fourth recorder) `quiet` stays False and the
screen is checked on the clock, exactly as without it.
"""
import ctypes as C
from ctypes import wintypes as W
import logging
import threading
import time
import uuid
from collections import deque

from .models import Rect

log = logging.getLogger(__name__)
NOTHING_NEW, NO_MORE = 0x887A0027, 0x887A0002
FACTORY1 = '770aae78-f26f-4dba-a829-253c83d1b387'
OUTPUT1 = '00cddea8-939b-4b83-a340-a685226666cc'


class _Desc(C.Structure):
    _fields_ = [('name', C.c_wchar * 32), ('area', W.RECT), ('attached', W.BOOL), ('rotation', W.UINT), ('monitor', W.HANDLE)]


class _Frame(C.Structure):
    _fields_ = [('presented', C.c_longlong), ('mouse', C.c_longlong), ('frames', W.UINT), ('coalesced', W.BOOL),
                ('protected', W.BOOL), ('pointer', W.LONG * 3), ('metadata', W.UINT), ('shape', W.UINT)]


class _Move(C.Structure):
    _fields_ = [('source', W.POINT), ('target', W.RECT)]


def _call(item, index, types, *args):
    table = C.cast(item, C.POINTER(C.POINTER(C.c_void_p)))[0]
    return C.WINFUNCTYPE(C.c_long, C.c_void_p, *types)(table[index])(item, *args) & 0xffffffff


def _release(*items):
    for item in items:
        if item:
            _call(item, 2, ())


def _guid(text):
    return (C.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def _check(result, what):
    if result:
        raise OSError(f'{what} refused (0x{result:08x})')


class _Screen:
    """One monitor's change reports. Used by a single thread."""

    def __init__(self, adapter, output, desc):
        area = desc.area
        self.rect = Rect(area.left, area.top, area.right - area.left, area.bottom - area.top)
        self.turned = desc.rotation > 1  # Reports use the unturned panel's coordinates.
        self.adapter, self.output = adapter, output
        self.device = self.reports = None
        self.holding = False

    def open(self):
        self.close()
        device, target, reports = C.c_void_p(), C.c_void_p(), C.c_void_p()
        try:
            _check(C.WinDLL('d3d11').D3D11CreateDevice(self.adapter, 0, None, 0, None, 0, 7, C.byref(device), None, None) & 0xffffffff,
                   'Graphics device')
            _check(_call(self.output, 0, (C.c_void_p, C.c_void_p), _guid(OUTPUT1), C.byref(target)), 'Monitor')
            _check(_call(target, 22, (C.c_void_p, C.c_void_p), device, C.byref(reports)), 'Change reports')
        except OSError:
            _release(device)
            raise
        finally:
            _release(target)
        self.device, self.reports = device, reports

    def close(self):
        _release(self.reports, self.device)
        self.device = self.reports = None
        self.holding = False

    def wait(self, milliseconds):
        """Areas that changed since the last call; [] when none did in time."""
        if self.holding:
            _call(self.reports, 14, ())
            self.holding = False
        frame, picture = _Frame(), C.c_void_p()
        result = _call(self.reports, 8, (W.UINT, C.c_void_p, C.c_void_p), milliseconds, C.byref(frame), C.byref(picture))
        if result == NOTHING_NEW:
            return []
        _check(result, 'Change report')
        self.holding = True
        _release(picture)
        if not frame.presented:
            return []  # Only the mouse pointer moved.
        if not frame.metadata or self.turned:
            return [self.rect]
        areas, used = [], W.UINT()
        moves = (_Move * (frame.metadata // C.sizeof(_Move) + 1))()
        dirty = (W.RECT * (frame.metadata // C.sizeof(W.RECT) + 1))()
        for index, buffer in ((10, moves), (9, dirty)):
            if _call(self.reports, index, (W.UINT, C.c_void_p, C.c_void_p), C.sizeof(buffer), C.byref(buffer), C.byref(used)):
                return [self.rect]
            for item in buffer[:used.value // C.sizeof(buffer._type_)]:
                box = item.target if index == 10 else item
                w, h = box.right - box.left, box.bottom - box.top
                areas.append(Rect(self.rect.x + box.left, self.rect.y + box.top, w, h))
                if index == 10:
                    areas.append(Rect(self.rect.x + item.source.x, self.rect.y + item.source.y, w, h))
        return areas or [self.rect]


def _screens():
    """Every attached monitor with the graphics adapter that drives it."""
    factory, found = C.c_void_p(), []
    _check(C.WinDLL('dxgi').CreateDXGIFactory1(_guid(FACTORY1), C.byref(factory)) & 0xffffffff, 'Graphics')
    try:
        for index in range(8):
            adapter = C.c_void_p()
            if _call(factory, 12, (W.UINT, C.c_void_p), index, C.byref(adapter)):
                break
            for number in range(16):
                output, desc = C.c_void_p(), _Desc()
                if _call(adapter, 7, (W.UINT, C.c_void_p), number, C.byref(output)):
                    break
                if _call(output, 7, (C.c_void_p,), C.byref(desc)) or not desc.attached:
                    _release(output)
                else:
                    _call(adapter, 1, ())  # Each monitor keeps its own reference.
                    found.append(_Screen(adapter, output, desc))
            _release(adapter)
    finally:
        _release(factory)
    return found


class ScreenChanges:
    MARGIN = .06  # A change can be reported just before it can be captured.

    def __init__(self, notify=None):
        self.notify = notify  # Called from a helper thread when something changed.
        self.lock = threading.Lock()
        self.recent = deque(maxlen=512)
        self.forgotten = 0.0  # Reports up to this moment are no longer listed.
        self.watched = {}  # Monitor area -> watched without a gap since.
        self.stopping = None

    def start(self):
        if self.stopping is None:
            self.stopping = threading.Event()
            threading.Thread(target=self._run, args=(self.stopping,), name='Screen changes', daemon=True).start()

    def stop(self):
        if self.stopping is not None:
            self.stopping.set()
            self.stopping = None
        with self.lock:
            self.watched.clear()

    def quiet(self, rect, since):
        """True only when it is certain that nothing in `rect` changed."""
        since -= self.MARGIN
        with self.lock:
            covered = sum(max(0, min(rect.right, area.right) - max(rect.x, area.x))
                          * max(0, min(rect.bottom, area.bottom) - max(rect.y, area.y))
                          for area, start in self.watched.items() if start <= since)
            if covered < rect.w * rect.h or since < self.forgotten:
                return False
            return not any(at >= since and area.x < rect.right and rect.x < area.right
                           and area.y < rect.bottom and rect.y < area.bottom for at, area in self.recent)

    def _run(self, stopping):
        try:
            C.windll.ole32.CoInitializeEx(None, 0)
            refusals = 0
            while not stopping.is_set():
                try:
                    screens = _screens()
                except OSError as error:
                    log.info('Change reports are unavailable (%s); the screen is checked on the clock', error)
                    return
                again = threading.Event()  # One monitor lost its reports: look at them all again.
                workers = [threading.Thread(target=self._follow, args=(screen, stopping, again), daemon=True,
                                            name='Screen changes') for screen in screens]
                began = time.monotonic()
                for worker in workers:
                    worker.start()
                for worker in workers:
                    worker.join()
                # A mode switch or the lock screen ends all reports for a moment.
                refusals = refusals + 1 if time.monotonic() - began < 5 else 0
                stopping.wait(min(30, .5 * 2 ** refusals))
        except Exception:
            log.exception('Change reports stopped')

    def _follow(self, screen, stopping, again):
        try:
            screen.open()
            with self.lock:
                self.watched[screen.rect] = time.monotonic()
            before = 0.0
            while not stopping.is_set() and not again.is_set():
                areas = screen.wait(250)
                if not areas:
                    continue
                now = time.monotonic()
                with self.lock:
                    for area in areas if len(areas) <= 64 else [screen.rect]:
                        if len(self.recent) == self.recent.maxlen:
                            self.forgotten = self.recent[0][0]
                        self.recent.append((now, area))
                if self.notify and not stopping.is_set():
                    self.notify()
                # Later changes arrive together in the next report. During a
                # video or game nothing is gained by hearing about every frame.
                stopping.wait(.04 if now - before < .08 else .01)
                before = now
        except (OSError, RuntimeError) as error:  # RuntimeError: the app is closing.
            log.debug('Change reports for one monitor ended: %s', error)
        finally:
            with self.lock:
                self.watched.pop(screen.rect, None)
            again.set()
            screen.close()
            _release(screen.output, screen.adapter)
