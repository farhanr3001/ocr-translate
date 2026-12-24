"""Windows' change reports may only skip or hasten a look at the screen."""
import asyncio
import time
from types import SimpleNamespace

import numpy as np
import pytest

from arabic_lens import screen_changes
from arabic_lens.engine import Engine
from arabic_lens.models import Rect
from arabic_lens.screen_changes import ScreenChanges
from arabic_lens.windows import PreviewCaptureService

SCREEN = Rect(0, 0, 1920, 1080)
ZONE = Rect(100, 100, 600, 200)


def watching(since=10, *reports):
    changes = ScreenChanges()
    now = time.monotonic()
    changes.watched[SCREEN] = now - since
    changes.recent.extend((now - ago, area) for ago, area in reports)
    return changes, now


def test_only_a_fully_watched_unchanged_area_is_quiet():
    changes, now = watching()
    assert changes.quiet(ZONE, now - 1)
    assert not changes.quiet(ZONE, now - 11)  # Not watched for that long.
    assert not changes.quiet(Rect(1800, 100, 400, 200), now - 1)  # Reaches onto an unwatched monitor.
    changes.watched[Rect(1920, 0, 1920, 1080)] = now - 10
    assert changes.quiet(Rect(1800, 100, 400, 200), now - 1)
    assert not ScreenChanges().quiet(ZONE, now)  # Reports unavailable on this PC.


def test_changes_count_where_and_when_they_happened():
    changes, now = watching(10, (.5, Rect(690, 290, 50, 50)), (.5, Rect(900, 900, 50, 50)))
    assert not changes.quiet(ZONE, now - 1)
    assert not changes.quiet(ZONE, now - .47)  # Reported just before the look: it may have missed it.
    assert changes.quiet(ZONE, now - .3)
    assert changes.quiet(Rect(100, 600, 300, 100), now - 1)


def test_dropped_reports_are_never_taken_for_silence():
    changes, now = watching()
    changes.forgotten = now - .5
    assert not changes.quiet(ZONE, now - 1)
    assert changes.quiet(ZONE, now - .2)


@pytest.fixture
def preview(monkeypatch):
    service = PreviewCaptureService()
    service.changes = ScreenChanges()
    looks = []
    monkeypatch.setattr('arabic_lens.windows.gdi32.StretchBlt', lambda *args: looks.append(args) or 1)
    yield service, looks
    monkeypatch.undo()
    service.close()


def test_a_still_screen_is_looked_at_twice_a_second_at_most(preview, monkeypatch):
    service, looks = preview
    service.changes.quiet = lambda rect, since: since >= 98
    clock = [100.0]
    monkeypatch.setattr('arabic_lens.windows.time', SimpleNamespace(monotonic=lambda: clock[0]))
    for _ in range(10):
        assert service.capture(ZONE).shape == (180, 320, 4)
        clock[0] += .1
    assert len(looks) == 2
    clock[0] = 110.0  # Still for more than five seconds: once a second is enough.
    for _ in range(30):
        service.capture(ZONE)
        clock[0] += .1
    assert len(looks) == 5
    service.changes.quiet = lambda rect, since: False
    service.capture(ZONE)
    service.capture(ZONE)
    assert len(looks) == 7


def test_without_reports_every_look_is_real(preview):
    service, looks = preview
    for _ in range(5):
        service.capture(ZONE)
    assert len(looks) == 5


@pytest.mark.parametrize('still,sooner', [(True, True), (False, False)])
def test_watch_looks_sooner_only_when_a_still_screen_changes(still, sooner):
    async def scenario():
        changes, now = watching(10, *([] if still else [(.02, ZONE)]))
        engine = SimpleNamespace(changes=changes, screen_changed=asyncio.Event())

        def appear():
            changes.recent.append((time.monotonic(), ZONE))
            engine.screen_changed.set()
        asyncio.get_running_loop().call_later(.05, appear)
        await Engine._until_next_look(engine, .4, [ZONE], now)
        return time.monotonic() - now
    took = asyncio.run(scenario())
    assert took < .2 if sooner else took >= .39


def test_a_change_elsewhere_does_not_wake_watch():
    async def scenario():
        changes, now = watching()
        engine = SimpleNamespace(changes=changes, screen_changed=asyncio.Event())

        def appear():
            changes.recent.append((time.monotonic(), Rect(900, 900, 50, 50)))
            engine.screen_changed.set()
        asyncio.get_running_loop().call_later(.05, appear)
        await Engine._until_next_look(engine, .3, [ZONE], now)
        return time.monotonic() - now
    assert asyncio.run(scenario()) >= .29


def test_a_pc_without_change_reports_keeps_working(monkeypatch):
    def refuse():
        raise OSError('Graphics refused')
    monkeypatch.setattr(screen_changes, '_screens', refuse)
    changes = ScreenChanges()
    changes.start()
    time.sleep(.1)
    assert not changes.quiet(ZONE, time.monotonic())
    changes.stop()


@pytest.mark.parametrize('still', [True, False])
def test_checks_of_shown_text_rest_on_a_still_screen_and_wake_with_it(still):
    looks = []

    async def scenario():
        changes, now = watching(10, *([] if still else [(.02, ZONE)]))
        class Scene:
            segments = {'a': SimpleNamespace(shown_key='a', key='a', followed=0, pixels=None)}
        zone = {'bounds': ZONE, 'scene': Scene()}
        picture = np.zeros((180, 320, 4), np.uint8)

        def capture(_):
            looks.append(time.monotonic() - now)
            return picture
        engine = SimpleNamespace(watch=True, changes=changes, screen_changed=asyncio.Event(), zone_states={0: zone},
                                 preview_capture=SimpleNamespace(capture=capture),
                                 capture=SimpleNamespace(capture=lambda _: picture), _masked=lambda image, _: (image, []))

        def appear():
            changes.recent.append((time.monotonic(), ZONE))
            engine.screen_changed.set()
        asyncio.get_running_loop().call_later(.6, appear)
        asyncio.get_running_loop().call_later(1, lambda: setattr(engine, 'watch', False))
        await Engine._probe_watch_sources(engine)
    asyncio.run(scenario())
    assert (sum(at < .55 for at in looks) <= 2) is still
    assert sum(.6 <= at < .9 for at in looks) >= 3  # A change is looked at right away, again and again.


@pytest.mark.parametrize('limit', [12, 24, 32])
def test_changed_pixels_are_found_exactly(limit):
    from arabic_lens.engine import different
    random = np.random.default_rng(limit)
    before = random.integers(0, 256, (90, 160, 4), np.uint8)
    after = np.clip(before.astype(int) + random.integers(-limit - 3, limit + 4, before.shape), 0, 255).astype(np.uint8)
    slow = np.any(np.abs(after.astype(int) - before.astype(int)) > limit, axis=2)
    assert np.array_equal(different(after[5:80, 7:150], before[5:80, 7:150], limit), slow[5:80, 7:150])
