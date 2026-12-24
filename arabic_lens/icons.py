"""Pictures inside a line of text: a controller button, a key, a coin, an emoji.

"Press (d-pad) to use Binocular Mode" is one sentence with a picture in it. The
readers leave the picture out or take it for a stray letter. It is found here
from the words' rectangles and the pixels between them, cut out of the capture
and carried beside the text; the text itself stays free of placeholders, so
matching, voting and the ignore list work as before.

Whatever is not clearly a separate picture between or right after the words is
left alone: the line is then read and translated as if this module did not exist.
"""
import re
from dataclasses import dataclass, replace

import cv2
import numpy as np

from .languages import is_arabic
from .models import Rect, TextBlock

# One character stands for each picture while a line is joined or translated.
# They are private-use characters: no reader returns them, no font has them.
MARKS = ''.join(map(chr, range(0xE000, 0xE008)))
MARK = re.compile('[' + MARKS + ']')
# Symbols the recognizers return for round buttons, arrows and emoji.
PICTURE = re.compile('[©®™°¤§¶†‡※@\u2190-\u21ff\u2300-\u23ff\u2460-\u24ff\u25a0-\u27bf\u2b00-\u2bff\ufffd\U0001F000-\U0001FAFF\ufe0f]+')
# A button's own lettering ("E", "L2"), or what a round one is misread as.
KEY = re.compile('[A-Z0-9]|[b-hj-z]|[A-Z][0-9]{1,2}|[LRZ][TBSLR123]|TAB|ALT|ESC|DEL|CTRL')
SENTENCE_WORDS = frozenset('a an the to for and or of on in at with from by you your i my is are it this that will can when until while then if not'.split())


@dataclass(frozen=True, eq=False)
class Icon:
    place: int  # Letters of the text before it; spaces do not count.
    rect: Rect  # Where it was cut out, in the coordinates of its text block.
    picture: np.ndarray  # BGRA; alpha is 0 on the scenery around it.
    size: float  # Its height, measured in capital letters of its own line.
    over: int = 0  # How far it reaches above or below the words beside it.


# ---------------------------------------------------------------- text and place

def _letters(text):
    return len(re.sub(r'\s', '', text))


def mark(text, icons):
    """The text with one character standing in each icon's place."""
    if not icons:
        return text
    if len(icons) > len(MARKS):
        return text
    result, count, waiting = [], 0, sorted(enumerate(icons), key=lambda pair: pair[1].place)
    for word in re.split(r'(\s+)', text):
        while word.strip() and waiting and waiting[0][1].place <= count:
            index, icon = waiting.pop(0)
            if icon.place != count:
                return text  # The words changed since: do not guess a place.
            result.append(MARKS[index] + ' ')
        result.append(word)
        count += _letters(word)
    for index, icon in waiting:
        if icon.place != count:
            return text
        result.append(' ' + MARKS[index])
    return re.sub('([' + MARKS + ']) +(?=[.,!?;:،؛؟…](?:\\s|$))', r'\1', re.sub(' {2,}', ' ', ''.join(result))).strip()


def unmark(marked, icons):
    """(text, icons) of a marked text, whatever was joined or cut from it."""
    text, kept, last = '', [], 0
    for match in MARK.finditer(marked):
        text += marked[last:match.start()]
        kept.append(replace(icons[MARKS.index(match.group())], place=_letters(text)))
        last = match.end()
    return plain(marked), tuple(kept)


def plain(text):
    """A marked text as people would copy it: without the stand-ins."""
    if not MARK.search(text):
        return text
    return re.sub(r' +([.,!?;:،؛؟…])', r'\1', re.sub(' {2,}', ' ', MARK.sub(' ', text))).strip()


def joined(first, second, space=' '):
    """(text, icons) of two pieces of one text, each with .text and .icons."""
    before = _letters(first.text)
    return first.text + space + second.text, first.icons + tuple(
        replace(icon, place=icon.place + before) for icon in second.icons)


def shifted(icons, dx, dy):
    return tuple(replace(icon, rect=Rect(icon.rect.x + dx, icon.rect.y + dy, icon.rect.w, icon.rect.h)) for icon in icons)


# ------------------------------------------------------------- finding the pixels

@dataclass(frozen=True)
class _Word:
    text: str
    rect: Rect
    line: int  # Index of the recognized line it came from.


@dataclass(frozen=True)
class _Type:
    """The lettering of a row, measured from its own ink."""
    top: int
    base: int
    contrast: float

    @property
    def cap(self):
        return self.base - self.top


def _apart(region, rows):
    """(difference from the background, how uneven that background is).

    The background is judged only from the bands above and below the letters.
    """
    band = np.concatenate([region[:rows].reshape(-1, 3), region[-rows:].reshape(-1, 3)])
    ground = np.median(band, axis=0)
    uneven = float(np.percentile(np.abs(band - ground).max(axis=1), 80))
    return np.abs(region - ground).max(axis=2), uneven


def _cut(image, x0, y0, x1, y1):
    height, width = image.shape[:2]
    x0, y0, x1, y1 = max(0, int(x0)), max(0, int(y0)), min(width, int(x1)), min(height, int(y1))
    return image[y0:y1, x0:x1, :3].astype(np.int16), x0, y0


def _measure(image, words):
    """Capital height, baseline and contrast of the row's ordinary words."""
    tops, bases, contrasts = [], [], []
    for word in words[:6]:
        r = word.rect
        spare = max(3, round(r.h * .3))
        region, _, y0 = _cut(image, r.x, r.y - spare, r.right, r.bottom + spare)
        if region.shape[0] < 10 or region.shape[1] < 4:
            continue
        apart, uneven = _apart(region, max(2, spare // 2))
        contrast = float(np.percentile(apart, 96))
        if contrast < 40 or uneven > contrast * .5:
            continue
        ink = (apart > contrast * .5).astype(np.uint8)
        _, _, parts, _ = cv2.connectedComponentsWithStats(ink)
        rows = [(y, y + h) for x, y, w, h, area in parts[1:] if area >= 4 and h >= r.h * .25 and y > 0 and y + h < ink.shape[0]]
        if not rows:
            continue
        contrasts.append(contrast)
        if is_arabic(word.text):
            # Arabic has no capitals: most of the word's own height stands for one.
            tops.append(y0 + min(a for a, _ in rows)); bases.append(y0 + max(b for _, b in rows))
            continue
        if re.search('[A-Z0-9bdfhkl]', word.text):
            tops.append(y0 + min(a for a, _ in rows))
        if not re.search('[gjpqyQ,;@()]', word.text):
            bases.append(y0 + max(b for _, b in rows))
    if not tops or not bases:
        return None
    kind = _Type(round(float(np.median(tops))), round(float(np.median(bases))), float(np.median(contrasts)))
    return kind if kind.cap >= 7 else None


@dataclass(frozen=True)
class _Blob:
    rect: Rect
    whole: float  # Share of it that its largest connected part spans.
    mask: np.ndarray
    apart: np.ndarray
    limit: float


def _blobs(image, kind, left, right, most_uneven=1.0):
    """What is drawn between two words, or None when that is unclear.

    `left` and `right` are the words' edges as the reader gave them. They can
    be a third of a line off, so ink that continues a word belongs to it.
    Returns ([blobs], left ink edge, right ink edge).
    """
    cap = kind.cap
    reach, spare = round(cap * .9), round(cap * .6)
    region, x0, y0 = _cut(image, left - reach, kind.top - spare, right + reach, kind.base + spare)
    if region.shape[0] < cap * 1.8 or region.shape[1] < 6:
        return None
    apart, uneven = _apart(region, max(2, round(cap * .25)))
    limit = max(24.0, uneven * 1.5, kind.contrast * .3)
    if limit > kind.contrast * .6 or uneven > kind.contrast * most_uneven:
        return None  # Scenery as strong as the letters: nothing can be told apart.
    mask = (apart > limit).astype(np.uint8)
    _, labels, parts, _ = cv2.connectedComponentsWithStats(mask)
    height, width = mask.shape
    top, base = kind.top - y0, kind.base - y0
    seen = []
    for index, (x, y, w, h, area) in enumerate(parts[1:].tolist(), 1):
        if area < max(3, cap * .15):
            continue
        if y == 0 or y + h == height:
            if y + h > top + cap * .25 and y < base - cap * .25 and x0 + x < right and x0 + x + w > left:
                return None  # Runs through the row: an edge in the scenery, a table line.
            continue  # An underline, or the row above or below.
        seen.append((x, y, w, h, index))
    groups = []
    for part in sorted(seen):
        if groups and part[0] - max(p[0] + p[2] for p in groups[-1]) < max(2, cap * .1):
            groups[-1].append(part)
        else:
            groups.append([part])
    blobs = []
    for group in groups:
        x, y = min(p[0] for p in group), min(p[1] for p in group)
        w, h = max(p[0] + p[2] for p in group) - x, max(p[1] + p[3] for p in group) - y
        own = np.isin(labels[y:y + h, x:x + w], [p[4] for p in group])
        blobs.append(_Blob(Rect(x0 + x, y0 + y, w, h), max(p[2] * p[3] for p in group) / (w * h), own,
                           apart[y:y + h, x:x + w], limit))

    def continues(blob, gap):
        return gap < cap * .18 and blob.rect.h < cap * 1.18
    first, last, ink_left, ink_right = 0, len(blobs), left, right
    edge = None
    while first < last:
        r = blobs[first].rect
        if not (r.x <= x0 or r.x + r.w / 2 <= left or edge is not None and continues(blobs[first], r.x - edge)):
            break
        edge = ink_left = r.right
        first += 1
    edge = None
    while last > first:
        r = blobs[last - 1].rect
        if not (r.right >= x0 + width or r.x + r.w / 2 >= right or edge is not None and continues(blobs[last - 1], edge - r.right)):
            break
        edge = ink_right = r.x
        last -= 1
    return blobs[first:last], ink_left, ink_right


def _pictorial(blob, kind, lettered=False):
    """One drawing about as high as the line: not a letter, a dot or a dash."""
    r, cap = blob.rect, kind.cap
    if not cap * .7 <= r.h <= cap * 2.1 or not cap * .55 <= r.w <= cap * 5:
        return False
    if abs(r.y + r.h / 2 - (kind.top + kind.base) / 2) > cap * .3 or blob.mask.mean() < .1:
        return False
    if lettered:
        # The reader saw a letter here: it must stand in a frame of its own.
        return r.h >= cap * 1.18 and blob.whole >= .85
    if r.h <= cap * 1.15 and (r.w > cap * 2.2 or blob.whole < .8):
        return False  # As high as the letters and in pieces: a word nobody read.
    return blob.whole >= .5


def _picture(image, blob):
    """The blob's pixels; what lies outside its outline becomes see-through."""
    r = blob.rect
    around = Rect(r.x - 1, r.y - 1, r.w + 2, r.h + 2).intersect(Rect(0, 0, image.shape[1], image.shape[0]))
    mask = np.zeros((around.h, around.w), np.uint8)
    x, y = r.x - around.x, r.y - around.y
    mask[y:y + r.h, x:x + r.w] = blob.mask
    outlines, _ = cv2.findContours(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)),
                                   cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    # Everything within the outline belongs to it: the white of an eye, or the
    # dark middle of a round button.
    solid = cv2.drawContours(np.zeros_like(mask), outlines, -1, 255, cv2.FILLED).astype(np.float32)
    # The outermost pixels are half scenery. Let them fade as they do on screen.
    soft = np.zeros_like(solid)
    soft[y:y + r.h, x:x + r.w] = np.clip(blob.apart / (blob.limit * 1.6), 0, 1) * 255
    inner = cv2.erode(solid, np.ones((3, 3), np.uint8))
    alpha = np.where(inner > 0, 255, np.minimum(solid, np.maximum(soft, 90)))
    pixels = image[around.y:around.bottom, around.x:around.right, :3]
    return around, np.dstack([pixels, alpha.astype(np.uint8)]).copy()


def _between(image, kind, words, start, stop):
    """Icons between words[start] and words[stop], replacing any misread words
    in between; None when the pixels there are not clearly icons."""
    left, right = words[start].rect.right, words[stop].rect.x
    found = _blobs(image, kind, left, right)
    if not found:
        return None
    blobs, ink_left, ink_right = found
    misread, cap = words[start + 1:stop], kind.cap
    lettered = any(KEY.fullmatch(word.text) for word in misread)
    drawn = [blob for blob in blobs if _pictorial(blob, kind, lettered)]
    if not drawn or any(not any(blob.rect.x <= word.rect.x + word.rect.w / 2 <= blob.rect.right for blob in drawn) for word in misread):
        return None
    if len(drawn) < len(blobs):
        return None  # Something else is drawn here too, perhaps an unread word.
    # A picture in a sentence stands between its words like a word does. In a
    # row of buttons or table columns it belongs to one side only.
    before, after = drawn[0].rect.x - ink_left, ink_right - drawn[-1].rect.right
    if min(before, after) < 0 or max(before, after) > cap * 1.15 or max(before, after) > 3 * min(before, after) + cap * .3:
        return None
    if any(b.rect.x - a.rect.right > cap * .9 for a, b in zip(drawn, drawn[1:])):
        return None
    return drawn


def _after(image, kind, word, stop):
    """Icons that follow the last word closely, on an even background only."""
    cap = kind.cap
    right = min(word.rect.right + round(cap * 9), stop, image.shape[1] - round(cap * .4) - 1)
    if right - word.rect.right < cap:
        return None
    found = _blobs(image, kind, word.rect.right, right, most_uneven=.06)
    if not found:
        return None
    blobs, edge, _ = found
    drawn = []
    for blob in blobs:
        if blob.rect.x - edge > cap * .9:
            break
        if not _pictorial(blob, kind):
            return None
        drawn.append(blob)
        edge = blob.rect.right
    return drawn or None


def _rows(lines):
    """Recognized lines side by side on one row, each row from left to right."""
    rows = []
    for index in sorted(range(len(lines)), key=lambda i: lines[i].rect.x):
        r = lines[index].rect
        for row in rows:
            last = lines[row[-1]].rect
            low, high = sorted((r.h, last.h))
            level = min(r.bottom, last.bottom) - max(r.y, last.y) > .6 * low and high < 2.2 * low
            if level and -low * .5 < r.x - last.right < high * 6:
                row.append(index)
                break
        else:
            rows.append([index])
    return rows


def _located(line, index):
    """The line's words with their rectangles, or None when they are unknown."""
    r = line.rect
    if not line.words or r.w < 4:
        return None
    return [_Word(text, Rect(r.x + round(a * r.w), r.y, max(1, round((b - a) * r.w)), r.h), index) for text, a, b in line.words]


def _suspicious(word):
    return bool(PICTURE.fullmatch(word.text) or KEY.fullmatch(word.text))


def _sentence(words):
    """A phrase rather than separate labels that happen to share a row."""
    texts = [word.text for word in words]
    if any(is_arabic(text) for text in texts):
        return len(texts) >= 3
    return len(texts) >= 5 or len(texts) >= 2 and any(text.casefold().strip('.,!?:;') in SENTENCE_WORDS for text in texts)


def find_icons(image, lines, moving=False):
    """Recognized lines with the pictures that belong to their sentences.

    Lines without icons are returned as the same objects. Pieces of a row join
    where a picture was all that kept them apart.
    """
    result, gone, added = list(lines), set(), []
    for row in _rows(lines):
        words = [word for index in row for word in _located(lines[index], index) or ()]
        if not words:
            continue
        height = float(np.median([word.rect.h for word in words]))
        solid = [i for i, word in enumerate(words) if not _suspicious(word)]
        wide = lambda a, b: words[b].rect.x - words[a].rect.right > .7 * height
        spans = [(a, b) for a, b in zip(solid, solid[1:]) if b - a > 1 or wide(a, b)]
        # A row can hold several lines; each may end with an icon.
        ends = [] if moving else [i for i in solid if i == solid[-1] or words[i].line != words[i + 1].line]
        if not solid or not (spans or ends):
            continue
        kind = None
        places = {}
        while spans:
            a, b = spans.pop()
            near = sorted((words[i] for i in solid), key=lambda w: abs(w.rect.x - words[a].rect.right))
            kind = kind or _measure(image, near)
            if kind is None:
                break
            icons = _between(image, kind, words, a, b)
            if icons:
                places[a] = (b, icons)
            elif b - a > 1:
                # Real letters after all. A picture may still stand beside them.
                solid = sorted(solid + list(range(a + 1, b)))
                spans += [(i, i + 1) for i in range(a, b) if wide(i, i + 1)]
        chain = [solid[0]]
        chains = []
        for a, b in zip(solid, solid[1:]):
            # Windows OCR starts a new line at a change of colour, too.
            together = words[a].line == words[b].line or a in places or (
                places and words[b].rect.x - words[a].rect.right < .6 * height)
            if together:
                chain.append(b)
            else:
                chains.append(chain)
                chain = [b]
        chains.append(chain)
        for chain in chains:
            texts = [words[i] for i in chain]
            if not _sentence(texts):
                continue
            final = None
            if chain[-1] in ends:
                kind = kind or _measure(image, sorted(texts, key=lambda w: abs(w.rect.x - texts[-1].rect.x)))
                following = next((words[i].rect.x for i in solid if i > chain[-1]), image.shape[1])
                final = kind and _after(image, kind, words[chain[-1]], following)
            inner = {a: places[a] for a in chain if a in places}
            if not inner and not final:
                continue
            block = _rebuilt(image, kind, lines, words, chain, inner, final)
            if block is not None:
                gone.update(words[i].line for i in chain)
                added.append((min(words[i].line for i in chain), block))
    if not added:
        return lines
    for index, block in added:
        result[index] = block
    return [line for index, line in enumerate(result) if index not in gone or any(line is block for _, block in added)]


def _rebuilt(image, kind, lines, words, chain, inner, final):
    """One line made of the chain's words and its icons, or None if the text of
    a piece was repaired since and no longer matches its words."""
    from .text import clean_source_text, repair_reading
    icons, tokens, pieces = [], [], []

    def add(blobs):
        for blob in blobs:
            rect, picture = _picture(image, blob)
            over = max(0, min(words[i].rect.y for i in chain) - rect.y, rect.bottom - max(words[i].rect.bottom for i in chain))
            icons.append(Icon(0, rect, picture, rect.h / kind.cap, over))
            tokens.append(MARKS[len(icons) - 1])

    count = sum(len(blobs) for _, blobs in inner.values()) + len(final or ())
    if count > len(MARKS):
        return None
    first, last = chain[0], chain[-1]
    taken = {i for a, (b, _) in inner.items() for i in range(a + 1, b)}
    used = {words[i].line for i in chain}
    for index in used:
        line = lines[index]
        if line.text != repair_reading(clean_source_text(' '.join(text for text, _, _ in line.words))):
            return None
    for i, word in enumerate(words):
        if word.line in used and i not in taken:
            tokens.append(word.text)
            pieces.append(word.rect)
        if i in inner:
            add(inner[i][1])
    if final:
        add(final)
    text, icons = unmark(repair_reading(clean_source_text(' '.join(tokens))), icons)
    if len(icons) != count:
        return None
    pieces += [icon.rect for icon in icons]
    left, right = min(r.x for r in pieces), max(r.right for r in pieces)
    whole = [lines[index] for index in sorted(used, key=lambda i: lines[i].rect.x)]
    containers = {line.container for line in whole}
    top, bottom = min(line.rect.y for line in whole), max(line.rect.bottom for line in whole)
    return TextBlock(text, Rect(left, top, right - left, bottom - top), whole[0].confidence, False,
                     containers.pop() if len(containers) == 1 else None, icons=icons)


# -------------------------------------------------------------- the same picture?

def _sample(picture):
    small = cv2.resize(picture, (20, 20), interpolation=cv2.INTER_AREA).astype(np.float32)
    alpha = small[:, :, 3:] / 255
    return small[:, :, :3] * alpha + 110 * (1 - alpha)


def same_picture(a, b):
    """Whether two looks at one place show the same icon, whatever is behind it."""
    (ah, aw), (bh, bw) = a.picture.shape[:2], b.picture.shape[:2]
    if abs(aw / ah - bw / bh) > .25 * max(aw / ah, bw / bh) or abs(a.size - b.size) > .4 * max(a.size, b.size):
        return False
    return float(np.abs(_sample(a.picture) - _sample(b.picture)).mean()) < 22


def same_icons(old, new):
    return len(old) == len(new) and all(a.place == b.place and same_picture(a, b) for a, b in zip(old, new))
