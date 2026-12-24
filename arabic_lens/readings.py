"""Telling "the same words, noisily re-read" from "different words now".

Over video or gameplay, Windows OCR returns a slightly different string on
almost every pass and no two captures have equal pixels. Exact comparisons
therefore never settle. The letters themselves stay put, so their strokes are
the evidence: they remain while the words remain, whatever moves behind them.
"""
import re

import cv2
import numpy as np

from .languages import is_arabic
from .models import Rect


def _strokes(gray, kernel, dark):
    return cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT if dark else cv2.MORPH_TOPHAT, kernel)


def ink_of(gray, line_height=0):
    """Letter strokes as [(mask, dark, limit, kernel size)], or None.

    Outlined subtitles have strong strokes of both kinds: a pale letter and its
    dark edge. The edge alone fills most of the line and would match any other
    words, so each strong kind is kept and must match by itself.
    """
    if gray is None or gray.size < 64:
        return None
    size = max(5, min(17, (line_height or min(gray.shape[0], 40)) // 2 | 1))
    kernel = np.ones((size, size), np.uint8)
    hats = [(_strokes(gray, kernel, dark), dark) for dark in (False, True)]
    levels = [float(np.percentile(hat, 97)) for hat, _ in hats]
    ink = []
    for (hat, dark), level in zip(hats, levels):
        limit = max(18.0, level * .5)
        mask = hat >= limit
        if level >= max(levels) * .6 and np.count_nonzero(mask) >= 16:
            ink.append((mask, dark, limit, size))
    return ink or None


def _ink_found(part, current):
    _, dark, limit, size = part
    found = (_strokes(current, np.ones((size, size), np.uint8), dark) >= limit * .6).astype(np.uint8)
    return cv2.dilate(found, np.ones((3, 3), np.uint8)) > 0


def ink_left(ink, current, line_height=0):
    """(overall, worst cell): share of these letter strokes still on screen.

    The worst cell catches one changed word inside a long line, which barely
    moves the overall share.
    """
    if not ink or current is None or ink[0][0].shape != current.shape:
        return 0.0, 0.0
    overall = worst = 1.0
    for part in ink:
        wanted = part[0]
        kept = wanted & _ink_found(part, current)
        overall = min(overall, np.count_nonzero(kept) / np.count_nonzero(wanted))
        height, width = wanted.shape
        cell = max(8, line_height or min(height, 40))
        rows, columns = max(1, round(height / cell)), max(1, round(width / cell))
        for row in range(rows):
            y0, y1 = height * row // rows, height * (row + 1) // rows
            for column in range(columns):
                x0, x1 = width * column // columns, width * (column + 1) // columns
                total = np.count_nonzero(wanted[y0:y1, x0:x1])
                if total >= 12:
                    worst = min(worst, np.count_nonzero(kept[y0:y1, x0:x1]) / total)
    return overall, worst


def refine_ink(ink, current):
    """Drop strokes that were scenery: letters are in every look at the line."""
    if not ink or current is None or ink[0][0].shape != current.shape:
        return ink
    refined = []
    for part in ink:
        mask = part[0] & _ink_found(part, current)
        if np.count_nonzero(mask) < max(16, np.count_nonzero(part[0]) * .5):
            return None
        refined.append((mask,) + part[1:])
    return refined


def ink_remains(ink, current, line_height=0):
    overall, worst = ink_left(ink, current, line_height)
    return overall >= .85 and worst >= .5


def find_ink(ink, gray, rect, reach):
    """Where these letter strokes are now, at most `reach` pixels away, or None.

    A label fixed to something in a game slides over the screen with the
    camera. Its letters keep their shape, so no reading is needed to follow it.
    """
    if not ink or gray is None or ink[0][0].shape != (rect.h, rect.w):
        return None
    x0, y0 = max(0, rect.x - reach), max(0, rect.y - reach)
    window = gray[y0:rect.bottom + reach, x0:rect.right + reach]
    if window.shape[0] < rect.h or window.shape[1] < rect.w:
        return None
    match = 0
    for mask, dark, limit, size in ink:
        found = (_strokes(window, np.ones((size, size), np.uint8), dark) >= limit * .6).astype(np.uint8)
        near, wanted = cv2.dilate(found, np.ones((3, 3), np.uint8)), mask.astype(np.float32)
        # The widened strokes forgive blur, the exact ones find the middle.
        score = sum(cv2.matchTemplate(part.astype(np.float32), wanted, cv2.TM_CCORR) for part in (near, found))
        # Strokes beside the cut edge look different inside a larger picture,
        # so this only proposes a place; the check below compares like with like.
        match = match + score / wanted.sum()
    _, _, _, (x, y) = cv2.minMaxLoc(match)
    place = Rect(x0 + x, y0 + y, rect.w, rect.h)
    overall, worst = ink_left(ink, gray[place.y:place.bottom, place.x:place.right])
    if overall < .88 or worst < .5 or _other_strokes(ink, gray, place) > .12:
        return None
    return place


def _other_strokes(ink, gray, place):
    """Strokes in and beside `place` that these words do not explain, as a
    share of their own: "him" also fits somewhere inside "Talk to Hannah"."""
    beside = round(place.h * .7)
    x0, x1 = max(0, place.x - beside), min(gray.shape[1], place.right + beside)
    area, most = gray[place.y:place.bottom, x0:x1], 0.0
    for mask, dark, limit, size in ink:
        known = np.zeros(area.shape, np.uint8)
        known[:, place.x - x0:place.x - x0 + place.w] = mask
        seen = _strokes(area, np.ones((size, size), np.uint8), dark) >= limit
        other = seen & (cv2.dilate(known, np.ones((5, 5), np.uint8)) == 0)
        most = max(most, np.count_nonzero(other) / np.count_nonzero(mask))
    return most


def stroke_match(reference, current, line_height=0):
    if reference is None or current is None or reference.shape != current.shape:
        return 0.0, 0.0
    return ink_left(ink_of(reference, line_height), current, line_height)


def background_moves(reference, current, line_height=0):
    """Whether the picture around the letters changed over most of the line.

    Someone editing a line on a still page changes a few letters and nothing
    else, so a different reading there is a real edit. Over moving scenery a
    different reading of intact strokes is OCR noise.
    """
    if reference is None or current is None or reference.shape != current.shape or not reference.size:
        return False
    height = max(8, line_height or min(reference.shape[0], 40))
    kernel = np.ones((max(5, min(17, height // 2 | 1)),) * 2, np.uint8)
    hats = np.maximum(_strokes(reference, kernel, False), _strokes(reference, kernel, True))
    letters = cv2.dilate((hats >= max(18.0, float(np.percentile(hats, 97)) * .4)).astype(np.uint8),
                         np.ones((5, 5), np.uint8)) > 0
    changed = np.abs(reference.astype(np.int16) - current.astype(np.int16)) > 8
    columns = max(1, round(reference.shape[1] / height))
    moving = counted = 0
    for column in range(columns):
        x0, x1 = reference.shape[1] * column // columns, reference.shape[1] * (column + 1) // columns
        around = ~letters[:, x0:x1]
        size = np.count_nonzero(around)
        if size < 12:
            continue
        counted += 1
        moving += np.count_nonzero(changed[:, x0:x1] & around) > size * .10
    return counted > 0 and moving >= counted * .5


def words_remain(reference, current, line_height=0):
    overall, worst = stroke_match(reference, current, line_height)
    return overall >= .85 and worst >= .5


ODD = re.compile(r'[^\x20-\x7e‘’“”–—…•·éèêçñ©®™°£€]')
MIXED = re.compile(r'[A-Za-z]\d|\d[A-Za-z]')
MIXED_OK = re.compile(r"\b\d+(?:st|nd|rd|th|x|k|m|s|am|pm|hp|xp|v|d|p|kg|km|cm|mm|ms)\b|\b[A-Z]{1,3}\d{1,4}\b|\bx\d+\b", re.I)


SHORT = set("""am an as at be by do go ha he hi hm if in is it me my no of oh ok on or ox so to
    tv uh um up us we ye yo mr ms dr hp xp mp vs ad id""".split())


def _arabic_quality(text):
    """No word list: real Arabic is made of ordinary-length runs of letters."""
    words = re.findall('[\u0621-\u064a]+', text)
    if not words:
        return 0.0
    total = sum(min(len(word), 8) for word in words)
    score = sum(min(len(word), 8) for word in words if 2 <= len(word) <= 14 or word == 'و') / total
    if re.search('[^\u0600-\u06ff\x20-\x7e“”«»–—…•·°£€]', text):
        score -= .25
    if re.search(r'(.)\1\1\1', text):
        score -= .25
    return max(0.0, score)


def quality(text):
    """0..1: how much a reading looks like real English rather than OCR noise."""
    from .text import plausible_word
    if is_arabic(text):
        return _arabic_quality(text)
    words = re.findall(r"[A-Za-z]+(?:['’][A-Za-z]+)?", text)
    if not words:
        return 0.0
    weight = total = 0
    long_words = sum(len(word) >= 3 for word in words)
    for index, word in enumerate(words):
        size = min(len(word), 8)
        total += size
        plain = word.replace('’', "'")
        if len(word) == 1:
            # "a", "I", or a key name inside an instruction ("Press F to").
            good = word in 'aAI' or (word.isupper() and long_words >= 2)
        elif len(word) == 2:
            good = word.casefold() in SHORT or (word.isupper() and len(words) >= 3)
        else:
            # A capitalised unknown word inside a sentence is usually a name.
            stem = re.fullmatch('([a-z]{4,})(?:ed|ing)', plain.casefold())  # "synced"
            good = (plausible_word(plain) or plausible_word(plain.split("'")[0]) or bool(stem) and plausible_word(stem[1])
                    or (len(words) >= 3 and index and word[0].isupper() and word[1:].islower()
                        and not re.search(r'[^aeiouy]{5}', word)))
        weight += size * good
    score = weight / total
    if ODD.search(text):
        score -= .25
    if MIXED.search(MIXED_OK.sub(' ', text)):
        score -= .25
    return max(0.0, score)


def believable(text):
    """Good enough to show straight away and correct in place if need be."""
    words = re.findall('[A-Za-z]{2,}|[\u0621-\u064a]{2,}', text)
    return bool(words) and quality(text) >= (.8 if len(words) >= 4 else .99)


def numbers(text):
    return re.findall(r'\d+(?:[.,:]\d+)*', text or '')


def worse_reread(old, new, old_key, new_key):
    """A noisier look at the same line; never someone typing or deleting."""
    return (believable(old) and quality(new) < quality(old) - .08 and same_line_reread(old_key, new_key)
            and not new_key.startswith(old_key) and not old_key.startswith(new_key))


def same_line_reread(old, new):
    """Two readings of one unchanged line, not a line that grew or was edited.
    Both are normalized keys. A changed number is never treated as noise."""
    from .scene import similarity
    if not old or not new or numbers(old) != numbers(new):
        return False
    return abs(len(old) - len(new)) <= max(3, len(old) * .2) and similarity(old, new) >= .72


def partial_reread(whole, part):
    """`part` is a cut-short or damaged look at a line already read as `whole`
    ("Keep target in center oi (he" of "keep target in center of the screen")."""
    if not whole or not part or len(part) >= len(whole):
        return False
    if part in whole:
        return True
    if len(part) < 5 or not set(numbers(part)) <= set(numbers(whole)):
        return False
    from difflib import SequenceMatcher
    matcher = SequenceMatcher(None, whole, part, autojunk=False)
    return sum(match.size for match in matcher.get_matching_blocks() if match.size >= 2) >= len(part) * .8


class Votes:
    """Readings of one line while its strokes stay in place."""

    def __init__(self):
        self.seen = {}

    def add(self, key, block):
        count, _, best = self.seen.get(key, (0, None, 0.0))
        self.seen[key] = (count + 1, block, best or quality(block.text))
        if len(self.seen) > 12:
            weakest = min((k for k in self.seen if k != key), key=lambda k: self._rank(k))
            self.seen.pop(weakest)

    def _rank(self, key):
        count, _, good = self.seen[key]
        return round(good, 1), count

    def winner(self, current):
        """The best reading; `current` is only displaced by a clearly better one."""
        best = max(self.seen, key=self._rank)
        if current in self.seen and best != current:
            good, count = self._rank(best)
            have, times = self._rank(current)
            if not (good > have + .05 or (good >= have and count > times)):
                return current
        return best

    def block(self, key):
        return self.seen[key][1]


def _plural(value):
    """Arabic counts nouns differently for 0, 1, 2, 3-10, 11-99 and hundreds."""
    if value <= 2:
        return value
    rest = value % 100
    return 'few' if 3 <= rest <= 10 else 'many' if rest >= 11 else 'other'


def swap_numbers(old_source, arabic, new_source):
    """Update only the digits of an existing translation ("Score 1,240" ->
    "Score 1,250") when nothing else changed; None when that is not safe."""
    old, new = numbers(old_source), numbers(new_source)
    if not old or len(old) != len(new) or old == new:
        return None
    pattern = r'\d+(?:[.,:]\d+)*'
    if re.sub(pattern, '#', old_source).casefold().split() != re.sub(pattern, '#', new_source).casefold().split():
        return None
    if sorted(numbers(arabic)) != sorted(old) or len(set(old)) != len(old):
        return None
    for before, after in zip(old, new):
        if re.sub(r'\d+', '#', before) != re.sub(r'\d+', '#', after) and not (
                re.fullmatch(r'[\d,]+', before) and re.fullmatch(r'[\d,]+', after)):
            return None
        if re.fullmatch(r'[\d,]+', before) and _plural(int(before.replace(',', ''))) != _plural(int(after.replace(',', ''))):
            return None
    changes = dict(zip(old, new))
    return re.sub(pattern, lambda match: changes.get(match.group(), match.group()), arabic)


def text_appeared(previous, current, known=(), before=None):
    """Whether line-shaped strokes that belong to no known line hold still.

    Subtitles, HUD labels and pop-ups stay fixed on screen while the scenery
    moves behind them. Comparing two captures therefore separates new text from
    moving grass or water for a fraction of the cost of an OCR pass.
    Strokes that an earlier picture `before` had already do not count.
    """
    if previous is None or current is None or previous.shape != current.shape:
        return True
    first, after, old = (image if image is None or image.ndim == 2 else cv2.cvtColor(
        image, cv2.COLOR_BGRA2GRAY if image.shape[2] == 4 else cv2.COLOR_BGR2GRAY) for image in (previous, current, before))
    kernel = np.ones((9, 9), np.uint8)
    # Pale letters and dark letters separately: together, the two halves of
    # outlined lettering melt into one solid bar that no longer looks like text.
    return any(_held_line(first, after, operation, kernel, known, old)
               for operation in (cv2.MORPH_TOPHAT, cv2.MORPH_BLACKHAT))


def _held_line(before, after, operation, kernel, known, old=None):
    held = (cv2.min(cv2.morphologyEx(before, operation, kernel),
                    cv2.morphologyEx(after, operation, kernel)) > 34).astype(np.uint8)
    if old is not None:
        held[cv2.dilate(cv2.morphologyEx(old, operation, kernel), np.ones((3, 3), np.uint8)) > 34] = 0
    height, width = held.shape
    for rect in known:
        held[max(0, rect.y - 4):min(height, rect.bottom + 4), max(0, rect.x - 6):min(width, rect.right + 6)] = 0
    joined = cv2.morphologyEx(held, cv2.MORPH_CLOSE, np.ones((3, 15), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(joined)
    for x, y, w, h, area in stats[1:]:
        if w < 24 or not 7 <= h <= 70 or w < h * 1.4:
            continue
        inside = held[y:y + h, x:x + w]
        if not .12 <= np.count_nonzero(inside) / (w * h) <= .75:
            continue
        glyphs = cv2.connectedComponentsWithStats(inside)[2][1:]
        if np.count_nonzero((glyphs[:, 4] >= 4) & (glyphs[:, 3] >= h * .35) & (glyphs[:, 2] < h * 2)) >= 3:
            return True
    return False
