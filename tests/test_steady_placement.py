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
