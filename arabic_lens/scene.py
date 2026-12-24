"""OCR scene reconciliation for Watch zones and Quick selections.

Each OCR read of an area is the truth for that area. Previous segments are
matched to the newly read blocks: a growing or edited line keeps its identity
(typing), fragments absorbed into a longer line are retired (no ghosts), blocks
that are really gone are removed, and a segment OCR merely missed survives only
while its pixels are unchanged. Translation is requested once the text has
settled, so partially typed words are not translated on every keystroke.
"""
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re

import cv2
import numpy as np

from .anchors import VisualAnchors
from .icons import joined, lacks_only_icons, mark, same_icons, shifted, still_there
from .models import Rect, TextBlock
from .readings import (Votes, background_moves, believable, find_ink, ink_of, ink_remains, numbers, quality, refine_ink,
                       same_line_reread, words_remain, worse_reread)
from .languages import is_arabic
from .text import normalize, plausible_word

ENDS_PHRASE = re.compile(r'[.!?؟؛:;…"”\')\]]$')


def similarity(a, b):
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def text_related(a, b):
    """Same words being typed, edited or extended rather than new content."""
    if not a or not b:
        return False
    return a.startswith(b) or b.startswith(a) or a in b or b in a or similarity(a, b) >= .6


def _gray(image):
    if image is None or not image.size:
        return None
    if image.ndim == 2:
        return image
    return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY if image.shape[2] == 4 else cv2.COLOR_BGR2GRAY)


def crop(image, rect):
    if image is None:
        return None
    h, w = image.shape[:2]
    x0, y0 = max(0, rect.x), max(0, rect.y)
    x1, y1 = min(w, rect.right), min(h, rect.bottom)
    if x1 <= x0 or y1 <= y0:
        return None
    return image[y0:y1, x0:x1]


def first_line_height(block):
    line = getattr(block, '_last_line', None)
    height = block.rect.h
    if line is not None:
        height = min(height, line.rect.h)
    return max(8, height)


def blank(gray):
    """No strokes at all: whatever was read here is not text (any more)."""
    return gray is None or not gray.size or int(gray.max()) - int(gray.min()) < 12


def locate(segment, image):
    """Find a segment's unchanged pixels after vertical scrolling."""
    template = segment.pixels
    gray = _gray(image)
    if gray is None or template is None or template.size == 0:
        return None
    th, tw = template.shape
    x0 = max(0, segment.rect.x - 12)
    x1 = min(gray.shape[1], segment.rect.right + 12)
    strip = gray[:, x0:x1]
    if strip.shape[0] < th or strip.shape[1] < tw or template.std() < 3:
        return None
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(strip, template, cv2.TM_CCOEFF_NORMED))
    if score < .97:
        return None
    if not VisualAnchors.identical(strip[y:y + th, x:x + tw], template):
        return None
    return Rect(x0 + x, y, segment.rect.w, segment.rect.h)


@dataclass
class Segment:
    id: str
    block: TextBlock
    rect: Rect
    key: str
    changed: float
    confirmed: float
    line_height: int
    pixels: np.ndarray | None = None
    shown_key: str = ''
    shown_source: str = ''
    shown_arabic: str = ''
    shown_icons: tuple = ()
    icon_spots: tuple = ()  # Where its icons are, counted from its own corner.
    icon_misses: int = 0  # Consecutive reads without the icon seen before.
    votes: Votes | None = None  # Readings since the scenery behind it began moving.
    misses: int = 0  # Consecutive reads that did not find these words.
    doubted: str = ''  # A changed number seen once over moving scenery.
    heard: dict = field(default_factory=dict)  # wording -> (first read, last read, times)
    grown: float = float('-inf')  # When the wording last got longer (typing).
    ink: tuple | None = None  # (rect, strokes common to every read of these words)
    followed: float = float('-inf')  # When its words were last seen sliding over the screen.
    pending_key: str = ''
    seen_below: bool = False  # A read showed the area beneath its last line.
    view: tuple | None = None  # The rows still in view when a scroll cut it at the edge.
    task: object = None
    failures: int = 0
    retry_after: float = 0.0
    attempts: dict = field(default_factory=dict)

    @property
    def text(self):
        return self.block.text

    @property
    def is_shown(self):
        """Whether the overlay has these words, and these icons between them."""
        return self.key == self.shown_key and self.block.icons == self.shown_icons

    def icons_remain(self, image, still=False, corner=None):
        """Whether its icons are still drawn where they were cut out."""
        corner = corner or self.rect
        for icon, (dx, dy) in zip(self.block.icons, self.icon_spots):
            now = crop(image, Rect(corner.x + dx, corner.y + dy, icon.rect.w, icon.rect.h))
            before = icon.picture[:, :, :3]
            if now is None or now.shape[:2] != before.shape[:2]:
                return False
            if still and VisualAnchors.identical(_gray(now), _gray(before)) and still_there(icon, now):
                continue  # (The second look also sees a change of colour alone.)
            if still or not still_there(icon, now) and not words_remain(_gray(before), _gray(now), icon.rect.h):
                return False
        return len(self.icon_spots) == len(self.block.icons)

    def place_icons(self, icons, corner):
        self.icon_spots = tuple((icon.rect.x - corner.x, icon.rect.y - corner.y) for icon in icons)

    def with_known_icons(self, block, image):
        """The new reading, mended when it took a known icon for a letter.

        Reads differ over moving scenery. An icon that is still drawn there must
        not turn into "@" because one look at it went wrong.
        """
        if (self.block.icons and not block.icons and lacks_only_icons(mark(self.text, self.block.icons), block.text)
                and (self.icons_remain(image) or self.icons_remain(image, corner=block.rect))):
            block.text, block.icons = self.text, ()
        return block

    def finds_icons(self, block):
        """Whether this reading shows an icon where the known one has a letter."""
        return bool(block.icons and not self.block.icons and lacks_only_icons(mark(block.text, block.icons), self.text))

    def steady_icons(self, block, latest, same_words, image):
        """The icons to go with `block`, the wording chosen after this read.

        The first picture of an icon stays while the same one is on screen, so
        scenery shining through it does not redraw the overlay on every read.
        """
        seen = latest.icons if normalize(latest.text) == normalize(block.text) else ()
        old = self.block.icons
        if same_words and old:
            if seen and same_icons(old, seen):
                self.place_icons(seen, latest.rect)
                self.icon_misses = 0
                return old
            if not seen:
                if self.icons_remain(image):  # The line's own edges may have been read differently.
                    self.icon_spots = tuple((dx + self.rect.x - latest.rect.x, dy + self.rect.y - latest.rect.y)
                                            for dx, dy in self.icon_spots)
                    self.icon_misses = 0
                    return old
                self.icon_misses += 1
                if self.icon_misses < 2 or self.icons_remain(image, corner=latest.rect):
                    return old
        icons = seen if seen or same_words else block.icons
        self.place_icons(icons, latest.rect)
        self.icon_misses = 0
        return icons

    def remains(self, image):
        """Whether these words are still drawn here, whatever moved behind them."""
        if words_remain(self.pixels, _gray(crop(image, self.rect)), self.line_height):
            return True
        return self.ink is not None and ink_remains(self.ink[1], _gray(crop(image, self.ink[0])), self.line_height)

    def drifted(self, gray, reach=64):
        """Where these words slid to with moving scenery, or None."""
        if len(self.key.replace(' ', '')) < 4 or self.rect.h > self.line_height * 2.6:
            return None  # Too few letters to be sure, or a page of text.
        place, ink = self.ink or (self.rect, ink_of(self.pixels, self.line_height))
        found = find_ink(ink, gray, place, reach)
        if found is None:
            return None
        return Rect(self.rect.x + found.x - place.x, self.rect.y + found.y - place.y, self.rect.w, self.rect.h)

    def slide(self, rect, gray, now):
        """Take the place found by `drifted`, with a fresh sample from there."""
        if self.ink is not None:
            place = self.ink[0]
            self.ink = (Rect(place.x + rect.x - self.rect.x, place.y + rect.y - self.rect.y, place.w, place.h), self.ink[1])
        self.rect, self.followed = rect, now
        pixels = crop(gray, rect)
        if pixels is not None and pixels.shape == (rect.h, rect.w):
            self.pixels = pixels.copy()

    def remember_ink(self, image, same_words):
        """Keep only the strokes present in every look at the same words."""
        if same_words and self.ink is not None and abs(self.ink[0].x - self.rect.x) <= 3 and abs(self.ink[0].y - self.rect.y) <= 3:
            refined = refine_ink(self.ink[1], _gray(crop(image, self.ink[0])))
            if refined is not None:
                self.ink = (self.ink[0], refined)
                return
        ink = ink_of(self.pixels, self.line_height)
        self.ink = (self.rect, ink) if ink is not None else None

    def hear(self, key, now):
        first, _, times = self.heard.get(key, (now, now, 0))
        self.heard[key] = (first, now, times + 1)
        if len(self.heard) > 12:
            self.heard.pop(min((k for k in self.heard if k != key), key=lambda k: self.heard[k][1]))

    def agreed(self, now):
        """Whether separate recent reads returned exactly these words.

        Two reads that agree prove both the wording and that it is still on
        screen, which makes the settling delay and a third read redundant. A
        line that recently grew is being typed and keeps its delay.
        """
        first, last, times = self.heard.get(self.key, (now, now, 0))
        complete = len(self.key.split()) >= 3 or bool(ENDS_PHRASE.search(self.text.strip()))
        return (times >= 2 and last - first >= (.05 if complete else .18) and now - last <= .3
                and now - self.grown >= 1.0)


def settle_delay(text, base=.35):
    """Seconds a segment's words must stay unchanged before translation.

    Complete phrases translate quickly. A line that still ends mid-word (a
    fragment or a non-word) waits longer, because it is usually being typed.
    """
    stripped = text.strip()
    if is_arabic(stripped):
        # No word list for Arabic: a very short last word may still be growing.
        words = re.findall('[\u0621-\u064a]+', stripped)
        if sum(map(len, words)) <= 2:
            return max(base, .9)
        return base if ENDS_PHRASE.search(stripped) else max(base, .5)
    letters = re.findall(r'[A-Za-z]', stripped)
    if len(letters) <= 2:
        return max(base, .9)
    if ENDS_PHRASE.search(stripped):
        return base
    words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", stripped)
    last = words[-1] if words else ''
    if not last or (len(last) <= 2 and last.casefold() not in {'a', 'i', 'an', 'at', 'be', 'by', 'do', 'go', 'he',
            'if', 'in', 'is', 'it', 'me', 'my', 'no', 'of', 'oh', 'ok', 'on', 'or', 'so', 'to', 'up', 'us', 'we'}):
        return max(base, .8)
    if not plausible_word(last):
        return max(base, .75)
    return max(base, .5)


class TextScene:
    """Text segments of one Watch unit (zone or fullscreen tile) or Quick area.

    Coordinates are relative to the unit's capture bounds.
    """

    def __init__(self, prefix):
        self.prefix = prefix
        self.segments = {}
        self.sequence = 0

    def _new_id(self):
        self.sequence += 1
        return f'{self.prefix}{self.sequence}'

    @staticmethod
    def _score(segment, block):
        a, b = segment.rect, block.rect
        inter = a.intersect(b)
        overlap = inter.w * inter.h / max(1, min(a.w * a.h, b.w * b.h))
        height = min(segment.line_height, first_line_height(block))
        same_start = abs(a.x - b.x) <= max(10, height * .9) and abs(a.y - b.y) <= max(6, height * .6)
        key = normalize(block.text)
        related = text_related(segment.key, key)
        if overlap < .3 and not same_start:
            # Scrolling (chat, documents): the same words moved vertically in
            # the same column. Prefer the nearest such match.
            if (len(key) >= 3 and abs(a.x - b.x) <= max(12, height) and abs(a.h - b.h) <= max(6, height * .6)
                    and (key == segment.key or similarity(segment.key, key) >= .9)):
                return 1.2 + (.3 if key == segment.key else 0) - min(.9, abs(a.y - b.y) / 3000)
            # A label that slides with the scenery moves both ways at once.
            distance = max(abs(a.x - b.x), abs(a.y - b.y))
            if key == segment.key and len(key) >= 6 and distance <= 160 and segment.followed > float('-inf'):
                return 1.0 - distance / 400
            return 0.0
        if not related and not (same_start and overlap >= .3):
            return 0.0
        return overlap * .5 + (.6 if same_start else 0) + similarity(segment.key, key) + (.5 if related else 0)

    def split_by_history(self, blocks, offset=(0, 0)):
        """Keep known lines separate from newly written text next to them.

        One still frame cannot tell a manual newline from a word-wrapped
        continuation when the next line starts in lowercase. History can: if an
        existing segment is exactly the first lines of a new block, the writer
        added lines below it (word wrap would have moved its last word).
        `offset` converts block line rectangles to scene coordinates.
        """
        result = []
        for block in blocks:
            lines = getattr(block, '_lines', None) or []
            dx, dy = getattr(block, '_offset', offset)
            cut = None
            if len(lines) >= 2:
                for segment in self.segments.values():
                    if segment.rect.overlap(block.rect) < .3:
                        continue
                    for k in range(1, len(lines)):
                        if (segment.seen_below
                                and normalize(' '.join(line.text for line in lines[:k])) == segment.key):
                            cut = k
                            break
                        suffix = lines[k].rect
                        suffix = Rect(suffix.x + dx, suffix.y + dy, suffix.w, suffix.h)
                        if (suffix.overlap(segment.rect) >= .75
                                and normalize(' '.join(line.text for line in lines[k:])) == segment.key):
                            cut = k
                            break
                    if cut:
                        break
            if not cut:
                result.append(block)
                continue
            for part in (lines[:cut], lines[cut:]):
                rect = part[0].rect
                for line in part[1:]:
                    rect = rect.union(line.rect)
                rect = Rect(rect.x + dx, rect.y + dy, rect.w, rect.h)
                piece = TextBlock(part[0].text, rect, block.confidence,
                    block.standalone, block.container, icons=part[0].icons)
                for line in part[1:]:
                    piece.text, piece.icons = joined(piece, line)
                piece.icons = shifted(piece.icons, dx, dy)
                piece._lines = part
                piece._last_line = part[-1]
                piece._offset = (dx, dy)
                result.append(piece)
        return result

    @staticmethod
    def _seen_below(block, areas):
        """The read covered at least a line of space under this block, so a
        missing next line was really absent (not cut off by the read strip)."""
        height = first_line_height(block)
        return any(area.x <= block.rect.x and area.y <= block.rect.y
                   and area.bottom - block.rect.bottom >= height * 1.5 for area in areas)

    def in_areas(self, segment, areas):
        r = segment.rect
        for area in areas:
            inter = r.intersect(area)
            if inter.w * inter.h >= r.w * r.h * .5:
                return True
        return False

    def reconcile(self, blocks, areas, image, now, protected=()):
        """Apply one OCR read of `areas` (unit-relative). Returns changes.

        `protected` rectangles are covered by our own overlays when Windows
        cannot exclude them from capture: text beneath them is unknown, so a
        segment there is never removed merely because OCR could not see it.
        Returns (added, updated, moved, removed, replaced) id lists, where
        `replaced` are updated segments whose words changed entirely.
        """
        # Segments in the read areas, plus any that a freshly read block now
        # covers: OCR has just read those pixels too, so the block is the truth
        # there (a partly typed line beside its finished sentence is a ghost).
        candidates = [s for s in self.segments.values() if not s.view and (self.in_areas(s, areas)
                      or any(s.rect.overlap(block.rect) >= .5 for block in blocks))]
        pairs = []
        for segment in candidates:
            for index, block in enumerate(blocks):
                score = self._score(segment, block)
                if score > 0:
                    pairs.append((score, segment.id, index))
        pairs.sort(reverse=True)
        used_segments, used_blocks, matches = set(), set(), {}
        for score, segment_id, index in pairs:
            if segment_id in used_segments or index in used_blocks:
                continue
            used_segments.add(segment_id)
            used_blocks.add(index)
            matches[segment_id] = index
        added, updated, moved, removed, replaced = [], [], [], [], []
        for segment_id, index in matches.items():
            segment, block = self.segments[segment_id], blocks[index]
            block = segment.with_known_icons(block, image)
            key = normalize(block.text)
            if segment.rect != block.rect and key == segment.key and self._unmoved(segment, block, image):
                # The reader's box differs by a few pixels from look to look;
                # the letters did not move, so neither may the overlay.
                block = blocks[index] = self._placed(block, TextBlock(
                    block.text, segment.rect, block.confidence, block.standalone, block.container, icons=block.icons))
            if segment.rect != block.rect:
                shift = abs(segment.rect.x - block.rect.x) > 2 or abs(segment.rect.y - block.rect.y) > 2
                if shift and key == segment.key:
                    moved.append(segment_id)
            if (key != segment.key and segment.misses < 2 and believable(segment.text)
                    and quality(block.text) < quality(segment.text) - .35 and segment.remains(image)
                    and background_moves(segment.pixels, _gray(crop(image, segment.rect)), segment.line_height)):
                segment.misses += 1
                continue  # Scenery garbled this look; the letters themselves are intact.
            segment.misses = 0
            before, latest = segment.key, block
            segment.hear(key, now)
            if segment.finds_icons(block):
                # The same words, now with the picture recognized as one.
                if key != segment.key:
                    segment.key, segment.votes = key, None
                    updated.append(segment_id)
            elif self._vote(segment, block, key, image):
                block = segment.votes.block(segment.votes.winner(segment.key))
                key = normalize(block.text)
                if key != segment.key:
                    # A better reading of the same words. They have been on
                    # screen all along: do not restart the settling clock.
                    segment.key = key
                    updated.append(segment_id)
                block = self._placed(block, blocks[index])
            elif key != segment.key:
                if not text_related(segment.key, key):
                    replaced.append(segment_id)
                    segment.heard = {key: (now, now, 1)}
                elif len(key) > len(segment.key) and key.startswith(segment.key[:-1]):
                    segment.grown = now
                segment.key = key
                segment.changed = now
                segment.votes = None
                updated.append(segment_id)
            block.icons = segment.steady_icons(block, latest, key == before, image)
            segment.block = block
            segment.rect = block.rect
            segment.line_height = first_line_height(block)
            segment.confirmed = now
            segment.seen_below = self._seen_below(block, areas)
            segment.pixels = _gray(crop(image, block.rect))
            if segment.pixels is not None:
                segment.pixels = segment.pixels.copy()
            segment.remember_ink(image, segment.key == before)
        for segment in candidates:
            if segment.id in matches:
                continue
            absorbed = any(segment.rect.overlap(block.rect) >= .3 or (
                # The same words with slightly different bounds this time.
                abs(segment.rect.y - block.rect.y) <= segment.line_height * 1.5
                and segment.rect.x < block.rect.right and block.rect.x < segment.rect.right
                and text_related(segment.key, normalize(block.text))) for block in blocks)
            if not absorbed:
                covered = sum(segment.rect.intersect(p).w * segment.rect.intersect(p).h for p in protected)
                if covered >= segment.rect.w * segment.rect.h * .5:
                    continue  # Hidden beneath our own overlay: unknown, not gone.
                current = _gray(crop(image, segment.rect))
                if (segment.pixels is not None and current is not None and not blank(current)
                        and VisualAnchors.identical(current, segment.pixels)):
                    continue  # OCR missed unchanged pixels this pass.
                segment.misses += 1
                if segment.misses <= 3 and believable(segment.text) and segment.remains(image):
                    continue  # The letters are still there; the scenery confused OCR.
            removed.append(segment.id)
            del self.segments[segment.id]
        for index, block in enumerate(blocks):
            if index in used_blocks:
                continue
            pixels = _gray(crop(image, block.rect))
            segment = Segment(self._new_id(), block, block.rect, normalize(block.text), now, now,
                first_line_height(block), pixels.copy() if pixels is not None else None,
                seen_below=self._seen_below(block, areas))
            segment.place_icons(block.icons, block.rect)
            segment.hear(segment.key, now)
            segment.remember_ink(image, False)
            self.segments[segment.id] = segment
            added.append(segment.id)
        return added, updated, moved, removed, replaced

    def rejoined(self, blocks):
        """Blocks with the pieces of a known row put together again.

        Over moving scenery one look reads "Tag him" and the next "Tag", "him".
        Two pieces that make up the row as it was read before are that row, and
        rows that make up a known paragraph are that paragraph.
        """
        for segment in self.segments.values():
            if segment.rect.h >= segment.line_height * 1.6:
                blocks = self._same_paragraph(segment, blocks)
                continue
            if ' ' not in segment.key:
                continue
            row = [b for b in blocks if b.rect.h < segment.line_height * 1.8
                   and min(b.rect.bottom, segment.rect.bottom) - max(b.rect.y, segment.rect.y) >= .6 * min(b.rect.h, segment.rect.h)
                   and b.rect.x < segment.rect.right and segment.rect.x < b.rect.right]
            if len(row) != 2:
                continue
            left, right = sorted(row, key=lambda b: b.rect.x)
            key, end = normalize(f'{left.text} {right.text}'), normalize(right.text)
            if (not end or right.rect.x - left.rect.right > segment.line_height * (1.5 if key != segment.key else 4) or not segment.key.endswith(end)
                    or key != segment.key and not same_line_reread(segment.key, key)
                    or similarity(segment.key, key) <= similarity(segment.key, normalize(left.text))):
                continue
            box = left.rect.union(right.rect)
            whole = TextBlock(left.text, Rect(box.x, left.rect.y, box.w, left.rect.h), left.confidence,
                left.standalone, left.container, icons=left.icons)
            whole.text, whole.icons = joined(whole, right)
            if hasattr(left, '_offset'):
                whole._offset = left._offset
            blocks = [whole if b is left else b for b in blocks if b is not right]
        return blocks

    @staticmethod
    def _same_paragraph(segment, blocks):
        parts = [b for b in blocks if (seen := b.rect.intersect(segment.rect)).w * seen.h >= .7 * b.rect.w * b.rect.h]
        if len(parts) < 2:
            return blocks
        parts.sort(key=lambda b: (b.rect.y, b.rect.x))
        key = normalize(' '.join(b.text for b in parts))
        if key != segment.key and similarity(key, segment.key) < .9:
            return blocks
        first, lines, offset = parts[0], [], getattr(parts[0], '_offset', (0, 0))
        whole = TextBlock(first.text, first.rect, first.confidence, False, first.container, icons=first.icons)
        for part in parts:
            if part is not first:
                whole.text, whole.icons = joined(whole, part)
                whole.rect = whole.rect.union(part.rect)
            if getattr(part, '_offset', offset) == offset:
                lines += getattr(part, '_lines', None) or []
        whole._offset = offset
        if lines:
            whole._lines, whole._last_line = lines, lines[-1]
        return [whole if b is first else b for b in blocks if b is first or not any(b is part for part in parts)]

    @staticmethod
    def _unmoved(segment, block, image):
        a, b, slack = segment.rect, block.rect, max(4, segment.line_height * .6)
        if max(abs(a.x - b.x), abs(a.y - b.y), abs(a.right - b.right), abs(a.bottom - b.bottom)) > slack:
            return False
        current = _gray(crop(image, a))
        return (current is not None and segment.pixels is not None and not blank(current)
                and (np.array_equal(current, segment.pixels) or VisualAnchors.identical(current, segment.pixels)
                     or segment.remains(image)))

    @staticmethod
    def _placed(chosen, latest):
        """The chosen reading's words at the place the line was just seen."""
        if chosen is latest:
            return latest
        rect, line, whole, seen = latest.rect, first_line_height(latest), normalize(chosen.text), normalize(latest.text)
        if (chosen.rect.w > rect.w and max(rect.h, chosen.rect.h) < line * 1.6
                and len(whole) > len(seen) + 1 and whole.startswith(seen[:-1])):
            # This look lost the row's last word. The row still reaches that far:
            # the word alone must not pass for a text of its own.
            rect = Rect(rect.x, rect.y, chosen.rect.w, rect.h)
        result = TextBlock(chosen.text, rect, latest.confidence, latest.standalone, latest.container, icons=chosen.icons)
        for attribute in ('_last_line', '_lines', '_offset'):
            if hasattr(latest, attribute):
                setattr(result, attribute, getattr(latest, attribute))
        return result

    @staticmethod
    def _vote(segment, block, key, image):
        """Whether this read is another look at unchanged words over moving
        scenery; if so it is recorded as a vote instead of taken as an edit."""
        current = _gray(crop(image, segment.rect))
        if not worse_reread(segment.text, block.text, segment.key, key) and (
                segment.pixels is None or current is None
                or not background_moves(segment.pixels, current, segment.line_height) or not segment.remains(image)):
            return False
        if key != segment.key and not same_line_reread(segment.key, key):
            # A new number must be read twice before it replaces the old one.
            if numbers(key) != numbers(segment.key) and same_line_reread(
                    re.sub(r'\d', '0', segment.key), re.sub(r'\d', '0', key)) and segment.doubted != key:
                segment.doubted = key
                if segment.votes is None:
                    segment.votes = Votes()
                    segment.votes.add(segment.key, segment.block)
                return True
            return False
        if segment.votes is None:
            segment.votes = Votes()
            segment.votes.add(segment.key, segment.block)
        segment.doubted = ''
        segment.votes.add(key, block)
        return True

    def due(self, now, base=.35, limit=None, image=None):
        """Segments whose settled words have no translation shown or pending.

        With `image` (the latest capture), a segment whose pixels changed since
        OCR last read it is still being typed/edited and waits; a finished line
        above or below the one being typed is not held back.
        """
        ready = []
        for segment in self.segments.values():
            if not segment.key or segment.is_shown or segment.key == segment.pending_key:
                continue
            if segment.agreed(now) and now >= segment.retry_after:
                ready.append(segment)
                continue
            if image is not None and segment.pixels is not None:
                current = _gray(crop(image, segment.rect))
                if current is None or not (VisualAnchors.identical(current, segment.pixels)
                        or (believable(segment.text) and background_moves(segment.pixels, current, segment.line_height)
                            and segment.remains(image))):
                    found = locate(segment, image)
                    if found is None:
                        continue  # Being typed/edited: wait for the next read.
                    segment.rect = found  # Unchanged words that scrolled.
            if now < segment.retry_after:
                continue
            if now - segment.changed < settle_delay(segment.text, base):
                continue
            ready.append(segment)
        ready.sort(key=lambda s: (s.rect.y, s.rect.x))
        return ready[:limit] if limit is not None else ready

    def remove(self, segment_id):
        return self.segments.pop(segment_id, None)

    def clear(self):
        self.segments.clear()
