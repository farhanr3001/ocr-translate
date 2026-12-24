"""Boxes sit exactly on the words and stay there while the words stand still."""
import asyncio
import math
from types import SimpleNamespace
import cv2
import numpy as np
import pytest
from arabic_lens.models import Rect, TextBlock
from arabic_lens.scene import TextScene


@pytest.fixture
def qt():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_boxes_from_a_picture_windows_judged_tilted_are_turned_back():
    from arabic_lens.ocr import level_lines
    width, height, angle = 1920, 1080, -3.5
    turn, true = math.radians(-angle), (180.0, 246.0)  # A word near the left edge.
    x, y = true[0] - width / 2, true[1] - height / 2
    seen = (width / 2 + x * math.cos(turn) - y * math.sin(turn), height / 2 + x * math.sin(turn) + y * math.cos(turn))
    assert math.dist(seen, true) > 45
    word = SimpleNamespace(text='TAGGING', bounding_rect=SimpleNamespace(x=seen[0] - 55, y=seen[1] - 15, width=110, height=30))
    result = SimpleNamespace(text_angle=angle, lines=[SimpleNamespace(text='TAGGING', words=[word])])
    box = level_lines(result, width, height)[0].words[0].bounding_rect
    assert math.dist((box.x + 55, box.y + 15), true) < .01
    level = SimpleNamespace(text_angle=None, lines=result.lines)
    assert level_lines(level, width, height) is result.lines


def test_windows_ocr_places_words_of_a_tilted_picture(qt):
    pytest.importorskip('winrt.windows.media.ocr')
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QTransform
    from arabic_lens.ocr import WindowsOcrProvider
    provider = WindowsOcrProvider()
    if provider.engine is None:
        pytest.skip('English OCR is not installed')
    w, h = 1600, 900
    image = QImage(w, h, QImage.Format_RGB888)
    image.fill(QColor(20, 26, 34))
    font = QFont('Segoe UI')
    font.setPixelSize(28)
    turn = QTransform().translate(w / 2, h / 2).rotate(3.5).translate(-w / 2, -h / 2)
    painter = QPainter(image)
    painter.setFont(font)
    painter.setPen(QColor('white'))
    painter.setTransform(turn)
    truth = {}
    for index, word in enumerate(('Objective', 'warehouse', 'Settings', 'Continue', 'distance', 'Commander')):
        x, y = 160 + 480 * (index % 3), 220 + 420 * (index // 3)
        painter.drawText(x, y, word)
        centre = turn.map(QPointF(x + QFontMetricsF(font).horizontalAdvance(word) / 2, y - 10))
        truth[word] = centre.x(), centre.y()
    painter.end()
    pixels = np.frombuffer(image.constBits(), np.uint8).reshape(h, image.bytesPerLine())[:, :w * 3].reshape(h, w, 3)[:, :, ::-1].copy()
    found = {line.text.strip(): line.rect for line in asyncio.run(provider.recognize(pixels))}
    placed = [math.dist((r.x + r.w / 2, r.y + r.h / 2), truth[word]) for word, r in found.items() if word in truth]
    assert len(placed) >= 4 and max(placed) <= 6


@pytest.mark.parametrize('dark', [True, False])
def test_a_coloured_word_beside_white_ones_belongs_to_the_line(dark):
    from arabic_lens.bundled_reader import tight
    image = np.full((60, 640, 3), 30 if dark else 225, np.uint8)
    white = (240, 240, 240) if dark else (20, 20, 20)
    cv2.putText(image, 'Aim along', (40, 38), 0, .9, (70, 50, 190), 2, cv2.LINE_AA)
    cv2.putText(image, 'where it crosses', (210, 38), 0, .9, white, 2, cv2.LINE_AA)
    background = image[0, 0].astype(int)
    columns = np.flatnonzero((np.abs(image.astype(int) - background).max(axis=2) > 60).any(axis=0))
    box = tight(image, Rect(26, 6, 460, 48))
    assert abs(box.x - columns[0]) <= 2 and abs(box.right - 1 - columns[-1]) <= 2


def test_the_line_ruled_under_a_heading_is_not_part_of_it():
    from arabic_lens.bundled_reader import tight
    image = np.full((60, 300, 3), 25, np.uint8)
    cv2.putText(image, 'TAGGING', (40, 34), 0, .9, (240, 240, 240), 2, cv2.LINE_AA)
    image[44:46] = (60, 50, 190)
    box = tight(image, Rect(28, 4, 200, 46))
    assert 36 <= box.x <= 42 and box.bottom <= 38


def test_the_first_letter_after_a_symbol_belongs_to_its_word():
    """The reader marks the middle of a letter; a symbol at the start of the
    line used to leave half a "C" uncovered beside the translation."""
    from arabic_lens.bundled_reader import LatinReader
    image = np.full((70, 420, 3), 25, np.uint8)
    cv2.fillPoly(image, [np.array([[30, 18], [42, 34], [30, 50], [18, 34]])], (230, 230, 230))
    cv2.putText(image, 'Cleaning the oven', (62, 44), cv2.FONT_HERSHEY_COMPLEX, .9, (240, 240, 240), 1, cv2.LINE_AA)
    start = 55 + int(np.flatnonzero((image[:, 55:] > 90).any(axis=(0, 2)))[0])
    words, _ = LatinReader().read_line(image, Rect(8, 10, 360, 48))
    first = next(rect for text, rect in words if text.endswith('leaning'))
    assert abs(first.x - start) <= 2


def picture(x=60, y=30, text='Press to continue'):
    image = np.full((100, 500, 4), 40, np.uint8)
    cv2.putText(image, text, (x, y + 20), 0, .8, (240, 240, 240, 255), 2, cv2.LINE_AA)
    return image


def read(scene, image, rect, now, text='Press to continue'):
    return scene.reconcile([TextBlock(text, rect)], [Rect(0, 0, 500, 100)], image, now)


def test_a_box_read_a_few_pixels_differently_does_not_move_still_words():
    scene, image = TextScene('watch-'), picture()
    identifier = read(scene, image, Rect(58, 28, 240, 28), 1.0)[0][0]
    for step, rect in enumerate([Rect(68, 28, 230, 28), Rect(58, 24, 240, 36), Rect(52, 30, 250, 26)]):
        _, updated, moved, removed, _ = read(scene, image, rect, 1.2 + step * .2)
        assert not updated and not moved and not removed
        assert scene.segments[identifier].rect == Rect(58, 28, 240, 28)


def test_words_that_really_move_are_followed():
    scene = TextScene('watch-')
    identifier = read(scene, picture(), Rect(58, 28, 240, 28), 1.0)[0][0]
    moved = read(scene, picture(x=68), Rect(68, 28, 240, 28), 1.2)[2]
    assert moved == [identifier] and scene.segments[identifier].rect.x == 68


def test_a_moved_anchor_is_not_dragged_back_to_its_first_sample():
    from arabic_lens.anchors import Anchor, VisualAnchors
    first, second = picture(), picture(x=90)
    gray = lambda image, r: cv2.cvtColor(image[r.y:r.bottom, r.x:r.right], cv2.COLOR_BGRA2GRAY)
    old, new, bounds = Rect(50, 28, 240, 28), Rect(88, 28, 240, 28), Rect(0, 0, 500, 100)
    anchors = VisualAnchors()
    anchors.items['a'] = Anchor(new, gray(second, new), (), float('inf'))
    assert anchors.update(second, bounds)[0] == []
    # What used to happen: the position changed, its sample did not.
    anchors.items['a'] = Anchor(new, gray(first, old), (), float('inf'))
    assert anchors.update(second, bounds)[0], 'the mismatch this guards against'


def test_every_line_of_a_font_measures_the_same_height():
    from arabic_lens.bundled_reader import full_line
    found = Rect(0, 0, 400, 40)
    heights = [full_line(text, Rect(5, top, 300, bottom - top), found).h for text, top, bottom in (
        ('stay by the gate', 8, 33), ('and the road is closed', 8, 27), ('on a sea or a moon', 13, 27), ('some gray pages', 13, 33))]
    assert max(heights) <= min(heights) * 1.12
    assert full_line('TAGGING 1/2', Rect(5, 8, 300, 19), found) == Rect(5, 8, 300, 19)


def drawn_overlay(qt, source, text, **options):
    from arabic_lens.config import Settings
    from arabic_lens.overlay import TranslationOverlay
    overlay = TranslationOverlay(Settings().overlay, text, True)
    overlay.fit_to_source(source, **options)
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    image = QImage(overlay.size(), QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    overlay.render(image)
    return overlay, image


@pytest.mark.parametrize('height, pitch', [(18, 0), (30, 0), (44, 0), (18, 26), (30, 36)])
def test_default_box_hides_the_words_beneath_up_to_their_corners(qt, height, pitch):
    source = Rect(200, 200, 160, height)
    overlay, image = drawn_overlay(qt, source, 'الوسم', max_extra=20, line_height=height, line_pitch=pitch)
    x, y = overlay.side_margin, overlay.fit_margin
    corners = [(x, y), (x + source.w - 1, y), (x, y + source.h - 1),
               (x + source.w - 1, y + source.h - 1), (x + source.w // 2, y)]
    assert all(image.pixelColor(x, y).alpha() >= 235 for x, y in corners)


@pytest.mark.parametrize('schema', [8, 9])
@pytest.mark.parametrize('saved, expected', [(78, 95), (None, 95), (54, 54), (100, 100), (0, 0)])
def test_only_the_old_default_background_becomes_less_see_through(tmp_path, saved, expected, schema):
    import json
    from arabic_lens.config import SettingsService
    overlay = {'font_size': 27} | ({} if saved is None else {'background_opacity': saved})
    (tmp_path / 'settings.json').write_text(json.dumps({'schema_version': schema, 'overlay': overlay}), encoding='utf-8')
    service = SettingsService(tmp_path)
    assert service.settings.overlay.background_opacity == expected and service.settings.overlay.font_size == 27
    service.settings.overlay.background_opacity = 78  # Chosen after the change: kept.
    service.save()
    assert SettingsService(tmp_path).settings.overlay.background_opacity == 78


def test_a_heading_is_covered_evenly_and_a_wrapped_label_goes_on_below(qt):
    source = Rect(200, 200, 160, 30)
    heading, _ = drawn_overlay(qt, source, 'الوسم', max_extra=20, line_height=30)
    above, below = heading.fit_margin, heading.height() - source.h - heading.fit_margin
    assert above >= 2 and abs(above - below) <= 1 and heading.side_margin == 2
    label, _ = drawn_overlay(qt, Rect(200, 200, 60, 30), 'إبقاء الهدف في وسط الشاشة دائمًا', max_extra=0, line_height=30)
    assert label.height() > 60 and label.fit_margin == 2


def test_a_paragraph_box_reaches_both_ends_of_the_longest_row(qt):
    source = Rect(200, 200, 400, 51)
    text = 'بدلاً من ذلك، يمكنك استخدام نظام الشبكة الديناميكي الجديد لقياس مسافة هدفك.'
    overlay, image = drawn_overlay(qt, source, text, max_extra=0, line_height=22)
    assert overlay.paragraph
    assert overlay.width() >= source.w + overlay.side_margin * 2
    for x in (overlay.side_margin, overlay.side_margin + source.w - 1):
        assert image.pixelColor(x, overlay.fit_margin + 4).alpha() > 230
