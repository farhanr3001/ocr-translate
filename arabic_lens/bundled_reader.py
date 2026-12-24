"""Bundled text readers: the same on every PC, with no language pack needed.

Windows OCR is quick and exact on still pages. Over moving scenery it reads a
caption completely about two times in three, and it reads Arabic only where an
optional language pack is installed. These small networks (PaddleOCR, about
14 MB together) find text lines and read them in both cases.
"""
import asyncio
import logging
import math
import re
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from types import SimpleNamespace

import cv2
import numpy as np

from .icons import PICTURE
from .indic_digits import DigitReader
from .models import Rect, TextBlock

log = logging.getLogger(__name__)
DATA = Path(__file__).parent / 'data/reader'
ARABIC = re.compile(r'[ؠ-يٮ-ۓۺ-ۿݐ-ݿﭐ-﷿ﹰ-ﻼ]')
# Pieces that read left to right inside Arabic: words, times, prices, versions.
LEFT_TO_RIGHT = re.compile(r"[A-Za-z0-9٠-٩۰-۹]+(?:(?:[.,:/+\-_'’@&٫٬]|(?<=[0-9٠-٩])،(?=[0-9٠-٩])|(?<=[A-Za-z]) (?=[A-Za-z0-9])|(?<=[0-9]) (?=[A-Za-z]))+[A-Za-z0-9٠-٩۰-۹]+)*")
DIGIT = re.compile('[0-9٠-٩]')
NUMBER = re.compile(r'[$£€+\-(]*[0-9٠-٩]+(?:[.,:/\-٫٬][0-9٠-٩]+)*[%٪$£€)+.:,]*')
MIRRORED = str.maketrans('()[]{}<>«»', ')(][}{><»«')


def logical_order(visual):
    """Reading order from the left-to-right order in which glyphs were seen."""
    if not ARABIC.search(visual):
        return visual.strip()
    text = visual[::-1].translate(MIRRORED)
    text = LEFT_TO_RIGHT.sub(lambda match: match.group()[::-1], text)
    text = re.sub(r'(\d[\d.,]*)([$£€])(?!\d)', r'\2\1', text)  # "$19.99" keeps its sign in front.
    text = re.sub(r' +([:،؛؟!.,])', r'\1', text)
    text = re.sub(r'([%$£€])(\d[\d.,]*)(?!\d)', lambda m: m[2] + m[1] if m[1] == '%' else m[0], text)
    return re.sub(r'\s+', ' ', text).strip()


def clean_arabic(text):
    """Presentation and Persian letter shapes back to ordinary Arabic letters."""
    text = text.translate(str.maketrans('کیھہە', 'كيههه'))
    text = re.sub('[ـ\u200b-\u200f\u202a-\u202e\u2066-\u2069\u061c]', '', text)
    text = re.sub('[\u064b-\u065f\u0670]', '', text)
    # These letters only end a word, so a missing space can be restored.
    text = re.sub('([ىة])(?=[\u0621-\u064a])', r'\1 ', text)
    text = re.sub('(?<=[\u0621-\u064a])(?<![\\sوفبلكأا])(?=إ)', ' ', text)
    text = re.sub(r'(?<=\S) [.·] (?=\S)', ' • ', text)  # A separator dot between two items.
    text = re.sub(r'(?<=[\u0621-\u064a])([:؛،؟!])(?=[\u0621-\u064a])', r'\1 ', text)
    from .text import western_digits
    text = re.sub('(?<=[٠-٩])[،,](?=[٠-٩]{1,2}(?![٠-٩]))', '٫', text)  # "٧٢،٨" is a decimal.
    text = re.sub(r'(?<=\d)،(?=\d)', ',', western_digits(text).replace('٪', '%'))
    return re.sub(r'\s+', ' ', text).strip()


class Network:
    """One ONNX model, run by ONNX Runtime or, where it cannot load, OpenCV."""

    def __init__(self, path, threads=2, keep_memory=True):
        self.session = None
        try:
            import onnxruntime
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
            options.log_severity_level = 4
            # By default a plan is kept for every picture size and the largest
            # memory ever used is never given back: 100 MB for the same speed.
            options.enable_mem_pattern = False
            options.enable_cpu_mem_arena = keep_memory
            options.add_session_config_entry('session.intra_op.allow_spinning', '0')
            self.session = onnxruntime.InferenceSession(str(path), options, providers=['CPUExecutionProvider'])
            self.name = self.session.get_inputs()[0].name
        except Exception as error:
            log.info('ONNX Runtime unavailable (%s); reading with OpenCV', type(error).__name__)
            self.path, self.nets, self.lock = str(path), {}, Lock()

    def run(self, tensor):
        if self.session is not None:
            return self.session.run(None, {self.name: tensor})[0]
        # An OpenCV network serves one caller and keeps buffers for one shape.
        with self.lock:
            net = self.nets.pop(tensor.shape, None) or cv2.dnn.readNetFromONNX(self.path)
            self.nets[tensor.shape] = net  # Most recently used last.
            if len(self.nets) > 12:
                self.nets.pop(next(iter(self.nets)))
            net.setInput(tensor)
            return net.forward()


def self_test():
    """Read one line per alphabet and translate the Arabic one: used by the
    packaged start-up check, where a missing library would otherwise only show
    up as quietly worse reading."""
    import asyncio
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QFont, QImage, QPainter
    from .offline import OfflineTranslationProvider

    def drawn(text, direction):
        image = QImage(640, 80, QImage.Format_RGB888)
        image.fill(Qt.black)
        painter = QPainter(image)
        font = QFont('Segoe UI')
        font.setPixelSize(28)
        painter.setFont(font)
        painter.setPen(Qt.white)
        painter.setLayoutDirection(direction)
        painter.drawText(QRect(20, 0, 600, 80), Qt.AlignLeft | Qt.AlignVCenter, text)
        painter.end()
        return np.frombuffer(image.constBits(), np.uint8).reshape(80, image.bytesPerLine())[:, :1920].reshape(80, 640, 3).copy()

    async def english(text):
        provider = OfflineTranslationProvider('ar')
        try:
            return await provider.translate(text)
        finally:
            await provider.close()

    latin, arabic = LatinReader(), ArabicReader()
    line = ' '.join(word.text for found in latin.lines(drawn('Meet me at the bridge at 7:45', Qt.LeftToRight), 1.0) for word in found.words)
    script = ' '.join(block.text for block in arabic.read(drawn('عليك العثور على المفتاح', Qt.RightToLeft)))
    result = asyncio.run(english(script)) if script else ''
    engines = {'onnxruntime' if network.session is not None else 'opencv'
               for network in (latin.finder.network, latin.network, arabic.arabic, arabic.latin)}
    return {'success': line == 'Meet me at the bridge at 7:45' and 'المفتاح' in script and 'key' in result.lower(),
            'engine': '+'.join(sorted(engines)), 'english_line': line, 'arabic_line': script, 'translated': result}


def _alphabet(name):
    return [''] + (DATA / name).read_text(encoding='utf-8').split('\n') + [' ']


def _whole_rows(pieces):
    """Join pieces of one line: the finder sometimes stops at a word space."""
    rows = []
    for piece in sorted(pieces, key=lambda r: r.x):
        for index, row in enumerate(rows):
            low, high = sorted((row.h, piece.h))
            shared = min(row.bottom, piece.bottom) - max(row.y, piece.y)
            # Column gaps and separate labels are far wider than a word space,
            # even where a game leaves a wider one around a coloured word.
            # A word without tall letters ("me") is less than half as high, but
            # centred on its row, unlike a small label beside a large number.
            centred = abs(row.y + row.bottom - piece.y - piece.bottom) < .5 * low
            level = shared > .6 * low and high < 1.9 * low or centred and high < 2.6 * low
            if level and -low < piece.x - row.right < .6 * high:
                top, bottom = min(row.y, piece.y), max(row.bottom, piece.bottom)
                rows[index] = Rect(row.x, top, max(row.right, piece.right) - row.x, bottom - top)
                break
        else:
            rows.append(piece)
    return rows


class LineFinder:
    """Rectangles of text lines, whatever their script."""

    def __init__(self):
        self.network = Network(DATA / 'detector.onnx')

    def find(self, image, scale=1.0):
        height, width = image.shape[:2]
        w, h = max(32, round(width * scale / 32) * 32), max(32, round(height * scale / 32) * 32)
        pixels = cv2.resize(image[:, :, :3], (w, h), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        pixels = (pixels.astype(np.float32) / 255 - np.float32((.485, .456, .406))) / np.float32((.229, .224, .225))
        chart = self.network.run(pixels.transpose(2, 0, 1)[None])[0, 0]
        marked = chart > .2
        contours, _ = cv2.findContours(marked.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        lines = []
        for contour in contours:
            x, y, box_w, box_h = cv2.boundingRect(contour)
            if box_w < 4 or box_h < 2:
                continue
            part = chart[y:y + box_h, x:x + box_w]
            if part[marked[y:y + box_h, x:x + box_w]].mean() < .4:
                continue
            # The network marks the core of a line; letters extend beyond it.
            grow = box_w * box_h * 1.4 / (2 * (box_w + box_h))
            left, top = max(0, round((x - grow) * width / w)), max(0, round((y - grow) * height / h))
            right = min(width, round((x + box_w + grow) * width / w))
            bottom = min(height, round((y + box_h + grow) * height / h))
            if right - left >= 8 and bottom - top >= 6:
                lines.append(Rect(left, top, right - left, bottom - top))
        return sorted(_whole_rows(lines), key=lambda r: (r.y, r.x))


def line_tensor(image):
    """One line of pixels as the recognizers expect it, and its width there."""
    height, width = image.shape[:2]
    target = min(3200, max(16, math.ceil(48 * width / max(1, height))))
    pixels = cv2.resize(image[:, :, :3], (target, 48)).astype(np.float32) / 127.5 - 1
    tensor = np.zeros((1, 3, 48, max(96, (target + 31) // 32 * 32)), np.float32)
    tensor[0, :, :, :target] = pixels.transpose(2, 0, 1)
    return tensor, target


def read_glyphs(network, characters, tensor, width):
    """[character, certainty, left, right] with positions as line fractions."""
    scores = network.run(tensor)[0]
    chosen, certainty = scores.argmax(axis=1), scores.max(axis=1)
    step = tensor.shape[3] / len(chosen) / width
    glyphs, previous = [], 0
    for place, (index, sure) in enumerate(zip(chosen, certainty)):
        if index and index < len(characters):
            if index != previous:
                glyphs.append([characters[index], float(sure), place * step, (place + 1) * step])
            else:
                glyphs[-1][3] = (place + 1) * step
        previous = index
    return glyphs


UNREAD_PICTURE = '▣'


def foreign(character):
    return ord(character) > 0x24f and character not in '‘’“”–—…•·€™'


def pictures_apart(glyphs):
    """Glyphs with a lone sign of another script marked as a picture.

    A round button in an English sentence comes back as "③", a boxed E as "国".
    That is no reason to throw the sentence away.
    """
    odd = [glyph for glyph in glyphs if foreign(glyph[0])]
    if not odd or len(odd) > 2 or sum(glyph[0].isascii() and glyph[0].isalpha() for glyph in glyphs) < 6 * len(odd):
        return glyphs
    apart = []
    for glyph in glyphs:
        if foreign(glyph[0]):
            space = [' ', 1.0, glyph[2], glyph[2]]
            apart += [space, [UNREAD_PICTURE, *glyph[1:]], space]
        else:
            apart.append(glyph)
    return apart


SHORT_WORDS = frozenset('orc brb afk wtf omg btw idk tbh faq thx pls plz pts fps nvm lvl dmg atk exp dps npc pvp pve km kg cm ms kph usd eur np ez ty'.split())


def scrap(words):
    """A lone letter, one letter repeated ("ooo _": a row of round things), a
    few small letters that are no word ("oor") or a sliver of one: nothing
    anyone could read there."""
    from .text import plausible_word
    line = ' '.join(text for text, _ in words)
    letters = {c for c in line.casefold() if c.isalnum()}
    return (max(r.h for _, r in words) < 7 or len(letters) == 1 and min(letters).isalpha()
            or bool(re.fullmatch('[a-z]{2,3}', line)) and line not in SHORT_WORDS and not plausible_word(line))


def without_marker(words):
    """Drop a checkbox or bullet picture read as the first letter of a label
    in capitals or of a quest: "O PROCEED TO SECOND TARGET" would become "or
    proceed" and "O Investigate the sewer" would call someone."""
    rest = [text for text, _ in words[1:]]
    capitals = all(text.upper() == text for text in rest)
    if (len(rest) >= 2 and sum(map(str.isalpha, ''.join(rest))) >= 8 and (
            capitals and words[0][0] in {'O', '0', 'D', 'C', 'Q', '[', ']', '[]', '|', '□', '■'}
            or words[0][0] == 'O' and re.fullmatch('[A-Z][a-z]{2,}', rest[0]))):
        text, r = words[1]
        edge = round(.2 * r.h)  # The network marks the middle of a letter.
        return [(text, Rect(r.x - edge, r.y, r.w + edge, r.h))] + words[2:]
    return words


def continued(lines):
    """Join a row that was found in two pieces: "Keep target in the center to Tag"
    and "him". A small first letter close behind goes on with the sentence."""
    box = lambda words: words[0][1].union(words[-1][1])
    for right in sorted(lines, key=lambda line: line[0][0][1].x):
        if not re.match('[a-z]', right[0][0][0]):
            continue
        r = box(right[0])
        for left in lines:
            l = box(left[0])
            low, high = sorted((l.h, r.h))
            if (left is not right and re.search('[A-Za-z,]$', left[0][-1][0]) and high < 1.6 * low
                    and min(l.bottom, r.bottom) - max(l.y, r.y) > .6 * low and -.2 * low < r.x - l.right < 1.1 * high):
                whole = left[0] + right[0], min(left[1], right[1])
                lines = [whole if line is left else line for line in lines if line is not right]
                break
    return lines


class LatinReader:
    """English lines as words with rectangles, like the Windows OCR result."""

    def __init__(self, finder=None):
        self.finder = finder or LineFinder()
        self.network = Network(DATA / 'latin.onnx', threads=1, keep_memory=False)
        self.characters = _alphabet('latin.txt')
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='Line reader')
        self.work = (0.0, 0)  # Megapixels searched and line pixels read, for timing tools.

    def read_line(self, image, rect):
        """(words, certainty); each word is (text, Rect) in image coordinates."""
        tensor, width = line_tensor(image[rect.y:rect.bottom, rect.x:rect.right])
        glyphs = read_glyphs(self.network, self.characters, tensor, width)
        if not glyphs:
            return [], 0.0
        glyphs = pictures_apart(glyphs)
        letters = [glyph for glyph in glyphs if glyph[0] != ' ']
        certainty = float(np.mean([glyph[1] for glyph in letters])) if letters else 0.0
        if any(foreign(glyph[0]) and glyph[0] != UNREAD_PICTURE for glyph in letters):
            return [], 0.0  # Chinese and other scripts: a picture taken for text.
        ink, columns = tight_ink(image, rect)
        body = full_line(''.join(glyph[0] for glyph in letters), ink, rect)
        words, word = [], []
        for glyph in glyphs + [[' ', 1.0, 1.0, 1.0]]:
            if glyph[0] != ' ':
                word.append(glyph)
            elif word:
                left, right = rect.x + round(word[0][2] * rect.w), rect.x + round(word[-1][3] * rect.w)
                words.append((''.join(g[0] for g in word), Rect(left, body.y, max(2, right - left), body.h)))
                word = []
        # The network marks the middle of a letter, not its edge. The line's
        # own ink says where the first letter starts and the last one ends.
        near = .8 * body.h
        if words and abs(words[0][1].x - body.x) <= near:
            text, r = words[0]
            words[0] = text, Rect(body.x, r.y, max(2, r.right - body.x), r.h)
        elif words:  # Something else stands before it, such as a symbol.
            text, r = words[0]
            edge = rect.x + letter_edge(columns, r.x - rect.x, -1, body.h)
            words[0] = text, Rect(edge, r.y, max(2, r.right - edge), r.h)
        if words and abs(words[-1][1].right - body.right) <= near:
            text, r = words[-1]
            words[-1] = text, Rect(r.x, r.y, max(2, body.right - r.x), r.h)
        elif words:
            text, r = words[-1]
            words[-1] = text, Rect(r.x, r.y, max(2, rect.x + letter_edge(columns, r.right - 1 - rect.x, 1, body.h) - r.x), r.h)
        return without_marker(words), certainty

    def lines(self, image, scale=.67):
        """Every text line of an image as SimpleNamespace(words=[text, bounding_rect])."""
        found = self.finder.find(image, scale)
        self.work = (image.shape[0] * image.shape[1] * scale * scale / 1e6, sum(48 * r.w / r.h for r in found))
        lines, read = [], self.pool.map(lambda rect: self.read_line(image, rect), found)
        for words, certainty in continued([line for line in read if line[0] and line[1] >= .8]):
            if not scrap(words):
                lines.append(SimpleNamespace(certainty=certainty, words=[
                    SimpleNamespace(text=text, bounding_rect=SimpleNamespace(x=r.x, y=r.y, width=r.w, height=r.h))
                    for text, r in words]))
        return lines


class ArabicReader:
    def __init__(self):
        self.finder = LineFinder()
        self.arabic, self.latin = Network(DATA / 'arabic.onnx', threads=1, keep_memory=False), Network(DATA / 'latin.onnx', threads=1, keep_memory=False)
        self.arabic_glyphs, self.latin_glyphs = _alphabet('arabic.txt'), _alphabet('latin.txt')
        self.digits = DigitReader(DATA / 'digits.npz')
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix='Line reader')
        self.known = OrderedDict()

    def find_lines(self, image):
        # Small interface text needs enlarging; a whole screen needs no more.
        largest = max(image.shape[:2])
        return self.finder.find(image, min(1.5 if largest <= 900 else 1.0, 1920 / largest))

    def read_line(self, image):
        """[(text, confidence, left, right)] of one row of pixels.

        Usually one entry; a menu bar or table row is split at its wide gaps.
        """
        tensor, width = line_tensor(image)
        em = image.shape[0] / image.shape[1]  # The row's height as a fraction of its width.
        glyphs = merge_latin(read_glyphs(self.arabic, self.arabic_glyphs, tensor, width),
                             read_glyphs(self.latin, self.latin_glyphs, tensor, width), .55 * em)
        glyphs = self._numbers(image, [glyph for glyph in glyphs if glyph[0] != ' ' or glyph[1] >= .3], em)
        runs, last = [[]], None
        for glyph in glyphs:
            if glyph[0] != ' ':
                gap = glyph[2] - last[3] if last else 0
                if gap > 1.1 * em:
                    runs.append([])
                elif gap > .5 * em and runs[-1][-1][0] != ' ' and not (ARABIC.match(glyph[0]) and ARABIC.match(last[0])):
                    runs[-1].append([' ', 1.0, last[3], glyph[2]])
                last = glyph
            runs[-1].append(glyph)
        found = []
        for run in runs:
            seen = [glyph for glyph in run if glyph[0] != ' ']
            text = clean_arabic(logical_order(''.join(glyph[0] for glyph in run)))
            if seen and text:
                found.append((text, float(np.mean([glyph[1] for glyph in seen])), seen[0][2], seen[-1][3]))
        return found

    def _numbers(self, image, glyphs, em):
        """Read every number again by itself: digits squeezed into a long
        Arabic line are often dropped, and a wrong number is worse than none."""
        height, width = image.shape[:2]
        gray = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.int16)
        apart = np.abs(gray - np.median(gray[[0, -1]]))
        ink = (apart > max(40, np.percentile(apart, 98) * .5)).any(axis=0)
        centre = lambda glyph: (glyph[2] + glyph[3]) / 2 * width
        letters = sorted(centre(g) for g in glyphs if ARABIC.match(g[0]))
        spots = []
        for glyph in glyphs:
            if DIGIT.match(glyph[0]) and glyph[1] >= .35:
                x = centre(glyph)
                if spots and x - spots[-1][1] < 1.1 * height and not any(spots[-1][1] <= l <= x for l in letters):
                    spots[-1][1] = x
                else:
                    spots.append([x, x])
        regions = []
        for first, last in spots:
            before = max((x for x in letters if x < first), default=None)
            after = min((x for x in letters if x > last), default=None)
            regions.append((_widest_gap(ink, before, first)[1] if before is not None else _far_end(ink, first, -1, height),
                            _widest_gap(ink, last, after)[0] if after is not None else _far_end(ink, last, 1, height)))
        # Ink between word spaces that neither network explained.
        seen = [centre(g) for g in glyphs if g[0] != ' ' and g[1] >= .4]
        columns = np.flatnonzero(ink)
        for word in np.split(columns, np.flatnonzero(np.diff(columns) > height * .17) + 1):
            if word.size > 1 and not any(word[0] - 2 <= x <= word[-1] + 2 for x in seen):
                regions.append((int(word[0]), int(word[-1]) + 1, True))
        merged = []
        for a, b, *unseen in sorted(regions):
            if merged and a <= merged[-1][1]:
                merged[-1] = [merged[-1][0], max(b, merged[-1][1]), merged[-1][2] and bool(unseen)]
            else:
                merged.append([a, b, bool(unseen)])
        for a, b, unseen in merged:
            if b - a < 2:
                continue
            text = self._number(image[:, max(0, a - 2):b + 2])
            if not text or unseen and not text.strip('1١'):
                continue  # Unexplained ink like "1" is as likely the letter alef.
            x0, x1 = a / width, b / width
            if text == '٠' and any(DIGIT.match(g[0]) and .3 * em < max(g[2] - x1, x0 - g[3]) < 1.6 * em for g in glyphs):
                text = '•'  # A lone dot beside a number separates two items.
            kept = [g for g in glyphs if ARABIC.match(g[0]) or not x0 - .2 * em <= (g[2] + g[3]) / 2 <= x1 + .2 * em]
            step = (x1 - x0) / len(text)
            glyphs = sorted(kept + [[' ', 1.0, x0 - 1e-4, x0 - 1e-4], [' ', 1.0, x1 + 1e-4, x1 + 1e-4]]
                + [[c, 1.0, x0 + step * i, x0 + step * (i + 1)] for i, c in enumerate(text)], key=lambda g: g[2])
        return glyphs

    def _number(self, crop):
        """The number in this crop as drawn, or '' when it is not certain."""
        pad = round(crop.shape[0] * .3)
        tensor, wide = line_tensor(cv2.copyMakeBorder(crop[:, :, :3], 0, 0, pad, pad, cv2.BORDER_REPLICATE))
        latin, arabic = (''.join(g[0] for g in read_glyphs(*reader, tensor, wide)).strip()
                         for reader in ((self.latin, self.latin_glyphs), (self.arabic, self.arabic_glyphs)))
        if latin == arabic and NUMBER.fullmatch(latin):
            return latin
        text, sure = self.digits.read(crop)
        # Nothing but their place tells these two commas apart in many fonts.
        text = re.sub('(?<=[٠-٩])[٫٬](?=[٠-٩]{3}(?![٠-٩]))', '٬', text)
        text = re.sub('(?<=[٠-٩])[٫٬](?![٠-٩]{3}(?![٠-٩]))', '٫', text)
        # A less certain reading still counts when it only fills in digits the
        # network skipped: "٨،٢" and "٧٢٫٨".
        shown, rest = re.sub('[^٠-٩]', '', arabic), iter(text)
        agrees = len(shown) > 0 and all(digit in rest for digit in shown)
        if sure >= (.4 if agrees else .6) and re.search('[٠-٩]', arabic + text):
            parts = text.split(' ')
            if len(parts) > 1:
                # "• ٤٥": a separating dot looks like a zero but stands apart.
                parts = ['•' if part == '٠' and index in (0, len(parts) - 1) else part for index, part in enumerate(parts)]
            if all(part == '•' or NUMBER.fullmatch(part) for part in parts) and (re.search('[٠-٩]', arabic) or sure >= .9):
                return ' '.join(parts)
        if NUMBER.fullmatch(latin) and not re.search('[٠-٩]', arabic) and latin.strip('01.,:') and sure < .9:
            return latin
        return ''

    def _read_again(self, image, rect):
        """A line whose pixels did not change keeps its reading."""
        crop = image[rect.y:rect.bottom, rect.x:rect.right, :3]
        key = crop.shape[:2], hash(crop.tobytes())
        found = self.known.get(key)
        if found is None:
            found = self.read_line(crop)
            self.known[key] = found
            while len(self.known) > 200:
                self.known.popitem(last=False)
        return found

    def read(self, image):
        blocks, found = [], self.find_lines(image)
        for rect, entries in zip(found, self.pool.map(lambda r: self._read_again(image, r), found)):
            for text, confidence, left, right in entries:
                if confidence < .5:
                    continue
                part = rect
                if len(entries) > 1:
                    x0, x1 = max(0, round(left * rect.w) - 3), min(rect.w, round(right * rect.w) + 3)
                    part = Rect(rect.x + x0, rect.y, max(4, x1 - x0), rect.h)
                blocks.append(TextBlock(text, arabic_line(tight(image, part), part), confidence, standalone=len(entries) > 1
                    or len(text.split()) <= 2 and not re.search(r'[.!?؟…،]$', text)))
        return blocks


def _widest_gap(ink, start, stop):
    """(start, stop) of the widest run of empty columns: the word space."""
    start, stop = int(start), max(int(start) + 1, int(math.ceil(stop)))
    inked = [start - 1] + [x for x in range(start, min(stop, len(ink))) if ink[x]] + [stop]
    gap, left = max((b - a, a) for a, b in zip(inked, inked[1:]))
    return left + 1, left + gap


def letter_edge(ink, position, step, height):
    """Where the letter marked at `position` ends, going left (-1) or right."""
    start = min(max(int(position), 0), len(ink) - 1)
    x = edge = start
    while 0 <= x < len(ink) and abs(x - edge) <= max(1, height * .06):
        if ink[x]:
            edge = x
        x += step
    if abs(edge - start) > height * .8:
        edge = start  # Grown into something that is not this letter.
    return edge if step < 0 else edge + 1


def _far_end(ink, position, step, height):
    """Where the ink that starts at `position` ends, across digit spacing."""
    x = edge = min(max(int(position), 0), len(ink) - 1)
    while 0 <= x < len(ink) and abs(x - edge) <= height * .32:
        if ink[x]:
            edge = x
        x += step
    return edge if step < 0 else edge + 1


def merge_latin(arabic, latin, word_gap=.02):
    """Numbers and Latin words from one reading, Arabic letters from the other.

    Glyphs run left to right as drawn. The Latin network turns Arabic letters
    into random ones, so its word counts only where the Arabic network saw no
    letters, and only when it is certain.
    """
    letters = [(a + b) / 2 for text, sure, a, b in arabic if ARABIC.match(text) and sure >= .6]
    if not letters:
        plain = [glyph for glyph in latin if glyph[0].isascii()]
        if plain and np.mean([glyph[1] for glyph in plain]) >= .8:
            return plain
        return arabic
    runs, run = [], []
    for glyph in latin + [[' ', 1.0, 9, 9]]:
        apart = run and glyph[2] - run[-1][3] > word_gap
        if glyph[0] == ' ' or not glyph[0].isascii() or apart or any(run[-1][3] <= x <= glyph[2] for x in letters if run):
            runs.append(run)
            run = []
        if glyph[0] != ' ' and glyph[0].isascii():
            run.append(glyph)
    kept = []
    for run in runs:
        while run and (run[0][1] < .75 or any(run[0][2] - .004 <= x <= run[0][3] + .004 for x in letters)):
            run = run[1:]
        while run and (run[-1][1] < .75 or any(run[-1][2] - .004 <= x <= run[-1][3] + .004 for x in letters)):
            run = run[:-1]
        if not run or any(run[0][2] <= x <= run[-1][3] for x in letters):
            continue
        if any('٠' <= g[0] <= '٩' and g[1] >= .5 and run[0][2] - word_gap <= g[2] <= run[-1][3] + word_gap for g in arabic):
            continue  # Arabic-Indic digits: ٥ and ٠ only look like "0" and ".".
        text, sure = ''.join(glyph[0] for glyph in run), float(np.mean([glyph[1] for glyph in run]))
        digits, words = re.findall(r'\d', text), re.findall(r'[A-Za-z]', text)
        if (digits and not words and sure >= .85) or (len(words) >= 3 and sure >= .95) or (digits and words and len(text) >= 3 and sure >= .9):
            kept.append(run)
        elif text in ':%' and sure >= .9:
            near = [g for g in arabic if g[0] not in ' ' and not ARABIC.match(g[0]) and g[2] < run[-1][3] + .02 and g[3] > run[0][2] - .02]
            if not near:
                kept.append(run)
    if not kept:
        return arabic
    # The Arabic network's own attempts at these digits go, also just beside them.
    merged = [glyph for glyph in arabic if not any(
        run[0][2] - word_gap <= (glyph[2] + glyph[3]) / 2 <= run[-1][3] + word_gap for run in kept)
        or (ARABIC.match(glyph[0]) and glyph[1] >= .6)]
    for run in kept:
        if len(run) > 1 or run[0][0].isalnum():
            # Keep the word apart from the Arabic on both sides.
            merged += [[' ', 1.0, run[0][2] - 1e-4, run[0][2] - 1e-4], [' ', 1.0, run[-1][3], run[-1][3]]]
        merged += run
    return sorted(merged, key=lambda glyph: glyph[2])


def tight(image, rect):
    """The letters' own rectangle inside a detected line."""
    return tight_ink(image, rect)[0]


def tight_ink(image, rect):
    """The letters' own rectangle, and which columns of the line hold ink."""
    pixels = image[rect.y:rect.bottom, rect.x:rect.right, :3]
    size = max(5, min(25, rect.h // 2 | 1))
    kernel = np.ones((size, size), np.uint8)
    # Per colour channel: in gray, a red word beside white ones looks blank.
    # Letters are either lighter or darker than their surroundings; the other
    # choice marks the gaps around them, which reach the edge of the rectangle.
    best = None
    for shape in (cv2.MORPH_TOPHAT, cv2.MORPH_BLACKHAT):
        hats = cv2.morphologyEx(pixels, shape, kernel).max(axis=2)
        marked = hats >= max(20.0, float(np.percentile(hats, 97)) * .5)
        border = float(np.mean([marked[0].mean(), marked[-1].mean(), marked[:, 0].mean(), marked[:, -1].mean()]))
        weight = border - float(np.percentile(hats, 97)) / 255 * .5
        if best is None or weight < best[0]:
            best = weight, marked
    ink = best[1]
    # A ruled line under a heading is ink across the whole row; letters are not.
    ink[ink.mean(axis=1) >= .85] = False
    rows = np.flatnonzero(ink.sum(axis=1) >= 2)
    columns = np.flatnonzero(ink.sum(axis=0) >= 2)
    if rows.size < 4 or columns.size < 4:
        return rect, ink.any(axis=0)
    own = Rect(rect.x + int(columns[0]), rect.y + int(rows[0]), int(columns[-1] - columns[0]) + 1, int(rows[-1] - rows[0]) + 1)
    return own, ink.any(axis=0)


def full_line(text, ink, found):
    """The height of the type, whichever letters this line happens to have.

    "and" is a third shorter than "gate". Paragraph lines and type sizes are
    judged by height, so every line of one font must measure alike.
    """
    if not re.search('[a-z]', text):
        return ink  # Capitals and numbers fill the same height every time.
    tall, low = re.search('[A-Z0-9bdfhkl]', text), re.search('[gjpqy]', text)
    above = 0 if tall else round(ink.h * (.27 if low else .38))
    below = 0 if low else round(ink.h * (.28 if tall else .38))
    top, bottom = max(found.y, ink.y - above), min(found.bottom, ink.bottom + below)
    return Rect(ink.x, top, ink.w, bottom - top)


def arabic_line(ink, found):
    """Arabic letters differ in height far more than English ones, so most of
    the finder's own row is the steadier measure of the type."""
    spare = round(found.h * .1)
    top, bottom = min(ink.y, found.y + spare), max(ink.bottom, found.bottom - spare)
    return Rect(ink.x, top, ink.w, bottom - top)


class ArabicOcrProvider:
    """Same interface as WindowsOcrProvider, for Arabic source text."""
    engine = None  # Reads everything itself: OcrService needs no audit passes.

    def __init__(self):
        self.reader = None
        self.last_values = []
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='Arabic reader')

    def _read(self, image):
        if self.reader is None:
            self.reader = ArabicReader()
        lines = self.reader.read(image)
        # Values and Latin-only labels stay in the game; overlays avoid them.
        self.last_values = [line.rect for line in lines if not ARABIC.search(line.text)]
        return [line for line in lines if ARABIC.search(line.text)]

    async def recognize_moving(self, image, scale=None):
        return await self.recognize(image)

    @staticmethod
    def still_scale(image):
        return None  # ArabicReader chooses its own enlargement.

    async def recognize(self, image):
        return await asyncio.get_running_loop().run_in_executor(self.worker, self._read, image)

    async def recognize_text(self, image):
        return ' '.join(line.text for line in await self.recognize(image))
