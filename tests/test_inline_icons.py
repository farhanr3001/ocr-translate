"""Buttons, keys, coins and emoji inside a sentence stay pictures in the Arabic."""
import asyncio
import dataclasses
import time

import cv2
import numpy as np
import pytest
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication

from arabic_lens.icons import (MARKS, Icon, find_icons, lacks_only_icons, mark, plain, same_picture, still_there, unmark)
from arabic_lens.models import Rect, TextBlock
from arabic_lens.scene import TextScene

LIGHT, DARK = QColor('#f2f2f2'), QColor('#202124')


def draw_icon(p, kind, x, base, cap, size, line):
    """A picture centred on the capitals; returns its rectangle."""
    height = round(cap * size)
    name, _, label = kind.partition(':')
    width = round(height * (.55 + .42 * len(label))) if name == 'key' and len(label) > 1 else height
    y = round(base - cap / 2 - height / 2)
    box = QRectF(x + .8, y + .8, width - 1.6, height - 1.6)
    p.setPen(QPen(line, max(1.3, height * .07)))
    p.setBrush(Qt.NoBrush)
    text = line
    if name == 'key':
        p.drawRoundedRect(box, height * .16, height * .16)
    elif name == 'ring':
        p.drawEllipse(box)
    elif name == 'pad':
        p.drawEllipse(box)
        p.fillRect(QRectF(x + height * .37, y + height * .18, height * .26, height * .64), line)
        p.fillRect(QRectF(x + height * .18, y + height * .37, height * .64, height * .26), line)
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor({'green': '#5bb033', 'red': '#d8402f', 'coin': '#f2c230'}[name]))
        p.drawEllipse(box)
        text = LIGHT
    if label:
        font = QFont('Arial')
        font.setBold(True)
        font.setPixelSize(round(height * .56))
        p.setFont(font)
        p.setPen(text)
        p.drawText(QRectF(x, y, width, height), Qt.AlignCenter, label)
    return Rect(x, y, width, height)


def picture(parts, read=None, size=22, family='Segoe UI', light=False, noise=0, icon_size=1.4, width=760):
    """(image, one recognized line, icon rectangles) of words and (kind,) icons.

    `read` maps an icon's position to what the reader took it for."""
    app = QApplication.instance() or QApplication([])
    ground = np.full((90, width, 3), 245 if light else 28, np.float32)
    if noise:
        coarse = np.random.default_rng(5).normal(0, 1, (12, width // 8, 3)).astype(np.float32)
        ground += cv2.resize(coarse, (width, 90), interpolation=cv2.INTER_CUBIC) * noise
    bgra = np.dstack([np.clip(ground, 0, 255), np.full((90, width), 255)]).astype(np.uint8).copy()
    image = QImage(bgra.data, width, 90, width * 4, QImage.Format_RGB32)
    p = QPainter(image)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    font = QFont(family)
    font.setPixelSize(size)
    metrics, line = QFontMetricsF(font), DARK if light else LIGHT
    x, words, icons = 30.0, [], []
    for index, part in enumerate(parts):
        if isinstance(part, tuple):
            r = draw_icon(p, part[0], round(x), 52, metrics.capHeight(), icon_size, line)
            icons.append(r)
            if read and index in read:
                words.append((read[index], r.x, r.right))
            x = r.right + metrics.horizontalAdvance(' ')
            continue
        for word in part.split():
            p.setFont(font)
            p.setPen(line)
            p.drawText(QPointF(x, 52), word)
            words.append((word, x, x + metrics.horizontalAdvance(word)))
            x += metrics.horizontalAdvance(word + ' ')
    p.end()
    left, right = words[0][1], words[-1][2]
    top = round(52 - metrics.capHeight() * 1.05)
    rect = Rect(round(left), top, round(right - left), round(metrics.capHeight() * 1.35))
    block = TextBlock(' '.join(word for word, _, _ in words), rect)
    block.words = tuple((word, (a - left) / (right - left), (b - left) / (right - left)) for word, a, b in words)
    return bgra, block, icons


def found(parts, moving=False, **how):
    image, block, icons = picture(parts, **how)
    result = find_icons(image, [block], moving)
    return result[0], icons, result[0] is block


def close(a, b):
    both = a.intersect(b)
    return both.w * both.h / (a.w * a.h + b.w * b.h - both.w * both.h) > .6


CASES = [
    (['Press', ('pad',), 'to use the map'], None), (['Hold', ('ring:L3',), 'to run faster'], {1: '@'}),
    (['Press', ('key:E',), 'to open the door'], {1: 'E'}), (['Press', ('key:F',), 'to open the door'], {1: '(D'}),
    (['To open the map, press', ('green:A',)], {1: 'O'}), (['You need 40', ('coin',), 'to buy this sword'], None),
    (['Press', ('red:B',), 'or', ('key:TAB',), 'to change weapons'], {1: '@'}), (['I love this game', ('coin',)], None),
]


@pytest.mark.parametrize('how', [{}, {'light': True}, {'size': 16}, {'size': 32}, {'noise': 8}])
def test_pictures_between_words_are_found_in_their_place(how):
    for parts, read in CASES:
        if how.get('noise') and isinstance(parts[-1], tuple) and not read:
            continue  # After the last word only an even background is proof.
        block, icons, _ = found(parts, read=read, **how)
        assert [close(icon.rect, r) for icon, r in zip(block.icons, icons)] == [True] * len(icons), (parts, how)
        shown = [MARKS[i] for i in range(len(icons))]
        assert mark(block.text, block.icons) == ' '.join(shown.pop(0) if isinstance(part, tuple) else part for part in parts)
        assert plain(block.text) == ' '.join(part for part in parts if isinstance(part, str))


@pytest.mark.parametrize('how', [{}, {'light': True}, {'size': 14}, {'size': 30}, {'noise': 8}, {'family': 'Franklin Gothic Medium', 'size': 18},
                                 {'family': 'Segoe UI Black', 'size': 18}, {'family': 'Georgia'}])
def test_letters_numbers_and_gaps_are_never_taken_for_pictures(how):
    for text in ('I am in a hurry, so do it at 5 or 6', 'He took a ball & 2 cups (5) for me', 'Give me a minute - or 0 at all',
                 'PLAN B IS AS GOOD AS PLAN A FOR ME'):
        for moving in (False, True):
            assert found([text], moving, **how)[2], (text, how)
    image, block, _ = picture(['The best score to beat'], **how)
    wide = TextBlock(block.text, Rect(block.rect.x, block.rect.y, block.rect.w, block.rect.h))
    wide.words = tuple((word, a, b) for word, a, b in block.words if word != 'score')
    wide.text = ' '.join(word for word, _, _ in wide.words)
    assert find_icons(image, [wide])[0] is wide  # An unread word is not a picture.


def paragraph(*rows, **how):
    """(image, recognized lines) of rows below each other, 34 pixels apart."""
    images, lines = [], []
    for index, row in enumerate(rows):
        image, line, _ = picture(row, **how)
        images.append(image[30:64])
        line.rect = Rect(line.rect.x, line.rect.y - 30 + 34 * index, line.rect.w, line.rect.h)
        lines.append(line)
    edge = np.full_like(images[0][:20], images[0][0, 0])
    for line in lines:
        line.rect = Rect(line.rect.x, line.rect.y + 20, line.rect.w, line.rect.h)
    return np.vstack([edge, *images, edge]), lines


@pytest.mark.parametrize('moving', [False, True])
def test_a_picture_that_begins_a_wrapped_row_goes_with_its_sentence(moving):
    image, lines = paragraph(['Press', ('key:F2',), 'to aim at the old chimney. Then press'], [('pad',), 'to clean it.'])
    first, second = find_icons(image, lines, moving)
    assert len(first.icons) == 1 and mark(second.text, second.icons) == f'{MARKS[0]} to clean it.'
    # Before a label or a new sentence it keeps its place on the screen instead.
    image, lines = paragraph(['Everything is ready now.'], [('pad',), 'Continue with the game'])
    assert find_icons(image, lines, moving)[1] is lines[1]


def test_a_picture_before_the_full_stop_keeps_its_place():
    image, block, icons = picture(['You can equip them by holding', ('key:F2',), '.'])
    for read in (block.words, block.words[:-1]):  # With and without the full stop read.
        line = TextBlock(' '.join(word for word, _, _ in read), block.rect)
        whole = Rect(block.rect.x, block.rect.y, round(block.rect.w * read[-1][2]), block.rect.h)
        line.rect, line.words = whole, tuple((w, a / read[-1][2], b / read[-1][2]) for w, a, b in read)
        found_line, = find_icons(image, [line])
        assert mark(found_line.text, found_line.icons) == f'You can equip them by holding {MARKS[0]}.'


@pytest.mark.parametrize('glued, kept', [(('PressCTR', 'to'), 'Press'), (('pressr', 'to'), 'press')])
def test_half_read_key_names_glued_to_a_word_are_the_key(glued, kept):
    image, block, icons = picture([kept, ('key:CTRL',), 'to aim at your target'])
    words = list(block.words)
    words[0] = (glued[0], 0.0, (icons[0].right - block.rect.x) / block.rect.w)
    block.words, block.text = tuple(words), ' '.join(word for word, _, _ in words)
    line, = find_icons(image, [block], True)
    assert mark(line.text, line.icons) == f'{kept} {MARKS[0]} to aim at your target'
    image, block, _ = picture(['Thursday', 'PlayStation5', 'and YouTubeTV', ('key:CTRL',), 'for you'])
    line, = find_icons(image, [block], True)
    assert line.text == 'Thursday PlayStation5 and YouTubeTV for you'  # Only looked at, never taken apart.


def test_a_lone_key_name_is_not_a_word_to_translate():
    from arabic_lens.config import Settings
    from arabic_lens.text import TextFilterService
    judge = TextFilterService(Settings())
    for text in ('CTRL', 'Esc', '[ALT]', 'F2', 'LMB'):
        assert judge.reason(TextBlock(text, Rect(0, 0, 40, 20)), manual=True), text
    for text in ('Control', 'Escape the cave', 'Shift', 'Alt text'):
        assert judge.reason(TextBlock(text, Rect(0, 0, 40, 20)), manual=True) != 'key name', text


@pytest.mark.parametrize('kind', ['green', 'red', 'coin', 'key:F'])
def test_a_picture_the_moving_reader_says_nothing_about_ends_the_line(kind):
    image, block, icons = picture(['See you all next week', (kind,)])
    line, = find_icons(image, [block], True)
    assert mark(line.text, line.icons) == f'See you all next week {MARKS[0]}'
    image, block, _ = picture(['See you all next week', (kind,)], noise=45)
    assert find_icons(image, [block], True)[0] is block  # Scenery there proves nothing.


@pytest.mark.parametrize('kind, letter', [('green:A', 'O'), ('red:B', 'o'), ('ring:L3', 'O'), ('ring:L3', '0'), ('key:F', 'E')])
@pytest.mark.parametrize('icon_size', [1.0, 1.25])
def test_after_press_a_button_read_as_a_letter_is_still_the_button(kind, letter, icon_size):
    image, block, icons = picture(['Press', (kind,), 'to crouch behind the wall'], read={1: letter}, icon_size=icon_size)
    for moving in (False, True):
        line, = find_icons(image, [block], moving)
        assert mark(line.text, line.icons) == f'Press {MARKS[0]} to crouch behind the wall'


@pytest.mark.parametrize('family', ['Segoe UI', 'Arial', 'Georgia', 'Bahnschrift'])
@pytest.mark.parametrize('size', [15, 18, 24])
def test_a_printed_letter_after_press_stays_a_letter(family, size):
    for letter in 'OC0Q':
        image, block, _ = picture([f'Press {letter} to crouch behind the wall'], family=family, size=size)
        for moving in (False, True):
            assert find_icons(image, [block], moving)[0] is block


def test_a_coloured_percent_sign_is_not_a_picture():
    image, block, _ = picture(['GPU 99 % 81 MHz for the game'], size=20)
    x = [block.rect.x + round(part * block.rect.w) for part in block.words[2][1:]]
    area = image[:, x[0] - 1:x[1] + 1]
    area[...] = np.where(area > 90, np.uint8([90, 230, 70] + [255] * (area.shape[2] - 3)), area)
    for moving in (False, True):
        assert find_icons(image, [block], moving)[0] is block


@pytest.mark.parametrize('size', [14, 16, 18])
def test_the_word_a_beside_low_words_stays_a_word(size):
    for family in ('Franklin Gothic Medium', 'Segoe UI Black'):
        image, block, _ = picture(['Give me a minute and a cup of tea'], family=family, size=size, noise=9)
        for moving in (False, True):
            assert find_icons(image, [block], moving)[0] is block


def test_small_lettering_inside_a_wide_key_does_not_split_its_row():
    image, block, icons = picture(['Press', ('key:SPACE',), 'to feed the dog'], size=30)
    lines, r = [], block.rect
    for text, words in (('Press', block.words[:1]), ('to feed the dog', block.words[1:])):
        start, end = words[0][1], words[-1][2]
        lines.append(TextBlock(text, Rect(r.x + round(start * r.w), r.y, round((end - start) * r.w), r.h)))
        lines[-1].words = tuple((word, (a - start) / (end - start), (b - start) / (end - start)) for word, a, b in words)
    key = icons[0]
    lines.append(TextBlock('SPACE', Rect(key.x + key.w // 5, key.y + key.h // 4, key.w * 3 // 5, key.h // 2)))
    lines[-1].words = (('SPACE', 0.0, 1.0),)
    line, = find_icons(image, lines)
    assert mark(line.text, line.icons) == f'Press {MARKS[0]} to feed the dog'


def test_lines_without_word_positions_or_icons_are_the_same_objects():
    image, block, _ = picture(['Press the button to open the door'])
    bare = TextBlock('Press the button', block.rect)
    lines = [block, bare]
    assert all(a is b for a, b in zip(find_icons(image, lines), lines))


def icon(place, colour=(40, 160, 90), size=1.2):
    body = np.zeros((20, 20, 4), np.uint8)
    cv2.circle(body, (10, 10), 9, (*colour, 255), -1)
    return Icon(place, Rect(50, 10, 20, 20), body, size)


def test_marks_follow_their_words_and_never_guess():
    icons = (icon(5), icon(7))
    marked = mark('Press or to run', icons)
    assert marked == f'Press {MARKS[0]} or {MARKS[1]} to run' and plain(marked) == 'Press or to run'
    text, back = unmark(marked, icons)
    assert text == 'Press or to run' and [i.place for i in back] == [5, 7]
    assert mark('Pr ess or', (icon(4),)) == 'Pr ess or'  # In the middle of a word: the text changed since.


@pytest.mark.parametrize('worse', ['Press @ to run', 'Press O to run', 'Press to run', 'Press@to run'])
def test_a_misread_icon_is_recognized_as_the_same_line(worse):
    known = f'Press {MARKS[0]} to run'
    assert lacks_only_icons(known, worse)
    assert not lacks_only_icons(known, 'Press the to run') and not lacks_only_icons(known, worse + ' now')


class Provider:
    """Answers like the model: the words are Arabic, the names stay."""
    identity, settings = 'test', None

    def __init__(self, answer=None):
        self.asked, self.answer = [], answer

    async def translate(self, text, **_):
        self.asked.append(text)
        return self.answer(text) if self.answer else 'افتح ' + ' '.join(w for w in text.split() if w[:1] in 'XF' and w[1:].isdigit()) + ' الباب'


def service(tmp_path, provider):
    from arabic_lens.config import Settings
    from arabic_lens.storage import TranslationStore
    from arabic_lens.translation import TranslationService
    store = TranslationStore(tmp_path / 'words.db', Settings())
    return TranslationService(provider, store), store


def test_the_icon_goes_through_translation_once_and_no_pixels_are_kept(tmp_path):
    provider = Provider()
    translator, _ = service(tmp_path, provider)
    marked = f'The small {MARKS[0]} opens the old door'
    arabic, cached = asyncio.run(translator.translate(marked))
    assert arabic.count(MARKS[0]) == 1 and 'X1' not in arabic and not cached
    assert all(MARKS[0] not in text for text in provider.asked)
    again, cached = asyncio.run(translator.translate(marked))
    assert again == arabic and cached
    without, cached = asyncio.run(translator.translate('The small opens the old door'))
    assert not cached and MARKS[0] not in without  # Two different sentences.


def test_a_model_that_loses_the_icon_cannot_drop_or_double_it(tmp_path):
    for name, answer in (('lost', lambda text: 'افتح الباب'), ('twice', lambda text: 'X1 افتح X1 الباب' if 'X1' in text else 'افتح')):
        (tmp_path / name).mkdir()
        translator, _ = service(tmp_path / name, Provider(answer))
        arabic, _ = asyncio.run(translator.translate(f'The small {MARKS[0]} opens the old door'))
        assert arabic.count(MARKS[0]) == 1 and 'X1' not in arabic


def test_settled_prompts_keep_their_wording_with_icons_as_the_key():
    from arabic_lens.phrases import known_phrase
    assert known_phrase('Press X1 to open the map') == 'اضغط على X1 لفتح الخريطة'
    assert known_phrase('Press X1 / X2 to quit Binocular Mode') == 'اضغط على X1 / X2 للخروج من وضع المنظار'
    assert known_phrase('Press E or F to jump') == 'اضغط على E أو F للقفز'


def surface(text, icons, **changes):
    from arabic_lens.config import OverlaySettings
    from arabic_lens.overlay import ArabicSurface
    look = OverlaySettings()
    for name, value in changes.items():
        setattr(look, name, value)
    return ArabicSurface(look, text, icons=icons)


def test_the_picture_is_drawn_inside_the_arabic_line_at_the_size_of_the_type():
    app = QApplication.instance() or QApplication([])
    where = {}
    for text in (f'اضغط {MARKS[0]} لفتح الخريطة', f'{MARKS[0]} اضغط لفتح الخريطة', f'اضغط لفتح الخريطة {MARKS[0]}'):
        view = surface(text, (icon(4, (30, 220, 30)),))
        drawn = view.grab().toImage().convertToFormat(QImage.Format_RGB32)
        pixels = np.frombuffer(drawn.constBits(), np.uint8).reshape(drawn.height(), drawn.width(), 4)
        green = (pixels[:, :, 1] > 170) & (pixels[:, :, 0] < 110) & (pixels[:, :, 2] < 110)
        ys, xs = np.nonzero(green)
        count, _, parts, _ = cv2.connectedComponentsWithStats(green.astype(np.uint8))
        assert sum(part[4] > 20 for part in parts[1:]) == 1  # Once: no shadow, no second copy.
        cap = QFontMetricsF(view.document.defaultFont()).capHeight() * drawn.devicePixelRatio()
        assert .8 * cap < ys.max() - ys.min() < 1.5 * cap
        where[text] = (xs.min() + xs.max()) / 2 / drawn.width()
    middle, first, last = where.values()
    assert last < middle < first  # Right to left, with the words.
    assert MARKS[0] not in surface(f'اضغط {MARKS[0]}', ()).document.toPlainText()


@pytest.mark.parametrize('pitch', [0, 27])
def test_a_row_with_an_icon_has_the_type_size_of_its_neighbours(pitch):
    app = QApplication.instance() or QApplication([])
    sizes = []
    for height, icons in ((18, ()), (15, (icon(4, size=1.7),))):  # No letter below the line in the second row.
        view = surface(f'اضغط {MARKS[0] if icons else ""} لفتح الخريطة', icons)
        view.fit_to_source(Rect(40, 100, 300, height), max_extra=60, line_height=18, line_pitch=pitch)
        sizes.append((view.document.defaultFont().pixelSize(), view.document.size().height()))
    assert sizes[0] == sizes[1]


def test_a_box_moves_up_over_its_icon_only_into_free_space():
    from arabic_lens.overlay import OverlayManager
    icons, box, source = (icon(4),), Rect(38, 98, 300, 27), Rect(40, 100, 296, 19)
    icons = (dataclasses.replace(icons[0], above=4, below=2),)
    lift = lambda avoid, drawn: OverlayManager._lift(icons, box, source, avoid, drawn, 18, 1)
    assert lift([], []) == 2
    row = Rect(40, 72, 300, 20)
    assert lift([row], []) == 0  # The row above will need up to 99 for its own size,
    assert lift([row], [Rect(38, 70, 304, 24)]) == 2  # unless it is drawn and did not.
    assert lift([row], [Rect(38, 70, 304, 27)]) == 0


def test_text_without_icons_is_laid_out_exactly_as_before():
    app = QApplication.instance() or QApplication([])
    with_none, without = surface('اضغط لفتح الخريطة', ()), surface('اضغط لفتح الخريطة', ())
    assert with_none.icons is None and with_none.size() == without.size() and with_none.overhang == (0, 0)


def test_a_seen_icon_survives_reads_that_take_it_for_a_letter():
    image, block, _ = picture(['Press', ('pad',), 'to use the map'])
    block, = find_icons(image, [block])
    scene, whole = TextScene('watch'), [Rect(0, 0, 760, 90)]
    now = time.monotonic()
    scene.reconcile([block], whole, image, now)
    segment, = scene.segments.values()
    first = segment.block.icons
    for step, worse in enumerate(('Press @ to use the map', 'Press to use the map', 'Press O to use the map', 'Press @ to use the map'), 1):
        reread = TextBlock(worse, Rect(block.rect.x + step % 2, block.rect.y, block.rect.w, block.rect.h))
        scene.reconcile([reread], whole, image, now + step * .3)
        assert segment.text == 'Press to use the map' and segment.block.icons == first
        assert segment.icons_remain(image)


def test_a_letter_gives_way_as_soon_as_the_icon_is_recognized():
    image, block, _ = picture(['Press', ('pad',), 'to use the map'])
    scene, whole, now = TextScene('watch'), [Rect(0, 0, 760, 90)], time.monotonic()
    scene.reconcile([TextBlock('Press @ to use the map', block.rect)], whole, image, now)
    segment, = scene.segments.values()
    segment.shown_key = segment.key
    settled = segment.changed
    scene.reconcile(find_icons(image, [block]), whole, image, now + .3)
    assert segment.block.icons and segment.text == 'Press to use the map'
    assert not segment.is_shown and segment.changed == settled  # Due at once, without settling again.


def test_another_button_in_the_same_sentence_is_noticed():
    first, block, _ = picture(['Press', ('green:A',), 'to use the map'])
    second, other, _ = picture(['Press', ('red:B',), 'to use the map'])
    scene, whole, now = TextScene('watch'), [Rect(0, 0, 760, 90)], time.monotonic()
    scene.reconcile(find_icons(first, [block]), whole, first, now)
    segment, = scene.segments.values()
    segment.shown_key, segment.shown_icons = segment.key, segment.block.icons
    assert segment.is_shown and segment.icons_remain(first, still=True) and not segment.icons_remain(second, still=True)
    scene.reconcile(find_icons(first, [picture(['Press', ('green:A',), 'to use the map'])[1]]), whole, first, now + .3)
    assert segment.is_shown  # The same button again: nothing is redrawn.
    scene.reconcile(find_icons(second, [other]), whole, second, now + .6)
    assert not segment.is_shown and not same_picture(segment.block.icons[0], segment.shown_icons[0])


def test_icons_travel_with_a_label_that_slides():
    image, block, _ = picture(['Press', ('pad',), 'to use the map'])
    block, = find_icons(image, [block])
    scene = TextScene('watch')
    scene.reconcile([block], [Rect(0, 0, 760, 90)], image, time.monotonic())
    segment, = scene.segments.values()
    moved = np.zeros((200, 900, 4), np.uint8) + 28
    moved[60:150, 100:860] = image
    gray = cv2.cvtColor(moved, cv2.COLOR_BGRA2GRAY)
    r = segment.rect
    segment.slide(Rect(r.x + 100, r.y + 60, r.w, r.h), gray, time.monotonic())
    assert segment.icons_remain(moved)
    assert still_there(segment.block.icons[0], image[block.icons[0].rect.y:block.icons[0].rect.bottom,
                                                     block.icons[0].rect.x:block.icons[0].rect.right])


def test_a_key_read_as_a_foreign_sign_does_not_cost_the_sentence():
    from arabic_lens.bundled_reader import UNREAD_PICTURE, pictures_apart

    def glyphs(text):
        return [[c, .9, i / len(text), (i + 1) / len(text)] for i, c in enumerate(text)]
    kept = ''.join(g[0] for g in pictures_apart(glyphs('Press 国 to pick up the key')))
    assert kept.split() == ['Press', UNREAD_PICTURE, 'to', 'pick', 'up', 'the', 'key']
    assert ''.join(g[0] for g in pictures_apart(glyphs('国目日'))) == '国目日'  # Still thrown away later.
    assert pictures_apart(plain_glyphs := glyphs('Good luck')) is plain_glyphs
