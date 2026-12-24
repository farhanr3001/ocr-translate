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
# "Hold (LT) to" with little room around the button comes back as "Hold@to".
GLUED = re.compile("([A-Za-z'’]{2,})(" + PICTURE.pattern + ')([A-Za-z]*[.,!?]?)')
# A key's lettering glued on: "PressCTR to", "Press ESand", "pressr".
RUN_ON = (re.compile('([A-Za-z]+[a-z])([A-Z0-9]{1,5})'), re.compile('([A-Z0-9]{1,4})([a-z]{2,})'),
          re.compile(r'((?i:press|holding|hold|tap|click|push|hit|use))(\w{1,4})'),
          re.compile('((?i:space|tab|ctrl|alt|esc|shift|enter))((?i:to|or|and))'))
# An emoji read into the number before it: "at 8D". Units are left alone.
COUNTED = re.compile(r'(\d{1,3})(?!(?i:am|pm|st|nd|rd|th|k|m|s|h|x|v|p|cm|mm|km|kg|gb|mb|hz|px|hp|xp|mp|up|in|ft|lb|oz)$)([A-Za-z]{1,2})')
# A button's own lettering ("E", "L2"), or what a round one is misread as.
KEY = re.compile('[A-Za-z0-9]|[A-Z][0-9]{1,2}|[LRZ][TBSLR123]|(?i:tab|alt|esc|del|ctrl|shift|space|enter)')
# Numbers and punctuation stand for themselves: "(5)", "250", "&", "...".
ORDINARY = re.compile(r'[\W\d]*\d[\W\d]+|[\W\d]+\d[\W\d]*|[&+/\-=–—.,:;!?…"\'‘’“”%$£€#*•·<>()،؛؟]+')
TALL = re.compile('[A-Z0-9bdfhkl]')
BUTTON_VERB = re.compile('press|hold|holding|tap|click|push|hit|use', re.I)
# Before a single sign these ask for a button as well: "Turn (stick) to".
PROMPT_VERB = re.compile(BUTTON_VERB.pattern + '|pressing|tapping|clicking|using|turn|rotate|move|pull', re.I)
# What an emoji without letters in it is read as. A look at the ink decides.
# (Not "%": in a coloured row of statistics it is as good as a drawing.)
STRAY = re.compile('[*"“”‘’\'«»•·…^.,]{1,3}')
SHORT_WORDS = frozenset('ad ah am an as at be by do eh ex go gg ha he hi hm if in is it la lo ma me mr ms my no of oh ok on op or ow ox pa re sh so to tv uh um up us vs we ya ye yo'.split())
SENTENCE_WORDS = frozenset('a an the to for and or of on in at with from by you your i my is are it this that will can when until while then if not'.split())


@dataclass(frozen=True, eq=False)
class Icon:
    place: int  # Letters of the text before it; spaces do not count.
    rect: Rect  # Where it was cut out, in the coordinates of its text block.
    picture: np.ndarray  # BGRA; alpha is 0 on the scenery around it.
    size: float  # Its height, measured in capital letters of its own line.
    above: int = 0  # How far it reaches out of its text block at the top
    below: int = 0  # and at the bottom.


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
        inside = waiting[0][1].place - count if waiting else 0
        if 0 < inside < len(word) and not re.search(r'\w', word[inside:]):
            # "holding (F2)." keeps its full stop behind the picture.
            result.append(word[:inside] + ' ' + MARKS[waiting.pop(0)[0]] + word[inside:])
        else:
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
    if not first.icons and not second.icons:
        return first.text + space + second.text, ()
    before, under = _letters(first.text), second.rect.y >= first.rect.bottom - .5 * second.rect.h
    return first.text + space + second.text, tuple(
        replace(icon, below=0) if under else icon for icon in first.icons) + tuple(
        replace(icon, place=icon.place + before, above=0 if under else icon.above) for icon in second.icons)


def shifted(icons, dx, dy):
    return tuple(replace(icon, rect=Rect(icon.rect.x + dx, icon.rect.y + dy, icon.rect.w, icon.rect.h)) for icon in icons)


# ------------------------------------------------------------- finding the pixels

@dataclass(frozen=True)
class _Word:
    text: str
    rect: Rect
    line: int  # Index of the recognized line it came from.
    glued: bool = False  # Was read as one word with the one before it.


@dataclass(frozen=True)
class _Type:
    """The lettering of a row, measured from its own ink."""
    top: int
    base: int
    contrast: float
    tinted: bool = False  # Whether the letters themselves are in a strong colour.

    @property
    def cap(self):
        return self.base - self.top


def _apart(region, rows):
    """(difference from the background, how uneven that background is).

    The background is judged only from the bands above and below the letters.
    """
    band = np.concatenate([region[:rows].reshape(-1, 3), region[-rows:].reshape(-1, 3)])
    if len(band) > 6000:
        band = band[::len(band) // 3000 | 1]  # Large type: enough to know a background by.
    ground = np.sort(band, axis=0)[len(band) // 2]
    return _most(region - ground), _share(_most(band - ground), .8)


def _most(change):
    """The largest change among the three colours."""
    change = np.abs(change)
    return np.maximum(np.maximum(change[..., 0], change[..., 1]), change[..., 2])


def _share(values, share):
    """np.percentile without its overhead, which was most of the search."""
    values = values.ravel()
    place = int(share * (len(values) - 1))
    return float(np.partition(values, place)[place])


def _chroma(region, where):
    """How colourful the ink is. The coloured edges of smoothed Windows
    lettering cancel out over three pixels."""
    if not where.any():
        return 0.0
    even = cv2.blur(region.astype(np.float32), (3, 1))[where]
    return _share(np.maximum(np.maximum(even[:, 0], even[:, 1]), even[:, 2]) - np.minimum(np.minimum(even[:, 0], even[:, 1]), even[:, 2]), .5)


def _cut(image, x0, y0, x1, y1):
    height, width = image.shape[:2]
    x0, y0, x1, y1 = max(0, int(x0)), max(0, int(y0)), min(width, int(x1)), min(height, int(y1))
    return image[y0:y1, x0:x1, :3].astype(np.int16), x0, y0


def _measure(image, words):
    """Capital height, baseline and contrast of the row's ordinary words."""
    tops, lower, bases, contrasts, tints = [], [], [], [], []
    near = words[:4]
    if sum(bool(TALL.search(word.text)) for word in near) < 2:
        # Beside "me" and "a" alone an ordinary letter would look like a tall one.
        near = sorted(words[:8], key=lambda word: not TALL.search(word.text))[:4]
    for word in near:
        r = word.rect
        spare = max(3, round(r.h * .3))
        region, _, y0 = _cut(image, r.x, r.y - spare, r.right, r.bottom + spare)
        if region.shape[0] < 10 or region.shape[1] < 4:
            continue
        apart, uneven = _apart(region, max(2, spare // 2))
        contrast = _share(apart, .96)
        if contrast < 40 or uneven > contrast * .5:
            continue
        ink = (apart > contrast * .5).astype(np.uint8)
        _, _, parts, _ = cv2.connectedComponentsWithStats(ink)
        rows = [(y, y + h) for x, y, w, h, area in parts[1:] if area >= 4 and h >= r.h * .25 and y > 0 and y + h < ink.shape[0]]
        if not rows:
            continue
        contrasts.append(contrast)
        if not tints:
            tints.append(_chroma(region, apart > contrast * .7))
        if is_arabic(word.text):
            # Arabic has no capitals: most of the word's own height stands for one.
            tops.append(y0 + min(a for a, _ in rows)); bases.append(y0 + max(b for _, b in rows))
            continue
        if TALL.search(word.text):
            tops.append(y0 + min(a for a, _ in rows))
        elif re.search('[ijt]', word.text):
            lower.append(y0 + min(a for a, _ in rows))  # Nearly as high.
        if not re.search('[gjpqyQ,;@()]', word.text):
            bases.append(y0 + max(b for _, b in rows))
    tops = tops or lower
    if not tops or not bases:
        return None
    # Of two the higher one, as a missed ascender is likelier than scenery that
    # touches a word; of more the middle one.
    kind = _Type(int(sorted(tops)[(len(tops) - 1) // 2]), round(float(np.median(bases))), float(np.median(contrasts)),
                 tints[0] > 45)
    return kind if kind.cap >= 7 else None


@dataclass(frozen=True)
class _Blob:
    rect: Rect
    whole: float  # Share of it that its largest connected part spans.
    mask: np.ndarray
    apart: np.ndarray
    limit: float
    coloured: bool = False  # In strong colours, unlike lettering.
    quiet: bool = False  # On a ground without any scenery.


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
        inside = labels[y:y + h, x:x + w]
        own = inside == group[0][4] if len(group) == 1 else np.isin(inside, [p[4] for p in group])
        strong = not kind.tinted and h >= cap * .72 and uneven < kind.contrast * .1
        blobs.append(_Blob(Rect(x0 + x, y0 + y, w, h), max(p[2] * p[3] for p in group) / (w * h), own,
                           apart[y:y + h, x:x + w], limit,
                           strong and _chroma(region[y:y + h, x:x + w], own) > 70,
                           uneven < kind.contrast * .03))

    def continues(blob, gap):
        return gap <= max(2, cap * .18) and blob.rect.h < cap * 1.18
    first, last, ink_left, ink_right = 0, len(blobs), left, right
    edge = None
    while first < last:
        r = blobs[first].rect
        if not (r.x <= x0 or r.x + r.w / 2 <= left + cap * .15 or edge is not None and continues(blobs[first], r.x - edge)):
            break
        edge = ink_left = r.right
        first += 1
    edge = None
    while last > first:
        r = blobs[last - 1].rect
        if not (r.right >= x0 + width or r.x + r.w / 2 >= right - cap * .15 or edge is not None and continues(blobs[last - 1], edge - r.right)):
            break
        edge = ink_right = r.x
        last -= 1
    return blobs[first:last], ink_left, ink_right


def _reading_height(text):
    """How tall these characters are in print, in capital letters."""
    if re.search(r'[()\[\]{}|]', text):
        return 1.3
    if re.search('[Qgjpqy]', text):
        return 1.3  # With what hangs below the line.
    return .75 if re.fullmatch('[acemnorsuvwxz.,]+', text) else 1.0


def _closed(mask):
    """Whether a line runs all around it."""
    height, width = mask.shape
    rows, columns = mask[round(height * .25):round(height * .75)], mask[:, round(width * .25):round(width * .75)]
    near_y, near_x = max(2, round(height * .22)), max(2, round(width * .22))
    sides = (rows[:, :near_x].any(axis=1), rows[:, -near_x:].any(axis=1),
             columns[:near_y].any(axis=0), columns[-near_y:].any(axis=0))
    return all(side.size and side.mean() >= .9 for side in sides)


def _middle(pixels, edge):
    height, width = pixels.shape
    y, x = round(height * edge), round(width * edge)
    return pixels[y:max(y + 1, height - y), x:max(x + 1, width - x)]


def _framed(mask):
    """A line all around it with something drawn inside."""
    return _closed(mask) and bool(_middle(mask, .36).any())


def _not_printed(blob):
    """Whether a ring read as "O" is a drawing: a button's lettering in it, or
    the keys of a mouse. A printed O is empty and the same on all sides."""
    if blob.mask.mean() > .62 or not _closed(blob.mask):
        return False
    ink = np.where(blob.mask, blob.apart, 0) / max(1.0, float(np.percentile(blob.apart[blob.mask], 90)))
    if _middle(ink, .3).max() > .5:
        return True
    height, width = ink.shape
    corners = [ink[round(height * a):round(height * b), round(width * c):round(width * d)].mean()
               for a, b in ((.2, .45), (.55, .8)) for c, d in ((.2, .48), (.52, .8))] if min(height, width) >= 8 else [0]
    return max(corners) - min(corners) > .25


def _pictorial(blob, kind, read=(), prompt=False):
    """One drawing about as high as the line: not a letter, a dot or a dash.

    `read` are the characters the reader saw in it. They were real unless the
    ink contradicts them: a frame around them, or a filled shape. After "press"
    a single sign is a button, after a number a coin (`prompt`), so less
    evidence will do: a printed letter taken for its key still shows that letter.
    """
    r, cap, fill = blob.rect, kind.cap, blob.mask.mean()
    disc = fill >= .75  # A filled button may be a little smaller than the letters.
    low = .72 if blob.coloured and fill >= .6 else .7 if disc else .8
    if not cap * low <= r.h <= cap * 2.1 or not cap * .55 <= r.w <= cap * 5.5:
        return False
    if abs(r.y + r.h / 2 - (kind.top + kind.base) / 2) > cap * .3 or fill < .1:
        return False
    solid = blob.whole >= .85 and (fill >= .62 and r.w >= cap * .8 or disc and r.w >= cap * .65)
    framed = blob.whole >= .85 and fill <= .7 and _framed(blob.mask)  # (A heavy "0" is fuller.)
    square = .8 * r.h <= r.w <= 1.25 * r.h
    letters = [text for text in read if not PICTURE.fullmatch(text) and not STRAY.fullmatch(text)]
    if letters:
        if not prompt and ''.join(letters).isdigit() and not (framed and r.h > cap * 1.25):
            return False  # Numbers are often larger and heavier than the words around them.
        # A ring or a box around something is read as "O" or as a bracket.
        if framed and all(re.search(r'[OoCcD0()\[\]{}|]', text) for text in letters):
            return True
        height = cap * max(map(_reading_height, letters))
        if disc and all(re.search(r'[\[\]{}|]', text) for text in letters):
            return True  # No printed bracket is that full: the side of a key.
        slack = 1 if blob.limit > max(24, kind.contrast * .3) else .5  # Noise adds to the letters.
        if prompt and blob.whole >= .85:
            # (Of the letters, only "8", "B" and "Q" look framed, and only very heavy
            # ones are as full as a button and closed on all sides.)
            full = fill >= .74 and square and r.h >= cap * (.72 if blob.coloured else .8) and _closed(blob.mask)
            if full or framed and not re.search('[8BQ]', ''.join(letters)) or r.h > max(height, cap) * 1.12 + slack:
                return True
            if all(re.fullmatch(r'[Oo0()]{1,2}', text) for text in letters) and _not_printed(blob):
                return True
        if blob.coloured and blob.whole >= .5:
            if r.h >= height * 1.08 + .5 and r.w >= cap * .95 or fill >= .7 and r.h >= cap * .85 and r.w >= r.h * 1.12:
                return True  # Higher or wider than a letter of this line.
        if r.h < cap * .92:
            return False  # Low like the word "a", which heavy type fills as well.
        # Heavy type at a small size is as solid as a button: only a drawing
        # that stands taller than the letter it was taken for is one.
        # Scenery that sticks to a letter does so on one side of it.
        if slack == 1 and abs(r.y + r.h / 2 - (kind.top + kind.base) / 2) > cap * .12:
            return False
        return (solid or disc) and r.h > height * 1.1 + slack or blob.whole >= .85 and r.h > height * 1.18 + 1
    if r.h <= cap * 1.15:
        # Anything else may be a short word that nobody read.
        if blob.coloured:
            # (In one piece: an unread red "to" is two letters.)
            return framed or (fill >= .42 and blob.whole >= .85 and .75 * r.h <= r.w <= 1.4 * r.h
                              and (r.h >= cap * .92 or fill >= .6))
        if r.h < cap * (.78 if prompt or read else .92):
            return False
        return framed or (solid or disc) and .85 * r.h <= r.w <= cap * 1.3 or prompt and blob.whole >= .85 and _not_printed(blob)
    if blob.coloured and blob.whole >= .25 and .7 <= r.w / r.h <= 1.4:
        return True  # An emoji of several parts.
    return framed or blob.whole >= .85 or blob.whole >= .5 and fill >= .5 and r.w >= cap * .9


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


def _holds(blob, word):
    return blob.rect.x <= word.rect.x + word.rect.w / 2 <= blob.rect.right


def _within(blob, words):
    return [word.text for word in words if _holds(blob, word)]


def _asks(words, index):
    """Whether a button is due after this word: "press", "press (A) or"."""
    if PROMPT_VERB.fullmatch(words[index].text):
        return True
    return (words[index].text.casefold() in ('or', 'and', '/') and
            any(PROMPT_VERB.fullmatch(word.text) for word in words[max(0, index - 3):index]))


def _between(image, kind, words, start, stop):
    """(icons, letters) between words[start] and words[stop].

    The icons replace any misread words in between. They are None when the
    pixels are not clearly icons; `letters` are then the indexes of the doubtful
    words that turned out to be real, all of them when nothing can be told.
    """
    doubtful = list(range(start + 1, stop))
    found = _blobs(image, kind, words[start].rect.right, words[stop].rect.x)
    if not found or not found[0]:
        return None, doubtful
    blobs, ink_left, ink_right = found
    cap = kind.cap
    drawn, unclear = set(), False
    # (A coin may follow its price like a button follows "press".)
    prompt = len(blobs) == 1 and (_asks(words, start) or words[start].text.isdigit()) and all(len(words[i].text) <= 2 for i in doubtful)
    for blob in blobs:
        inside = [i for i in doubtful if _holds(blob, words[i])]
        if _pictorial(blob, kind, [words[i].text for i in inside], prompt):
            drawn.update(inside)
        else:
            unclear = True  # Something else is drawn here too, perhaps an unread word.
    if unclear or len(drawn) < len(doubtful):
        return None, [i for i in doubtful if i not in drawn] or doubtful
    # A picture in a sentence stands between its words like a word does. In a
    # row of buttons or table columns it belongs to one side only.
    before, after = blobs[0].rect.x - ink_left, ink_right - blobs[-1].rect.right
    if min(before, after) < max(3, cap * .22) or max(before, after) > cap * 1.15 or max(before, after) > 3 * min(before, after) + cap * .3:
        return None, doubtful
    if any(b.rect.x - a.rect.right > cap * .9 for a, b in zip(blobs, blobs[1:])):
        return None, doubtful
    return blobs, []


def _anything(image, last):
    """A quick look at whether anything is drawn right behind a row's last word,
    on a ground even enough to tell."""
    behind = image[max(0, last.y):last.bottom, last.right + 1:last.right + round(last.h * 2.2), :3]
    if behind.shape[0] < 6 or behind.shape[1] < 6:
        return False
    return int(np.ptp(behind[::2, ::2], axis=(0, 1)).max()) > 36


def _after(image, kind, words, last, moving):
    """(first word replaced, icons, full stop) that end a row: after words[last]
    or after one of the doubtful words behind it. None when there are none."""
    cap = kind.cap
    for start in range(last, len(words)):
        misread = words[start + 1:]
        left, prompt = words[start].rect.right, _asks(words, start)
        # Without a word misread there, only an even background proves that a
        # drawing belongs to the text.
        if not misread and not _anything(image, words[start].rect):
            return None
        right = min(max([left] + [word.rect.right for word in misread]) + round(cap * 7), image.shape[1] - round(cap * .9) - 1)
        found = right - left >= cap and _blobs(image, kind, left, right, most_uneven=1.0 if misread else .2 if prompt else .06)
        if not found:
            continue
        blobs, edge, _ = found
        near = []
        for blob in blobs:
            if blob.rect.x - edge > cap * .9:
                break
            if blob.rect.x - edge < cap * .22 and blob.rect.w > cap * 1.8:
                return None  # Grows out of the word: a selection or a highlight.
            near.append(blob)
            edge = blob.rect.right
        stop = []
        if len(near) > 1 and max(near[-1].rect.w, near[-1].rect.h) < cap * .4 and abs(near[-1].rect.bottom - kind.base) < cap * .2:
            stop = [near.pop()]
        # (A full stop where nothing is drawn: a crumb of the picture.)
        misread = [word for word in misread if not re.fullmatch('[.,]', word.text) or any(_holds(blob, word) for blob in near + stop)]
        single = prompt and len(near) == 1 and all(len(word.text) <= 2 for word in misread)
        if (near and all(_pictorial(blob, kind, _within(blob, misread), single) for blob in near)
                and sum(len(_within(blob, misread)) for blob in near + stop) == len(misread)):
            if moving and not misread and not all(blob.quiet or blob.coloured or _framed(blob.mask) for blob in near):
                return None  # Something of the scenery may lie there for a moment.
            return start + 1, near, stop[0].rect if stop else None
    return None


def _before(image, kind, words, first):
    """(first word kept, icons) that begin a row, or None."""
    cap = kind.cap
    for stop in range(first, -1, -1):
        misread = words[:stop]
        right = words[stop].rect.x
        left = max(round(cap), min([right] + [word.rect.x for word in misread]) - round(cap * 4))
        found = right - left >= cap and _blobs(image, kind, left, right, most_uneven=.06)
        if not found:
            continue
        blobs, _, edge = found
        near = []
        for blob in reversed(blobs):
            if edge - blob.rect.right > cap * 1.15:
                break
            near.insert(0, blob)
            edge = blob.rect.x
        if (near and all(_pictorial(blob, kind, _within(blob, misread)) for blob in near)
                and sum(len(_within(blob, misread)) for blob in near) == len(misread)):
            return stop, near
    return None


def _wrapped(lines, rows, word):
    """Whether a row that begins with room for a picture before this word goes
    on with the sentence above it.

    A picture before a label or a new sentence stays where it is, uncovered:
    only inside a sentence does it have to move with the words."""
    if not word.text[:1].islower():
        return False
    r = word.rect
    for row in rows:  # (A row with an icon may still be in two pieces.)
        first, last = lines[row[0]], lines[row[-1]]
        height = min(first.rect.h, last.rect.h)
        if (0 <= r.y - first.rect.y - .6 * height < 2.2 * r.h and .5 * r.h < r.x - first.rect.x < 4 * r.h
                and last.rect.right > r.right and max(height, r.h) < 1.6 * min(height, r.h)
                and not re.search('[.!?:…]$', last.text.strip())):
            return True
    return False


def _rows(lines):
    """Recognized lines side by side on one row, each row from left to right."""
    rows = []
    for index in sorted(range(len(lines)), key=lambda i: lines[i].rect.x):
        r = lines[index].rect
        for row in rows:
            # (The small lettering inside a wide key says nothing about the row.)
            last = max((lines[i].rect for i in row), key=lambda box: box.h)
            low, high = sorted((r.h, last.h))
            level = min(r.bottom, last.bottom) - max(r.y, last.y) > .6 * low and high < 2.2 * low
            if level and -low * .5 < r.x - lines[row[-1]].rect.right < high * 6:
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


def _unglued(image, words):
    """The words with a picture that was read into one of them set apart.

    The widest gaps in the ink say where; whether it is a picture at all is
    judged later like for any other.
    """
    from .text import plausible_word
    result = []
    for word in words:
        parts = GLUED.fullmatch(word.text) or COUNTED.fullmatch(word.text)
        if not parts and word.text.isalnum() and not plausible_word(word.text):
            parts = next((found for form in RUN_ON if (found := form.fullmatch(word.text))
                          and any(plausible_word(text) and len(text) > 1 for text in found.groups())), None)
        ink = parts and _columns(image, word.rect)
        texts = [text for text in parts.groups() if text] if parts else ()
        if not ink or len(ink) < len(texts):
            result.append(word)
            continue
        gaps = sorted(range(1, len(ink)), key=lambda i: ink[i - 1][1] - ink[i][0])[:len(texts) - 1]
        starts = [0, *sorted(gaps), len(ink)]
        for text, first, stop in zip(texts, starts, starts[1:]):
            left, right = ink[first][0], ink[stop - 1][1]
            result.append(_Word(text, Rect(left, word.rect.y, max(1, right - left), word.rect.h), word.line, first > 0))
    return result


def _columns(image, rect):
    """[(left, right)] of the pieces of ink in a word, by columns."""
    region, x0, _ = _cut(image, rect.x, rect.y, rect.right, rect.bottom)
    if region.shape[0] < 7 or region.shape[1] < 7:
        return []
    apart = np.abs(region - np.median(region.reshape(-1, 3), axis=0)).max(axis=2)
    inked = np.flatnonzero((apart > max(24, np.percentile(apart, 96) * .4)).any(axis=0))
    if not len(inked):
        return []
    pieces = np.split(inked, np.flatnonzero(np.diff(inked) > 1) + 1)
    return [(x0 + int(piece[0]), x0 + int(piece[-1]) + 1) for piece in pieces]


def _suspicious(word):
    text = word.text
    if PICTURE.fullmatch(text) or STRAY.fullmatch(text) or KEY.fullmatch(text.strip('.,:;•*[]{}|')) or COUNTED.fullmatch(text):
        return True
    if re.fullmatch('[a-z\u00c0-\u024f]{2}', text) and text not in SHORT_WORDS:
        return True  # "ts", "co": eyes and hearts look like that to a reader.
    if re.search(r'[()\[\]{}|]', text) and len(re.sub(r'\W', '', text)) <= 2 and not re.fullmatch(r'\(.+\)', text):
        return True  # The side of a key's frame, read as a bracket.
    if len(text) > 5 or ORDINARY.fullmatch(text) or is_arabic(text):
        return False
    from .text import plausible_word
    return not plausible_word(re.sub('[^A-Za-z]', '', text)) and not re.search("['’]", text)


def _sentence(words):
    """A phrase rather than separate labels that happen to share a row."""
    from .chat import is_speaker_line
    texts = [word.text for word in words]
    if any(is_arabic(text) for text in texts):
        return len(texts) >= 3
    return (len(texts) >= 5 or len(texts) >= 3 and all(text.islower() for text in texts[1:]) or len(texts) >= 2 and any(text.casefold().strip('.,!?:;') in SENTENCE_WORDS for text in texts)
            or is_speaker_line(' '.join(texts)))


def find_icons(image, lines, moving=False):
    """Recognized lines with the pictures that belong to their sentences.

    Lines without icons are returned as the same objects. Pieces of a row join
    where a picture was all that kept them apart.
    """
    changes = []  # (line indexes, the line that replaces them)
    rows = _rows(lines)
    for row in rows:
        words = _unglued(image, [word for index in row for word in _located(lines[index], index) or ()])
        changes += _row_icons(image, lines, rows, words, moving) if words else []
    if not changes:
        return lines
    first = {min(used): block for used, block in changes}
    gone = set().union(*(used for used, _ in changes))
    return [first.get(index, line) for index, line in enumerate(lines) if index in first or index not in gone]


def _row_icons(image, lines, rows, words, moving):
    """[(line indexes, new line)] for the sentences with icons on one row."""
    height = float(np.median([word.rect.h for word in words]))
    lower = sum(word.text.islower() for word in words) >= .5 * len(words)
    # Half-read key names are words, too: "press AT to jump", "Press Es and".
    solid = [i for i, word in enumerate(words) if not _suspicious(word)
             and not (lower and re.fullmatch('[A-Z][A-Z0-9]{1,4}', word.text))
             and not (i and len(word.text) <= 4 and re.search(r'\w', word.text) and BUTTON_VERB.fullmatch(words[i - 1].text)
                      and word.text.casefold() not in SENTENCE_WORDS)]
    if not solid:
        return []

    def gap(a, b):
        return words[b].rect.x - words[a].rect.right
    # Room for a picture besides the spaces around it. Some type has wide spaces.
    usual = sorted(gap(i, i + 1) for i in range(len(words) - 1))[(len(words) - 1) // 3] if len(words) > 3 else 0
    wide = max(.7 * height, usual + .45 * height)
    spans = [(a, b) for a, b in zip(solid, solid[1:]) if b - a > 1 or gap(a, b) > wide]
    if (moving and not spans and solid[-1] == len(words) - 1 and not _wrapped(lines, rows, words[solid[0]])
            and not _anything(image, words[-1].rect)):
        return []
    places, kind = {}, None  # places: word index -> (first word after them, icons)
    while spans:
        a, b = spans.pop()
        if b - a == 2 and usual and words[a + 1].text in 'aI' and gap(a, b) < 2 * usual + .55 * height:
            solid = sorted(solid + [a + 1])
            continue  # The most common words of all, with too little room for a picture.
        kind = kind or _measure(image, sorted((words[i] for i in solid), key=lambda w: abs(w.rect.x - words[a].rect.right)))
        if kind is None:
            return []
        icons, letters = _between(image, kind, words, a, b)
        if icons:
            places[a] = (b, icons)
        elif letters:
            # Real letters after all. A picture may still stand beside them.
            solid = sorted(solid + letters)
            stops = [a, *letters, b]
            spans += [(i, j) for i, j in zip(stops, stops[1:]) if j - i > 1 or gap(i, j) > wide]
    chains = [[solid[0]]]
    for a, b in zip(solid, solid[1:]):
        # Windows OCR starts a new line at a change of colour, too.
        if words[a].line == words[b].line or a in places or places and gap(a, b) < .6 * height:
            chains[-1].append(b)
        else:
            chains.append([b])
    result = []
    for chain in chains:
        texts = [words[i] for i in chain]
        if not _sentence(texts):
            continue
        inner, stop = {a: places[a] for a in chain if a in places}, None
        if chain[-1] == solid[-1]:
            kind = kind or _measure(image, texts[::-1])
            ending = kind and _after(image, kind, words, chain[-1], moving)
            if ending:
                inner[ending[0] - 1], stop = (len(words), ending[1]), ending[2]
        if chain[0] == solid[0] and _wrapped(lines, rows, words[chain[0]]):
            kind = kind or _measure(image, texts)
            start = kind and _before(image, kind, words, chain[0])
            if start:
                inner[-1] = start
        block = _rebuilt(image, kind, lines, words, chain, inner, stop) if inner else None
        if block is not None:
            result.append(block)
    return result


def _rebuilt(image, kind, lines, words, chain, inner, stop=None):
    """(line indexes, one line made of the chain's words and its icons), or None
    if a piece's text was repaired since and no longer matches its words."""
    from .text import clean_source_text, repair_reading
    icons, tokens, pieces = [], [], []

    def add(blobs):
        for blob in blobs:
            rect, picture = _picture(image, blob)
            above, below = min(words[i].rect.y for i in chain) - rect.y, rect.bottom - max(words[i].rect.bottom for i in chain)
            icons.append(Icon(0, rect, picture, rect.h / kind.cap, max(0, above), max(0, below)))
            tokens.append(MARKS[len(icons) - 1])

    count = sum(len(blobs) for _, blobs in inner.values())
    if count > len(MARKS):
        return None
    taken = {i for a, (b, _) in inner.items() for i in range(a + 1, b)}
    used = {words[i].line for i in list(chain) + sorted(taken)}
    for index in used:
        line = lines[index]
        if line.text != repair_reading(clean_source_text(' '.join(text for text, _, _ in line.words))):
            return None
    if -1 in inner:
        add(inner[-1][1])
    for i, word in enumerate(words):
        if word.line in used and i not in taken:
            if word.glued and i - 1 not in inner and i - 1 not in taken and tokens:
                tokens[-1] += word.text  # No picture between them after all.
            else:
                tokens.append(word.text)
            pieces.append(word.rect)
        if i in inner:
            add(inner[i][1])
    if stop:
        tokens.append('.')
        pieces.append(stop)
    text, icons = unmark(repair_reading(clean_source_text(' '.join(tokens))), icons)
    if len(icons) != count or len(MARK.findall(mark(text, icons))) != count:
        return None  # Not certain where they belong: leave the line as it was.
    pieces += [icon.rect for icon in icons]
    left, right = min(r.x for r in pieces), max(r.right for r in pieces)
    whole = [lines[index] for index in sorted(used, key=lambda i: lines[i].rect.x)]
    containers = {line.container for line in whole}
    top, bottom = min(line.rect.y for line in whole), max(line.rect.bottom for line in whole)
    return used, TextBlock(text, Rect(left, top, right - left, bottom - top), whole[0].confidence, False,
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


def still_there(icon, pixels):
    """Whether these pixels, cut from the icon's old place, still show it."""
    old = icon.picture
    if pixels is None or pixels.shape[:2] != old.shape[:2]:
        return False
    inside = old[:, :, 3] > 200
    if pixels.ndim == 2:
        before, now = cv2.cvtColor(old[:, :, :3], cv2.COLOR_BGR2GRAY)[..., None], pixels[..., None]
    else:
        before, now = old[:, :, :3], pixels[:, :, :3]
    change = np.abs(before[inside].astype(np.int16) - now[inside]).max(axis=1)
    return bool(change.size) and float((change > 40).mean()) < .12


def lacks_only_icons(marked, text):
    """Whether `text` is the marked text with its pictures missed or misread:
    "Press @ to run" is "Press (icon) to run" as a worse look at the screen."""
    def words(value):
        return re.sub(' {2,}', ' ', GLUED.sub(r'\1 \2 \3', value)).split()

    def same(a, b):
        return re.sub(r'\W', '', a).casefold() == re.sub(r'\W', '', b).casefold()
    seen, index = words(text), 0
    wanted = words(marked)
    for place, word in enumerate(wanted):
        if not MARK.search(word):
            if index >= len(seen) or not same(word, seen[index]):
                return False
            index += 1
            continue
        following = next((w for w in wanted[place + 1:] if not MARK.search(w)), None)
        for _ in range(2):
            if (index < len(seen) and not (following and same(following, seen[index]))
                    and _suspicious(_Word(seen[index], Rect(0, 0, 0, 0), 0))):
                index += 1
    return index == len(seen)
