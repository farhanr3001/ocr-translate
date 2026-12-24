import time
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget


@pytest.fixture(autouse=True)
def let_the_engine_run_while_waiting(monkeypatch):
    """PySide's qWait keeps Python's global lock, so the engine's thread gets
    under 1% of the time it has in the app, whose event loop releases it."""
    def wait(ms):
        end = time.perf_counter() + ms / 1000
        while True:
            QCoreApplication.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            left = end - time.perf_counter()
            if left <= 0:
                return
            time.sleep(min(left, .005))
    monkeypatch.setattr(QTest, 'qWait', staticmethod(wait))


@pytest.fixture(autouse=True)
def keep_test_windows_off_desktop(monkeypatch):
    """Render native Qt widgets for tests without composing them on the desktop."""
    original = QWidget.show
    def show_hidden(widget):
        widget.setAttribute(Qt.WA_DontShowOnScreen, True)
        original(widget)
    monkeypatch.setattr(QWidget, 'show', show_hidden)


@pytest.fixture(autouse=True)
def ignore_what_happens_on_the_real_screen(monkeypatch):
    """Tests show the engine pictures of their own; whatever moves on the
    developer's monitor meanwhile must not make it look again."""
    from arabic_lens import engine

    class NoReports:
        def __init__(self, notify=None):
            pass

        def start(self):
            pass

        stop = start

        def quiet(self, rect, since):
            return False
    monkeypatch.setattr(engine, 'ScreenChanges', NoReports)


@pytest.fixture
def watch_engine():
    """Build a Watch engine using the real scan/scene code with stub capture
    and OCR (no translation is scheduled: backoff is infinite)."""
    import asyncio
    import types
    from types import SimpleNamespace
    import numpy as np
    from arabic_lens.anchors import VisualAnchors
    from arabic_lens.engine import Engine
    from arabic_lens.models import Rect, TextBlock

    class StubOcr:
        def __init__(self):
            self.calls = []
            self.last_lines = []

        async def read(self, image):
            self.calls.append(image.shape)
            if not np.any(image[:, :, :3] > 100):
                return []
            h, w = image.shape[:2]
            return [TextBlock('A readable English sentence.',
                Rect(2, 2, max(8, min(130, w - 4)), max(6, min(24, h - 4))))]

    def build(settings, capture, preview, ocr=None):
        ocr = ocr or StubOcr()
        events = SimpleNamespace(removed=[], moved=[])
        fake = SimpleNamespace(settings=settings, fast_watch=False, zone_states={}, preview_capture=preview,
            capture=capture, ocr=ocr, _get_ocr=lambda: ocr, ocr_lock=asyncio.Lock(),
            anchors=VisualAnchors(), jobs={}, backoff=float('inf'), generation=1,
            own_overlays=lambda: (), removed=SimpleNamespace(emit=events.removed.append),
            source_moved=SimpleNamespace(emit=lambda *args: events.moved.append(args)),
            diagnostics=SimpleNamespace(emit=lambda *args: None),
            progress=SimpleNamespace(emit=lambda *args: None), events=events)
        for name in ('_masked', '_follow_scene', '_read_scene', '_verify_read', '_schedule_scene',
                     '_retire_segment', '_cancel_segment', '_translate_segment', '_scan_ocr_zone', '_watch_text_changed'):
            method = getattr(Engine, name)
            static = isinstance(Engine.__dict__[name], staticmethod)
            setattr(fake, name, method if static else types.MethodType(method, fake))
        return fake, ocr
    return build
