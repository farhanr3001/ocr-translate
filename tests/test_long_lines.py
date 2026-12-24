"""Lines wider than one tile of the full-screen watch (a long subtitle)."""
import asyncio
from types import SimpleNamespace

import numpy as np
import pytest

import arabic_lens.engine as engine_module
from arabic_lens.config import Settings
from arabic_lens.engine import Engine, whole_screen_tiles
from arabic_lens.models import Rect, TextBlock

SCREEN = Rect(0, 0, 1920, 1080)
SUBTITLE = "Weren't long ago we gave King Bran back to the sea. Today our mourning ends."


class World:
    """A screen whose pixels say where they are, so that a reader sees only
    the words that lie wholly inside the picture it was given."""
    def __init__(self, *lines):
        self.lines = list(lines)
        self.reads = []

    def capture(self, area):
        picture = np.zeros((area.h, area.w, 4), np.uint8)
        x, y = np.meshgrid(np.arange(area.x, area.right), np.arange(area.y, area.bottom))
        picture[..., 0], picture[..., 1], picture[..., 2], picture[..., 3] = x >> 8, x & 255, y >> 8, y & 255
        for _, rect in self.lines:
            seen = rect.intersect(area)
            picture[seen.y - area.y:seen.bottom - area.y, seen.x - area.x:seen.right - area.x:3, :3] ^= 0x80
        return picture

    async def read(self, image, **_):
        h, w = image.shape[:2]
        b, g, r, a = map(int, image[0, 0])
        view, blocks = Rect(b << 8 | g, r << 8 | a, w, h), []
        self.reads.append(view)
        for text, rect in self.lines:
            step, start, seen = rect.w / len(text), 0, []
            for word in text.split(' '):
                left, right = rect.x + start * step, rect.x + (start + len(word)) * step
                if left >= view.x and right <= view.right and rect.y >= view.y and rect.bottom <= view.bottom:
                    seen.append((word, left, right))
                start += len(word) + 1
            if seen:
                x, right = int(seen[0][1]), int(seen[-1][2])
                blocks.append(TextBlock(' '.join(word for word, _, _ in seen), Rect(x - view.x, rect.y - view.y, right - x, rect.h)))
        return blocks


@pytest.fixture
def watch(watch_engine, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(engine_module.time, 'monotonic', lambda: clock[0])

    def build(*lines):
        world = World(*lines)
        preview = SimpleNamespace(capture=lambda bounds: np.zeros((180, 320, 4), np.uint8))
        fake, _ = watch_engine(Settings(watch_fullscreen=True), world, preview, world)
        fake._audit_scene = lambda *_: None  # The picture never changes here.

        async def look(times=1, refresh=False):
            for _ in range(times):
                clock[0] += .3
                if refresh:
                    for state in fake.zone_states.values():
                        state['preview'] = None
                for index, (core, padded, _) in enumerate(whole_screen_tiles(SCREEN, (180, 320))):
                    await Engine._scan_zone(fake, index, Engine._reach(fake, index, padded), 1, 'Game', np, 0,
                                            preview=np.zeros((60, 64, 4), np.uint8), core=core, multiple=True, outer=SCREEN)
        return SimpleNamespace(engine=fake, world=world, clock=clock, look=look, shown=lambda: {
            (s.text, state['bounds'].x + s.rect.x, state['bounds'].y + s.rect.y, s.rect.w): s
            for state in fake.zone_states.values() for s in state['scene'].segments.values()})
    return build


def test_a_subtitle_wider_than_a_tile_is_read_whole_and_only_once(watch):
    screen = watch((SUBTITLE, Rect(441, 881, 1037, 30)))
    asyncio.run(screen.look(3))
    (text, x, y, w), = screen.shown()
    assert text == SUBTITLE and y == 881 and abs(x - 441) <= 1 and abs(w - 1037) <= 2


@pytest.mark.parametrize('x', [20, 200, 500, 860])
@pytest.mark.parametrize('width', [600, 900, 1040])
def test_every_place_and_width_gives_one_whole_line(watch, x, width):
    screen = watch((SUBTITLE, Rect(x, 500, width, 26)))
    asyncio.run(screen.look(3))
    assert [text for text, *_ in screen.shown()] == [SUBTITLE]


def test_other_text_of_the_tile_keeps_its_overlay_and_place(watch):
    label = ('Enable Objective Tracking', Rect(860, 960, 230, 22))
    screen = watch(label)
    asyncio.run(screen.look(2))
    (before, segment), = screen.shown().items()
    segment.shown_key = segment.key
    screen.world.lines.append((SUBTITLE, Rect(441, 881, 1037, 30)))
    asyncio.run(screen.look(3, refresh=True))
    after = screen.shown()
    assert len(after) == 2 and after[before] is segment
    assert segment.id not in screen.engine.events.removed


def test_the_tile_is_read_at_its_usual_size_again_later(watch):
    label = ('Enable Objective Tracking', Rect(860, 960, 230, 22))
    screen = watch(label, (SUBTITLE, Rect(441, 881, 1037, 30)))
    asyncio.run(screen.look(2))
    wide = [i for i, state in screen.engine.zone_states.items() if state['bounds'].w > 896]
    assert len(wide) == 1
    screen.world.lines.pop()
    asyncio.run(screen.look(2, refresh=True))
    kept = screen.shown()
    screen.clock[0] += 25
    asyncio.run(screen.look(2))
    assert max(state['bounds'].w for state in screen.engine.zone_states.values()) <= 896
    assert screen.shown() == kept and [text for text, *_ in kept] == [label[0]]


def test_text_that_merely_ends_beside_a_tile_edge_is_kept(watch):
    # The middle tile's capture begins at x = 512.
    screen = watch(('Press the button to open', Rect(516, 540, 300, 24)), ('Settings', Rect(1330, 300, 76, 20)))
    asyncio.run(screen.look(3))
    assert sorted(text for text, *_ in screen.shown()) == ['Press the button to open', 'Settings']


def test_neighbours_do_not_read_the_same_row_again_and_again(watch):
    screen = watch((SUBTITLE, Rect(441, 881, 1037, 30)))
    asyncio.run(screen.look(2))
    screen.world.reads.clear()
    asyncio.run(screen.look(1, refresh=True))
    assert sum(view.w == SCREEN.w for view in screen.world.reads) <= 1
