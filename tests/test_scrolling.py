"""Overlays go along with a page that scrolls, at once and without reading it again."""
import asyncio
import time
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from arabic_lens import engine as engine_module
from arabic_lens.config import Settings
from arabic_lens.engine import Engine
from arabic_lens.models import Rect, TextBlock, Translation
from arabic_lens.overlay import OverlayManager
from arabic_lens.scrolling import PageFollower, Prints, QuickFollower, alike, movement, page_changes, seen
from arabic_lens.scene import Segment

WORDS = ('Home', 'Explore', 'Notifications', 'Messages', 'Bookmarks', 'Settings and privacy')


def draw(image, text, x, y, size=.62):
    cv2.putText(image, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, (230,) * 3, 1, cv2.LINE_AA)


def long_page(width=480, height=2400):
    page = np.zeros((height, width, 3), np.uint8)
    for i in range(height // 60):
        draw(page, f'{WORDS[i % 6]} number {i * 37 % 91} here', 20, 40 + 60 * i)
    return page


def gray(image):
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


@pytest.mark.parametrize('step', [1, -3, 57, -180, 260])
def test_finds_how_far_a_page_moved(step):
    page = long_page()
    before, after = gray(page[600:1000]), gray(page[600 - step:1000 - step])
    assert {band[2] for band in movement(Prints(before), Prints(after))} - {None} == {step}


def test_a_menu_beside_the_page_stands_still_and_a_game_does_not_scroll():
    page, menu = long_page(), long_page(240)[:400]
    view = lambda top: gray(np.hstack([menu, page[top:top + 400]]))
    bands = movement(Prints(view(600)), Prints(view(640)))
    assert [band[2] for band in bands] == [0, -40, -40]
    noise = np.random.default_rng(3).integers(0, 255, (2, 400, 480), np.uint8)
    assert {band[2] for band in movement(Prints(noise[0]), Prints(noise[1]))} == {None}


def test_a_text_is_not_mistaken_for_its_neighbour_or_itself_a_pixel_off():
    """"Messages" once took the place of "Notifications", one step up the menu."""
    menu = np.zeros((400, 300, 3), np.uint8)
    for i, word in enumerate(WORDS):
        draw(menu, word, 24, 60 + i * 56)
    menu = gray(menu)
    for i in range(6):
        own = Rect(24, 46 + i * 56, 170, 20)
        pixels = menu[own.y:own.bottom, own.x:own.right].copy()
        assert seen(pixels, menu, own) == (0, 20) and alike(pixels, menu, own) > .99
        for off in (-56, -1, 1, 56):
            there = Rect(own.x, own.y + off, own.w, own.h)
            assert seen(pixels, menu, there) != (0, 20) and alike(pixels, menu, there) < .9


def test_sees_what_an_edge_leaves_of_a_text_and_ignores_the_shade_under_the_pointer():
    page = gray(long_page())
    pixels = page[80:114, 10:400].copy()
    assert seen(pixels, page[95:400], Rect(10, -15, 390, 34)) == (15, 34)
    assert seen(pixels, page[200:400], Rect(10, -120, 390, 34)) is None
    shaded = np.maximum(page, 40)
    assert PageFollower.locate(pixels, Rect(10, 120, 390, 34), shaded, [-40, 0], 16) == (-40, (0, 34))


def test_only_the_strip_that_came_into_view_is_new():
    page = gray(long_page())
    changes = page_changes(page[600:1000], page[700:1100], -100)
    assert changes and all(r.y >= 300 for r in changes)
    assert page_changes(page[600:1000], page[600:1000], 0) == []


def follower_on(page, top, height=400, texts=(1, 3, 5)):
    """A Watch area on a page with an overlay on some of its lines."""
    view = SimpleNamespace(top=top, extra=None)
    area = Rect(0, 0, page.shape[1], height)

    class Capture:
        def capture(self, rect):
            picture = page[view.top:view.top + height].copy()
            if view.extra is not None:
                view.extra(picture)
            return picture[rect.y:rect.bottom, rect.x:rect.right]

    segments = {}
    for n in texts:
        rect = Rect(18, 40 + 60 * n - top % 60 - 18, 320, 26)
        segment = Segment(f't{n}', TextBlock(f'text {n}', rect), rect, f'text {n}', 0, True, 20)
        segment.pixels = gray(page[top:top + height])[rect.y:rect.bottom, rect.x:rect.right].copy()
        segment.shown_key = segment.key
        segments[segment.id] = segment
    scene = SimpleNamespace(segments=segments, remove=lambda key: segments.pop(key, None))
    state = {'bounds': area, 'scene': scene, 'image': page[top:top + height].copy()}
    moves, removed = [], []
    engine = SimpleNamespace(zone_states={0: state}, capture=Capture(), _masked=lambda image, _: (image, []),
        anchors=SimpleNamespace(items={}), page_moved=SimpleNamespace(emit=moves.append),
        removed=SimpleNamespace(emit=removed.append), _cancel_segment=lambda segment: None,
        _retire_segment=lambda state, key: scene.remove(key), merge_areas=Engine.merge_areas)
    return SimpleNamespace(follower=PageFollower(engine), view=view, area=area, state=state, segments=segments,
                           moves=moves, removed=removed)


def test_overlays_move_are_cut_leave_and_come_back():
    page = long_page()
    unit = follower_on(page, 600)
    places = {key: s.rect.y for key, s in unit.segments.items()}
    unit.follower.look(unit.area)
    unit.view.top += 50
    assert unit.follower.look(unit.area)
    assert {key: rect.y for key, (rect, _) in unit.moves[-1].items()} == {key: y - 50 for key, y in places.items()}
    unit.view.top += 45  # The first text is half above the edge now.
    unit.follower.look(unit.area)
    rect, (top, bottom) = unit.moves[-1]['t1']
    assert rect.y == places['t1'] - 95 and top is not None and bottom is None
    unit.view.top += 40
    unit.follower.look(unit.area)
    assert unit.moves[-1]['t1'] == (None, None) and 't1' not in unit.segments and 't1' in unit.state['away']
    unit.view.top -= 135
    unit.follower.look(unit.area)
    assert unit.moves[-1]['t1'] == (Rect(18, places['t1'], 320, 26), None) and 't1' in unit.segments
    assert not unit.removed and not unit.state['away']


def test_text_replaced_while_out_of_view_does_not_come_back():
    page = long_page(height=3600)
    unit = follower_on(page, 600, height=700)
    unit.follower.look(unit.area)
    for _ in range(4):
        unit.view.top += 60
        unit.follower.look(unit.area)
    assert 't1' in unit.state['away']
    page[600 + 40 + 60 - 20:600 + 40 + 60 + 10] = 0
    for _ in range(8):
        unit.view.top -= 60
        unit.follower.look(unit.area)
    assert unit.removed == ['t1'] and 't1' not in unit.segments


def test_a_long_scroll_beside_a_still_menu_keeps_few_areas_to_read():
    """The list of areas doubled with every look and froze the app."""
    page = long_page(height=4800)
    still = long_page(240)[:400]
    unit = follower_on(np.hstack([np.zeros((4800, 240, 3), np.uint8), page]), 600, texts=())
    unit.view.extra = lambda picture: picture.__setitem__((slice(None), slice(0, 240)), still)
    unit.state.update(core=unit.area, outer=unit.area, image=np.hstack([still, page[600:1000]]))
    unit.follower.look(unit.area)
    began = time.monotonic()
    for i in range(40):
        unit.view.top += 7
        assert unit.follower.look(unit.area)
        group = unit.follower.screens[unit.area]
        group['aside'].append(Rect(300, 100, 50, 50))
        group['pending_dirty'].append(Rect(300, 300, 50, 50))
    assert len(group['aside']) + len(group['pending_dirty']) < 60 and time.monotonic() - began < 4


def test_quick_translations_follow_the_page_too():
    page, bounds = long_page(), Rect(100, 50, 480, 400)
    image = lambda top: page[top:top + 400].copy()
    pixels = gray(image(600))[82:108, 18:338]
    anchor = SimpleNamespace(rect=Rect(118, 132, 320, 26), pixels=pixels)
    moves, lost = [], []
    engine = SimpleNamespace(anchors=SimpleNamespace(items={'manual': anchor}), page_moved=SimpleNamespace(emit=moves.append),
                             source_lost=SimpleNamespace(emit=lost.append))
    follower = QuickFollower(engine, bounds)
    assert follower.look(image(600)) is None and follower.look(image(600)) is None
    assert follower.look(image(630)) == set() and moves == [{'manual': (Rect(118, 102, 320, 26), None)}]
    assert follower.look(image(692)) == set() and 'manual' in follower.cut
    assert not lost
    assert follower.look(image(760)) == set() and lost == ['manual'] and not engine.anchors.items and not follower.cut


def test_overlay_is_cut_parked_and_brought_back(monkeypatch):
    app = QApplication.instance() or QApplication([])
    settings = Settings()
    settings.overlay.fade_ms = 0
    manager = OverlayManager(settings, lambda error: None)
    try:
        manager.show(Translation('watch-1', 'Some words', 'بعض الكلمات', Rect(200, 300, 300, 30)))
        window = manager.windows['watch-1']
        x, y = window.x(), window.y()
        manager.follow_page({'watch-1': (Rect(200, 260, 300, 30), (270, None))})
        assert (window.x(), window.y()) == (x, y - 40) and window.rows is not None
        manager.follow_page({'watch-1': (None, None)})
        assert window.y() < -5000 and 'watch-1' in manager.windows
        manager.follow_page({'watch-1': (Rect(200, 300, 300, 30), None)})
        assert (window.x(), window.y()) == (x, y) and window.rows is None
    finally:
        manager.clear(immediate=True)


def test_a_game_that_keeps_changing_is_not_searched_at_every_change():
    follower, area = PageFollower(SimpleNamespace()), Rect(0, 0, 1920, 1080)
    now = time.monotonic()
    follower.misses[area] = 2, now, False
    assert follower.hopeful(area)  # It may still be a page that has just begun to scroll.
    follower.misses[area] = 9, now, False
    assert not follower.hopeful(area)
    follower.misses[area] = 9, now - .2, False
    assert not follower.hopeful(area)
    follower.misses[area] = 9, now, True  # A page with a video on it may scroll any moment.
    assert follower.hopeful(area)
    follower.misses[area] = 9, now - 1.1, False  # Quiet since: a menu opened, say.
    assert follower.hopeful(area)
    follower.misses[Rect(0, 0, 900, 700)] = 9, now, False  # A look at a small area costs little.
    assert follower.hopeful(Rect(0, 0, 900, 700))


def test_prints_of_areas_of_different_sizes_do_not_mix():
    noise = np.random.default_rng(3).integers(0, 255, (400, 700), np.uint8)
    small, large = noise[:60, :300].copy(), noise.copy()
    alone = Prints(small).rows.copy(), Prints(large).rows.copy()
    first, second = Prints(large), Prints(small)
    assert np.array_equal(first.rows, alone[1]) and np.array_equal(second.rows, alone[0])
