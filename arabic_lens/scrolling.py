"""Following a page while it scrolls, without reading it again.

Browsers, chats and documents move a page by whole pixels: its rows of pixels
turn up unchanged a little higher or lower. One number per row is enough to
find by how much, about 1 ms for a Watch area. Every overlay then goes along
with its words at once, and only the part of the page that came into view is
read. Where nothing moved like that (games, films, zooming) nothing is done
here and the ordinary Watch tracking decides.
"""
import asyncio
import ctypes
import time
from dataclasses import dataclass

import cv2
import numpy as np

from .icons import shifted
from .models import Rect

BAND = 240  # Columns are compared in bands: a menu may stand still beside the page.
FAR = 160  # A bar that stays on top of a page is not taller than this.
KEPT = 40  # Overlays kept for text that was scrolled out of view.


def gray_of(image):
    return image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY if image.shape[2] == 4 else cv2.COLOR_BGR2GRAY)


class Prints:
    """One number for each row of each column band; equal rows, equal numbers."""
    weights = {}
    room = np.empty(0, np.float32)  # Reused: allocating it took most of the time.

    def __init__(self, gray):
        width = gray.shape[1]
        if width not in self.weights:
            count = -(-width // BAND)
            edges = [width * i // count for i in range(count + 1)]
            table = np.zeros((width, count), np.float32)
            # Sums stay below 2 ** 24, so single precision holds them exactly.
            numbers = np.random.default_rng(7).integers(1, 128, width)
            for i, (x0, x1) in enumerate(zip(edges, edges[1:])):
                table[x0:x1, i] = numbers[x0:x1]
            if len(self.weights) > 24:
                self.weights.clear()
            self.weights[width] = edges, table
        self.edges, table = self.weights[width]
        if Prints.room.size < gray.size:
            Prints.room = np.empty(gray.size, np.float32)
        numbers = Prints.room[:gray.size].reshape(gray.shape)
        np.copyto(numbers, gray)
        self.rows = (numbers @ table).T


def movement(before, after):
    """(x0, x1, dy, rows, span) per column band: how far its rows moved down.

    dy is 0 for a band that stands still and None where the picture changed
    without moving by whole rows. `span` is where the moved rows are now.
    """
    result = []
    for x0, x1, a, b in zip(before.edges, before.edges[1:], before.rows, after.rows):
        old = np.flatnonzero(a[1:] != a[:-1]) + 1  # Rows unlike the one above: not just background.
        if np.array_equal(a, b):
            result.append((x0, x1, 0, len(old), None))
            continue
        values, places, times = np.unique(b, return_index=True, return_counts=True)
        values, places = values[times == 1], places[times == 1]
        found = None
        if len(values) and len(old):
            at = np.minimum(np.searchsorted(values, a[old]), len(values) - 1)
            hit = values[at] == a[old]
            distance = places[at[hit]] - old[hit]
            moved = distance[distance != 0]
            if len(moved):
                steps, votes = np.unique(moved, return_counts=True)
                best = int(np.argmax(votes))
                dy, rows = int(steps[best]), int(votes[best])
                inside = np.count_nonzero((old + dy >= 0) & (old + dy < len(b)))
                votes[best] = 0
                # A video or a shaded line under the pointer spoils many rows, but
                # what is left of a page agrees on one distance.
                if rows >= 8 and rows >= .1 * inside and rows > 2 * votes.max() and rows > .5 * np.count_nonzero(distance == 0):
                    now = places[at[hit]][distance == dy]
                    found = (x0, x1, dy, rows, (int(now.min()), int(now.max()) + 1))
        result.append(found or (x0, x1, None, 0, None))
    return result


def alike(pixels, gray, rect):
    """0..1: the same letters in exactly this place, on whatever background.

    Unlike the checks for text that stays where it is, this must tell a line
    from its neighbours in a menu and from itself one pixel higher.
    """
    height, width = pixels.shape
    if rect.x < 0 or rect.y < 0 or rect.x + width > gray.shape[1] or rect.y + height > gray.shape[0]:
        return 0.0
    a = pixels.astype(np.float32).ravel()
    b = gray[rect.y:rect.y + height, rect.x:rect.x + width].astype(np.float32).ravel()
    a -= a.mean()
    b -= b.mean()
    size = float(np.sqrt((a @ a) * (b @ b)))
    return float(a @ b) / size if size >= 4 * a.size else 0.0  # (Flat colour resembles nothing.)


def seen(pixels, gray, rect, line_height=16):
    """Which rows (top, bottom) of a text's sample are drawn at `rect`.

    All of them, or what is left where the edge of the area or a bar on top of
    the page cuts the text. None when the text is not there.
    """
    height, width = pixels.shape
    top, bottom = max(0, -rect.y), min(height, gray.shape[0] - rect.y)
    if rect.x < 0 or rect.x + width > gray.shape[1] or bottom - top < 1:
        return None
    sample = pixels[top:bottom]
    current = gray[rect.y + top:rect.y + bottom, rect.x:rect.x + width]
    least = max(4, line_height * .4)

    def readable(a, b):
        return b - a >= least and int(pixels[a:b].max()) - int(pixels[a:b].min()) >= 12

    limit = max(6, min(24, (int(pixels.max()) - int(pixels.min())) // 3))
    bad = np.flatnonzero(np.count_nonzero(cv2.absdiff(current, sample) > limit, axis=1) > 1)
    if not len(bad):
        return (top, bottom) if readable(top, bottom) else None
    # A bar covers the first rows or the last ones, never some in the middle.
    upper, lower = (top + int(bad[-1]) + 1, bottom), (top, top + int(bad[0]))
    best = max(upper, lower, key=lambda part: part[1] - part[0])
    return best if readable(*best) else None


def page_changes(before, after, dy, cuts=()):
    """Areas with something new, given that the page moved down by `dy`.

    No area reaches across one of the rows in `cuts`.
    """
    new = cv2.threshold(cv2.absdiff(after, before), 12, 1, cv2.THRESH_BINARY)[1]
    height, width = after.shape
    if dy and abs(dy) < height:
        there, here = slice(max(0, dy), height + min(0, dy)), slice(max(0, -dy), height - max(0, dy))
        new[there] &= cv2.threshold(cv2.absdiff(after[there], before[here]), 12, 1, cv2.THRESH_BINARY)[1]
    rows = np.flatnonzero(cv2.reduce(new, 1, cv2.REDUCE_SUM, dtype=cv2.CV_32S)[:, 0] >= 2)
    if not len(rows):
        return []
    apart = np.diff(rows) > 12
    for cut in cuts:
        apart |= (rows[:-1] < cut) & (rows[1:] >= cut)
    breaks = np.flatnonzero(apart)
    result = []
    for top, bottom in zip(rows[np.r_[0, breaks + 1]], rows[np.r_[breaks, len(rows) - 1]] + 1):
        columns = np.flatnonzero(cv2.reduce(new[top:bottom], 0, cv2.REDUCE_MAX)[0])
        result.append(Rect(int(columns[0]), int(top), int(columns[-1] - columns[0]) + 1, int(bottom - top)))
    return result


def move_segment(segment, dx, dy):
    """Everything a text knows about its place, moved along."""
    if not dx and not dy:
        return
    def move(r):
        return Rect(r.x + dx, r.y + dy, r.w, r.h)
    block = segment.block
    same_icons = segment.shown_icons == block.icons
    block.rect = move(block.rect)
    block.container = move(block.container) if block.container else None
    if block.icons:
        block.icons = shifted(block.icons, dx, dy)
        if same_icons:
            segment.shown_icons = block.icons
    if hasattr(block, '_offset'):
        block._offset = (block._offset[0] + dx, block._offset[1] + dy)
    segment.rect = move(segment.rect)
    if segment.ink is not None:
        segment.ink = (move(segment.ink[0]), segment.ink[1])
    segment.votes = None


@dataclass
class Look:
    frame: np.ndarray
    gray: np.ndarray
    prints: Prints
    at: float


class QuickFollower:
    """The same for Quick Translate, whose texts have no Watch area around them."""

    def __init__(self, engine, bounds):
        self.engine, self.bounds, self.last = engine, bounds, None
        self.cut = set()  # Texts of which the edge of the page leaves only a part.

    def anchors(self):
        return {key: anchor for key, anchor in self.engine.anchors.items.items() if key.startswith('manual')}

    def place(self, anchor):
        r, (height, width) = anchor.rect, anchor.pixels.shape
        return Rect(r.x - self.bounds.x, r.y - self.bounds.y, width, height)

    def look(self, image):
        """Take the texts along if the page under them moved.

        Returns the ids whose text is not where it should be by now, or None
        when nothing scrolled and the usual check has to decide.
        """
        gray = gray_of(image)
        look = Look(image, gray, Prints(gray), time.monotonic())
        last, self.last = self.last, look
        if last is None or last.gray.shape != gray.shape:
            return None
        bands = movement(last.prints, look.prints)
        votes = {}
        for _, _, dy, rows, _ in bands:
            if dy:
                votes[dy] = votes.get(dy, 0) + rows
        if not votes:
            for key, anchor in self.anchors().items():
                if key in self.cut and seen(anchor.pixels, gray, self.place(anchor)) is None:
                    self.cut.discard(key)
            return None
        page, moves, missing = max(votes, key=votes.get), {}, set()
        for key, anchor in self.anchors().items():
            r, here = anchor.rect, self.place(anchor)
            steps = [dy for x0, x1, dy, _, _ in bands if dy and x0 < here.right and here.x < x1]
            steps = list(dict.fromkeys(sorted(steps, key=lambda dy: dy != page) + [page, 0]))
            step, rows = PageFollower.locate(anchor.pixels, here, gray, steps, min(here.h, 40))
            self.cut.discard(key)
            if rows is None:
                left = min(here.bottom + page, gray.shape[0]) - max(here.y + page, 0)
                if left < max(12, here.h // 2):  # Out of view, or nearly: nothing to confirm.
                    self.engine.anchors.items.pop(key, None)
                    self.engine.source_lost.emit(key)
                else:
                    missing.add(key)
                continue
            anchor.rect = Rect(r.x, r.y + step, r.w, r.h)
            top, bottom = rows
            cut = None if rows == (0, here.h) else (anchor.rect.y + top if top else None,
                                                    anchor.rect.y + bottom if bottom < here.h else None)
            if cut:
                self.cut.add(key)
            moves[key] = anchor.rect, cut
        if moves:
            self.engine.page_moved.emit(moves)
        return missing


class PageFollower:
    """Belongs to the engine's processing loop, like everything it changes."""

    def __init__(self, engine):
        self.engine = engine
        self.looks = {}
        self.screens = {}  # area -> the tiles of a screen as one unit, while its page moves
        self.misses = {}  # area -> (looks in a row that found no movement, time of the last, partly still)
        self.slid_at = float('-inf')
        self.changed = asyncio.Event()

    def clear(self):
        self.looks.clear()
        self.screens.clear()
        self.misses.clear()
        self.slid_at = float('-inf')

    @staticmethod
    def area(state):
        return state.get('outer') or state['bounds']

    def states(self, area):
        return [s for s in self.engine.zone_states.values()
                if 'scene' in s and 'bounds' in s and s.get('image') is not None and self.area(s) == area]

    def moving(self, seconds=.25):
        return time.monotonic() - self.slid_at < seconds

    async def run(self):
        """Look again as soon as the screen changes, and at every picture of a scroll."""
        engine, precise = self.engine, False
        winmm = ctypes.windll.winmm
        try:
            while engine.watch:
                moving = self.moving()
                if moving != precise:  # Waits are otherwise rounded up to 16 ms.
                    (winmm.timeBeginPeriod if moving else winmm.timeEndPeriod)(1)
                    precise = moving
                if moving:
                    await asyncio.sleep(.003)
                else:  # Set by Windows' change reports, or by the engine's regular checks.
                    self.changed.clear()
                    try:
                        await asyncio.wait_for(self.changed.wait(), .5)
                    except asyncio.TimeoutError:
                        continue
                if not engine.settings.overlay.follow_content or not engine.watch:
                    continue
                areas = {self.area(s) for s in engine.zone_states.values()
                         if 'scene' in s and 'bounds' in s and (s['scene'].segments or s.get('away'))}
                for area in areas:
                    if self.due(area):
                        self.look(area)
        except asyncio.CancelledError:
            raise
        except Exception:
            import logging
            logging.getLogger(__name__).exception('Following scrolled pages stopped')
        finally:
            if precise:
                winmm.timeEndPeriod(1)

    def due(self, area):
        """Pictures that keep changing without scrolling are looked at less often."""
        misses, at, page = self.misses.get(area, (0, 0, True))
        now = time.monotonic()
        if now - at > 1:
            return True
        small = area.w * area.h <= 800_000
        # (A page with a video on it may scroll any moment; a game does not.)
        # One look at a whole screen holds everything else up for about 15 ms.
        return now - at >= min((.06 if small else .1 if misses < 12 else .3) if page else (.12 if small else .5), .01 * 2 ** misses)

    def hopeful(self, area):
        """Whether a sudden large change may be a scroll: not in a full-screen game that kept changing."""
        misses, at, page = self.misses.get(area, (0, 0, True))
        return page or misses < 3 or area.w * area.h <= 800_000 or time.monotonic() - at > 1

    def look(self, area, fresh=0.0):
        """Compare the area with the last look. True when a page in it moved."""
        engine, last = self.engine, self.looks.get(area)
        if last is not None and time.monotonic() - last.at < fresh:
            return False
        try:
            frame, protected = engine._masked(engine.capture.capture(area).copy(), area)
        except OSError:
            return False
        if protected:  # Windows shows us our own overlays: rows cannot be compared.
            self.looks.pop(area, None)
            return False
        gray = gray_of(frame)
        now = time.monotonic()
        if last is None:
            last = self._as_read(area)
        look = self.looks[area] = Look(frame, gray, Prints(gray), now)
        if last is None or last.gray.shape != gray.shape or np.array_equal(last.prints.rows, look.prints.rows):
            return False
        bands = movement(last.prints, look.prints)
        if not any(band[2] for band in bands):
            misses, at, _ = self.misses.get(area, (0, 0, True))
            still = np.count_nonzero(last.prints.rows == look.prints.rows) >= .4 * look.prints.rows.size
            self.misses[area] = (misses + 1 if now - at < 1 else 1), now, still
            return False
        self.misses.pop(area, None)
        self.slid_at = now
        self.changed.set()  # Whoever noticed it: from now on every picture counts.
        states, moves = self.states(area), {}
        tiles = [state for state in states if state.get('core')]
        if tiles:
            self.looks[area] = last  # (The unit starts from the picture before this movement.)
            unit = self.screen(area, tiles)
            self.looks[area] = look
            votes = {}
            for _, _, dy, rows, _ in bands:
                if dy:
                    votes[dy] = votes.get(dy, 0) + rows
            page = max(votes, key=votes.get)
            unit['settled'] = unit['settled'][0], unit['settled'][1] + page
            unit['travel'] = unit.get('travel', 0) + page
            unit['slid_at'] = now
            unit['span'] = self._span(bands, page)
            still = any(dy == 0 and rows for _, _, dy, rows, _ in bands)
            for name in ('pending_dirty', 'aside'):
                moved = [Rect(r.x, r.y + page, r.w, r.h).intersect(area) for r in unit.get(name, [])]
                # (Merged, or every look would double the list.)
                unit[name] = engine.merge_areas([r for r in moved if r.w and r.h] + (unit.get(name, []) if still else []), area)
        for state in states:
            self._carry(state, area, look, bands, now, moves)
        if tiles:
            self._hand_over(tiles, area)
        if moves:
            engine.page_moved.emit(moves)
        return True

    def _as_read(self, area):
        """The area as it was when last scanned, to compare a first look with."""
        states = self.states(area)
        if len(states) != 1 or states[0].get('core'):
            return None  # (The tiles of a screen are scanned one by one.)
        gray = gray_of(states[0]['image'])
        return Look(states[0]['image'], gray, Prints(gray), 0.0)

    def view(self, state):
        """The state's own part of the last look as (picture, gray)."""
        area, bounds = self.area(state), state['bounds']
        look = self.looks.get(area)
        if look is None:
            return None, None
        x, y = bounds.x - area.x, bounds.y - area.y
        return look.frame[y:y + bounds.h, x:x + bounds.w], look.gray[y:y + bounds.h, x:x + bounds.w]

    # ------------------------------------------------------- one unit of Watch

    def _carry(self, state, area, look, bands, now, moves):
        engine, scene, bounds = self.engine, state['scene'], state['bounds']
        ox, oy = bounds.x - area.x, bounds.y - area.y
        core = state.get('core') or bounds
        mine = [b for b in bands if b[0] < core.right - area.x and core.x - area.x < b[1]]
        votes = {}
        for _, _, dy, rows, _ in mine:
            if dy:
                votes[dy] = votes.get(dy, 0) + rows
        if not votes:
            return
        page = max(votes, key=votes.get)
        mixed = len(votes) > 1 or any(dy == 0 and rows for _, _, dy, rows, _ in mine)
        before, travelled = state.get('settled') or (gray_of(state['image']), 0)
        state['settled'] = before, travelled + page
        state['travel'] = state.get('travel', 0) + page
        state['slid_at'] = now
        state['span'] = tuple(y - oy for y in self._span(mine, page))
        state['unsettled'] = True
        state['image'] = state['earlier'] = self.view(state)[0]
        for name in ('confirm_frame', 'verify_at', 'row_looks', 'text_rows', 'cut_rows'):
            state.pop(name, None)
        whole = Rect(0, 0, bounds.w, bounds.h)
        def along(rects, origin=(0, 0)):
            moved = [Rect(r.x, r.y + page, r.w, r.h).intersect(Rect(*origin, bounds.w, bounds.h)) for r in rects]
            return [r for r in moved if r.w and r.h] + (list(rects) if mixed else [])
        for name in ('pending_dirty', 'refine_dirty', 'aside'):
            if state.get(name):
                state[name] = engine.merge_areas(along(state[name], (bounds.x, bounds.y)), bounds)
        state['ocr_lines'] = [r for r in (Rect(r.x, r.y + page, r.w, r.h) for r in state.get('ocr_lines', []))
                              if r.intersect(whole).h >= r.h * .5]
        for segment in list(scene.segments.values()):
            if segment.pixels is None or segment.pixels.shape != (segment.rect.h, segment.rect.w):
                engine._retire_segment(state, segment.id)
                continue
            here = Rect(segment.rect.x + ox, segment.rect.y + oy, segment.rect.w, segment.rect.h)
            steps = [dy for x0, x1, dy, _, _ in bands if dy and x0 < here.right and here.x < x1]
            steps = list(dict.fromkeys(sorted(steps, key=lambda dy: dy != page) + [page, 0]))
            step, rows = self.locate(segment.pixels, here, look.gray, steps, segment.line_height)
            if rows is None:
                self._away(state, segment, page, moves)
                continue
            self._put(state, segment, step, rows)
            if segment.shown_key:
                moves[segment.id] = self.placement(segment, bounds)
        self._back(state, ox, oy, page, look.gray, moves)

    @staticmethod
    def _span(bands, page):
        spans = [span for _, _, dy, _, span in bands if dy == page]
        return min(a for a, _ in spans), max(b for _, b in spans)

    @staticmethod
    def at_edge(state, segment):
        """Text so close to where the page comes into view that more may follow."""
        first, last = state.get('span', (0, state['bounds'].h))
        return segment.rect.y < first + segment.line_height or segment.rect.bottom > last - segment.line_height

    @staticmethod
    def locate(pixels, here, gray, steps, line_height):
        """(how far a text moved, which of its rows show) or (0, None)."""
        part = None
        for dy in steps:
            rows = seen(pixels, gray, Rect(here.x, here.y + dy, here.w, here.h), line_height)
            if rows == (0, here.h):
                return dy, rows
            if rows and (part is None or rows[1] - rows[0] > part[1][1] - part[1][0]):
                part = dy, rows
        # Perhaps the same letters, and the pointer changed what is behind them.
        close = [(alike(pixels, gray, Rect(here.x, here.y + dy, here.w, here.h)), dy) for dy in steps]
        score, dy = max(close, key=lambda entry: entry[0])
        if score >= (.97 if part else .9):
            return dy, (0, here.h)
        return part or (0, None)

    def _put(self, state, segment, dy, rows):
        segment.view = None if rows == (0, segment.rect.h) else rows
        if dy:
            move_segment(segment, 0, dy)
            anchor = self.engine.anchors.items.get(segment.id)
            if anchor:
                r = anchor.rect
                anchor.rect = Rect(r.x, r.y + dy, r.w, r.h)
        verified, read = state.get('verified_rows', {}), state.get('ocr_rows', {})
        if segment.view:
            verified.pop(segment.id, None)
            read.pop(segment.id, None)
        elif dy:
            move = lambda e: (Rect(e[0].x, e[0].y + dy, e[0].w, e[0].h), e[1] + dy, e[2])
            for rows_read, change in ((verified, move), (read, lambda entry: (entry[0], move(entry[1])))):
                if segment.id in rows_read:
                    moved = rows_read[segment.id] = change(rows_read[segment.id])
                    if (moved[1] if rows_read is verified else moved[1][1]) < 0:
                        rows_read.pop(segment.id)  # Its margin is out of view.

    @staticmethod
    def placement(segment, bounds):
        """(rectangle on screen, first and last line of it that may be drawn)."""
        rect = Rect(bounds.x + segment.rect.x, bounds.y + segment.rect.y, segment.rect.w, segment.rect.h)
        if not segment.view:
            return rect, None
        top, bottom = segment.view
        return rect, (rect.y + top if top else None, rect.y + bottom if bottom < rect.h else None)

    def _away(self, state, segment, dy, moves):
        """Out of view. Its overlay is kept for when the page scrolls back."""
        engine = self.engine
        engine._cancel_segment(segment)
        engine.anchors.items.pop(segment.id, None)
        if not segment.is_shown:
            engine._retire_segment(state, segment.id)
            return
        state['scene'].remove(segment.id)
        for name in ('verified_rows', 'ocr_rows'):
            state.get(name, {}).pop(segment.id, None)
        move_segment(segment, 0, dy)
        segment.view = None
        away = state.setdefault('away', {})
        away[segment.id] = segment, True  # (Its place has just been worked out.)
        moves[segment.id] = None, None
        while len(away) > KEPT:
            self._forget(state, next(iter(away)))

    def _forget(self, state, identifier):
        state['away'].pop(identifier, None)
        self.engine.removed.emit(identifier)

    def _back(self, state, ox, oy, page, gray, moves):
        """Show text again that has come back into view, without reading it."""
        away, segments = state.get('away'), state['scene'].segments
        for identifier, (segment, new) in list((away or {}).items()):
            if new:
                away[identifier] = segment, False
                continue
            move_segment(segment, 0, page)
            here = Rect(segment.rect.x + ox, segment.rect.y + oy, segment.rect.w, segment.rect.h)
            if here.bottom <= 0 or here.y >= gray.shape[0]:
                continue
            rows = seen(segment.pixels, gray, here, segment.line_height)
            if rows is None:
                if here.y >= FAR and here.bottom <= gray.shape[0] - FAR:
                    self._forget(state, identifier)  # In full view, and it is something else now.
                continue
            if any(other.rect.overlap(segment.rect) >= .3 for other in segments.values()):
                self._forget(state, identifier)
                continue
            away.pop(identifier)
            segment.view = None if rows == (0, here.h) else rows
            segments[identifier] = segment
            moves[identifier] = self.placement(segment, state['bounds'])

    def hand_over(self, area):
        states = self.states(area)
        self._hand_over([state for state in states if state.get('core')], area)

    def _hand_over(self, states, area):
        """Give text that slid into another tile to the tile that owns it now."""
        for state in states:
            core = state.get('core')
            if core is None:
                continue
            bounds = state['bounds']
            for segment in list(state['scene'].segments.values()):
                rect = Rect(bounds.x + segment.rect.x, bounds.y + segment.rect.y, segment.rect.w, segment.rect.h).intersect(area)
                x, y = rect.x + rect.w // 2, rect.y + rect.h // 2
                if core.x <= x < core.right and core.y <= y < core.bottom:
                    continue
                owner = next((s for s in states if s.get('core') and s['core'].x <= x < s['core'].right
                              and s['core'].y <= y < s['core'].bottom), None)
                if owner is None or owner is state:
                    continue
                self.engine._cancel_segment(segment)  # It starts again from the new tile.
                state['scene'].remove(segment.id)
                for name in ('verified_rows', 'ocr_rows'):
                    state.get(name, {}).pop(segment.id, None)
                move_segment(segment, bounds.x - owner['bounds'].x, bounds.y - owner['bounds'].y)
                owner['scene'].segments[segment.id] = segment

    # -------------------------------------------------- reading what came into view

    def settle(self, unit, known=None):
        """Work out what is new since the last pass over a moving page.

        `unit` is a Watch area, or a whole screen of tiles (see `screen`).
        Returns whether its page has come to rest with nothing left to compare.
        """
        bounds, now = unit['bounds'], time.monotonic()
        self.look(self.area(unit), fresh=.02)
        image, gray = self.view(unit)
        before, travelled = unit['settled']
        if gray is None or gray.shape != before.shape:
            unit['preview'] = None
            unit.pop('settled')
            return False
        # Text comes into view at an edge, or from behind a bar there. What
        # changes elsewhere is mostly a video on the page: read that less often.
        first, last = unit.get('span', (0, bounds.h))
        first = first + travelled + FAR if travelled > 0 else 0
        last = last + travelled - FAR if travelled < 0 else bounds.h
        changes = page_changes(before, gray, travelled, (first, last))
        unit['settled'] = gray, 0
        unit['image'] = unit['earlier'] = image
        fresh = [r for r in changes if r.y < first or r.bottom > last] if travelled else changes
        at_rest = now - unit['slid_at'] >= .3  # From here on the usual Watch policy decides.
        aside = unit.setdefault('aside', [])
        aside += [Rect(bounds.x + r.x, bounds.y + r.y, r.w, r.h) for r in changes if r not in fresh]
        if len(aside) > 8:
            unit['aside'] = aside = self.engine.merge_areas(aside, bounds)
        if aside and (at_rest or now - unit['slid_at'] >= .04 and now - max(unit.get('aside_at', 0), unit.get('last_ocr', 0)) >= .7):
            fresh = fresh + [Rect(r.x - bounds.x, r.y - bounds.y, r.w, r.h) for r in aside]
            unit['aside'], unit['aside_at'] = [], now
        if not fresh:
            return not travelled and (at_rest or not aside) and now - unit['slid_at'] >= .05
        if known is None:
            known = [s.rect for s in unit['scene'].segments.values() if not s.view] + unit.get('ocr_lines', [])
        strips = []
        for r in fresh:
            r = Rect(r.x - 40, r.y - 24, r.w + 80, r.h + 48) if 'tiles' in unit else Rect(0, r.y - 24, bounds.w, r.h + 48)
            for line in known + known:  # Twice: a line may join two others.
                if r.intersect(line).w and r.intersect(line).h:
                    r = r.union(Rect(line.x - 6, line.y - 6, line.w + 12, line.h + 12))
            strips.append(Rect(bounds.x + r.x, bounds.y + r.y, r.w, r.h).intersect(bounds))
        pending = unit.get('pending_dirty', []) + strips
        if len(pending) > 8:  # Still only one strip of the page, not all of the screen.
            whole = pending[0]
            for r in pending:
                whole = whole.union(r)
            pending = [whole]
        unit['pending_dirty'] = self.engine.merge_areas(pending, bounds)
        unit['last_change'] = unit['last_visual_change'] = now
        return at_rest

    def screen(self, area, states):
        """The tiles of a screen as one unit: text wanders from tile to tile."""
        unit = self.screens.get(area)
        if unit is None:
            look = self.looks[area]
            before = look.gray.copy()
            for state in states:  # Each as it was last scanned.
                core, bounds = state['core'], state['bounds']
                part = state['image'][core.y - bounds.y:core.bottom - bounds.y, core.x - bounds.x:core.right - bounds.x]
                before[core.y - area.y:core.bottom - area.y, core.x - area.x:core.right - area.x] = gray_of(part)
            unit = self.screens[area] = {'bounds': area, 'outer': area, 'tiles': True, 'settled': (before, 0), 'pending_dirty': []}
        for state in states:
            for name in ('pending_dirty', 'refine_dirty'):
                for r in state.pop(name, None) or []:
                    if (r := r.intersect(state['core'])).w and r.h:
                        unit['pending_dirty'].append(r)
        return unit

    def relocate(self, state, image, travel, blocks, areas, lines):
        """Put a reading of an earlier picture where its text is by now."""
        self.look(self.area(state), fresh=.012)
        dy, bounds = state.get('travel', 0) - travel, state['bounds']
        latest, gray = self.view(state)
        if not dy or gray is None:
            return image, blocks, areas, lines
        old, kept = gray_of(image), []
        whole = Rect(0, 0, bounds.w, bounds.h)
        for block in blocks:
            r = block.rect
            sample = old[max(0, r.y):r.bottom, max(0, r.x):r.right]
            if sample.shape != (r.h, r.w):
                continue
            step = next((d for d in (dy, 0) if seen(sample, gray, Rect(r.x, r.y + d, r.w, r.h)) == (0, r.h)), None)
            if step is None:
                left = Rect(0, r.y + dy - 6, bounds.w, r.h + 12).intersect(whole)
                if left.h > r.h * .5:  # Cut by now, or changed: read what is left of it.
                    state['pending_dirty'] = self.engine.merge_areas(state.get('pending_dirty', []) + [
                        Rect(bounds.x, bounds.y + left.y, bounds.w, left.h)], bounds)
                continue
            if step:
                block.rect = Rect(r.x, r.y + step, r.w, r.h)
                if block.container:
                    c = block.container
                    block.container = Rect(c.x, c.y + step, c.w, c.h)
                block.icons = shifted(block.icons, 0, step)
                block._offset = (block._offset[0], block._offset[1] + step)
            kept.append(block)
        move = lambda rects: [r for r in (Rect(r.x, r.y + dy, r.w, r.h).intersect(whole) for r in rects) if r.w and r.h]
        return latest, kept, move(areas), move(lines)

    def without_cut(self, state, blocks, image):
        """Leave out what the reader saw of a text that the edge cuts.

        Its overlay shows the whole text and is cut at the same place; what is
        left of the words would make a worse translation.
        """
        gray = gray_of(image)
        for segment in list(state['scene'].segments.values()):
            if not segment.view:
                continue
            r, (top, bottom) = segment.rect, segment.view
            if seen(segment.pixels, gray, r, segment.line_height) is None:
                self.engine._retire_segment(state, segment.id)
                continue
            rest = Rect(r.x, r.y + top - 4, r.w, bottom - top + 8)
            blocks = [b for b in blocks if b.rect.overlap(rest) < .5]
        return blocks
