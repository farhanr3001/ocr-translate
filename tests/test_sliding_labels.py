"""Labels fixed to something in a game slide with the camera; their Arabic goes along."""
import time

import cv2
import numpy as np
import pytest

from arabic_lens.models import Rect, TextBlock
from arabic_lens.readings import find_ink, ink_of
from arabic_lens.scene import Segment


def scenery(seed, size=(420, 900)):
    noise = np.random.default_rng(seed).integers(20, 90, (size[0] // 30, size[1] // 30), np.uint8)
    return cv2.resize(noise, size[::-1], interpolation=cv2.INTER_CUBIC)


def label(gray, text, x, y):
    (w, h), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, .6, 2)
    image = gray.copy()
    cv2.putText(image, text, (x, y + h), cv2.FONT_HERSHEY_SIMPLEX, .6, 235, 2, cv2.LINE_AA)
    return image, Rect(x - 1, y - 1, w + 2, h + 4)


def segment_at(image, rect, text='shoot the target'):
    segment = Segment('watch-0-1', TextBlock(text, rect), rect, text, 0, 0, rect.h)
    segment.pixels = image[rect.y:rect.bottom, rect.x:rect.right].copy()
    segment.remember_ink(image, False)
    return segment


@pytest.mark.parametrize('shift', [(0, 3), (22, -9), (-48, 31), (60, 60)])
def test_the_same_words_are_found_where_they_slid_to(shift):
    before, rect = label(scenery(1), 'SHOOT THE TARGET', 300, 200)
    after, _ = label(scenery(2), 'SHOOT THE TARGET', 300 + shift[0], 200 + shift[1])
    place = segment_at(before, rect).drifted(after)
    assert place is not None
    assert abs(place.x - rect.x - shift[0]) <= 1 and abs(place.y - rect.y - shift[1]) <= 1


def test_other_words_scenery_and_tiny_words_are_not_mistaken_for_them():
    before, rect = label(scenery(1), 'Anna', 300, 200)
    segment = segment_at(before, rect, 'anna')
    for text in ('Talk to Hannah', 'Player Two', 'Sniper'):
        after, _ = label(scenery(2), text, 280, 215)
        assert segment.drifted(after) is None
    assert segment.drifted(scenery(3)) is None
    before, rect = label(scenery(1), 'OK', 300, 200)
    assert segment_at(before, rect, 'ok').drifted(before) is None  # Fits in too many places.


def test_a_place_at_the_edge_of_the_picture_is_handled():
    before, rect = label(scenery(1), 'SHOOT THE TARGET', 4, 2)
    ink = ink_of(before[max(0, rect.y):rect.bottom, max(0, rect.x):rect.right], rect.h)
    assert find_ink(ink, before, Rect(max(0, rect.x), max(0, rect.y), *ink[0][0].shape[::-1]), 64) is not None
    assert find_ink(ink, before[:10, :40], rect, 64) is None


def test_the_overlay_follows_only_over_moving_scenery():
    from types import SimpleNamespace
    from arabic_lens.engine import Engine
    before, rect = label(scenery(1), 'SHOOT THE TARGET', 300, 200)
    after, _ = label(scenery(2), 'SHOOT THE TARGET', 330, 190)
    moves = []
    engine = SimpleNamespace(fast_watch=True, anchors=SimpleNamespace(items={}),
                             source_moved=SimpleNamespace(emit=lambda key, place: moves.append((key, place))))
    bounds = Rect(1000, 500, 900, 420)
    segment = segment_at(before, rect)
    segment.shown_key = segment.key
    state = {'verified_rows': {segment.id: ()}}
    assert not Engine._drift(engine, state, bounds, segment, after) and not moves
    state['scenery_at'] = time.monotonic()
    assert Engine._drift(engine, state, bounds, segment, after)
    (key, place), = moves
    assert key == segment.id and abs(place.x - (1330 - 1)) <= 1 and abs(place.y - (690 - 1)) <= 1
    assert segment.id not in state['verified_rows'] and segment.remains(after)
    assert not Engine._drift(engine, state, bounds, segment, scenery(4)) and len(moves) == 1
