"""Overlays must be hidden from screen capture on old and new Windows builds.

Runs on real windows. `.github/workflows/windows-compat.yml` also runs it on
Windows Server 2022 (build 20348), whose Windows refuses the naive call with
error 8 exactly like the Windows 11 build 22000 laptop.
"""
import ctypes
from ctypes import wintypes
import os
import sys
import time

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from arabic_lens.config import Settings
from arabic_lens.models import Rect, Translation
from arabic_lens.overlay import OverlayManager, TranslationOverlay, logical_to_physical
from arabic_lens.windows import CaptureService, user32

GREEN = np.array([0x5a, 0x8f, 0x3c])  # BGR of the backdrop


@pytest.fixture(autouse=True)
def keep_test_windows_off_desktop():
    """Override conftest: this check is only meaningful with composed windows."""


def pump(qt, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qt.processEvents()
        time.sleep(.01)


def note(text):
    line = f'Windows build {sys.getwindowsversion().build}: {text}'
    print(f'::notice::{line}' if os.environ.get('GITHUB_ACTIONS') else line)


def test_replace_overlay_is_excluded_click_through_and_in_place():
    qt = QApplication.instance() or QApplication([])
    back = QWidget()
    back.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
    back.setAttribute(Qt.WA_ShowWithoutActivating)
    back.setStyleSheet('background:#3c8f5a')
    back.setGeometry(120, 120, 700, 200)
    back.show()
    settings = Settings()
    settings.overlay.fade_ms = 0
    settings.overlay.position = 'Replace'
    reports = []
    manager = OverlayManager(settings, reports.append)
    capture = CaptureService()
    try:
        pump(qt, .5)
        source = logical_to_physical(back.screen(), Rect(240, 190, 300, 30))
        region = logical_to_physical(back.screen(), Rect(140, 140, 660, 160))

        def foreign():
            pixels = capture.capture(region)[..., :3].astype(int)
            return float((np.abs(pixels - GREEN) > 6).any(axis=2).mean())

        assert foreign() == 0, 'The backdrop itself is not visible to capture here'
        # The naive order, for the record: what older builds refuse.
        probe = TranslationOverlay(settings.overlay, 'x')
        hwnd = int(probe.winId())
        user32.SetWindowDisplayAffinity(hwnd, 0)
        ctypes.set_last_error(0)
        naive = bool(user32.SetWindowDisplayAffinity(hwnd, 0x11))
        note(f'layered-first order accepted={naive} error={0 if naive else ctypes.get_last_error()}; '
             f'exclude-first order accepted={probe.capture_excluded}')
        assert probe.capture_excluded
        probe.close(); probe.deleteLater()

        manager.show(Translation('t', 'You need to find the key before sunset.',
                                 '\u0639\u0644\u064a\u0643 \u0627\u0644\u0639\u062b\u0648\u0631 \u0639\u0644\u0649 \u0627\u0644\u0645\u0641\u062a\u0627\u062d.', source, line_height=24))
        pump(qt, .6)
        overlay = manager.windows['t']
        assert overlay.capture_excluded and not reports
        assert overlay.appearance.position == 'Replace'
        box = Rect(overlay.x(), overlay.y(), overlay.width(), overlay.height())
        assert box.overlap(Rect(240, 190, 300, 30)) > 0
        hidden = foreign()
        centre = logical_to_physical(back.screen(), box)
        beneath = user32.WindowFromPoint(wintypes.POINT(centre.x + centre.w // 2, centre.y + centre.h // 2))
        click_through = int(beneath or 0) == int(back.winId())
        user32.SetWindowDisplayAffinity(int(overlay.winId()), 0)
        pump(qt, .5)
        shown = foreign()
        note(f'overlay in capture while excluded={hidden:.3f}, while not excluded={shown:.3f}, click-through={click_through}')
        assert hidden == 0, 'Our own overlay is visible to our capture'
        assert shown > .02, 'The overlay was not really on screen'
        assert click_through
    finally:
        manager.clear(immediate=True)
        capture.close()
        back.close(); back.deleteLater()
        pump(qt, .1)
