"""The bundled readers: captions over scenery, and Arabic lines with numbers."""
import asyncio
import sys

import cv2
import numpy as np
import pytest

from arabic_lens import bundled_reader
from arabic_lens.bundled_reader import ArabicOcrProvider, ArabicReader, LatinReader, Network, clean_arabic, logical_order
from arabic_lens.config import Settings
from arabic_lens.ocr import OcrService, WindowsOcrProvider
from arabic_lens.text import READOUT, TextFilterService, normalize


def scenery(seed, shape=(360, 640)):
    """Grass-like texture: fine, bright and different in every frame."""
    noise = np.random.default_rng(seed).normal(118, 46, shape + (3,)).clip(0, 255).astype(np.uint8)
    return cv2.GaussianBlur(noise, (3, 3), 0)


def caption(text, seed, place=(60, 200)):
    frame = scenery(seed)
    for color, thickness in (((12, 12, 12), 6), ((245, 245, 245), 2)):
        cv2.putText(frame, text, place, cv2.FONT_HERSHEY_SIMPLEX, .8, color, thickness, cv2.LINE_AA)
    return frame


def test_captions_over_busy_scenery_are_read_with_word_positions():
    reader = LatinReader()
    for seed, text in enumerate(('Meet me at the old bridge.', 'You need 45 gold coins')):
        lines = reader.lines(caption(text, seed), .67)
        assert [' '.join(word.text for word in line.words) for line in lines] == [text]
        words = lines[0].words
        lefts = [word.bounding_rect.x for word in words]
        assert lefts == sorted(lefts) and abs(lefts[0] - 60) < 14
        assert all(abs(word.bounding_rect.y + word.bounding_rect.height / 2 - 192) < 14 for word in words)


def test_empty_scenery_gives_no_text():
    reader = LatinReader()
    assert all(not reader.lines(scenery(seed), .67) for seed in range(4))


def test_a_pc_without_english_windows_ocr_still_reads(monkeypatch):
    provider = WindowsOcrProvider()
    provider.engine = None
    provider._load_reader()
    page = np.full((120, 560, 3), 250, np.uint8)
    cv2.putText(page, 'Open the settings and choose a language.', (20, 60), cv2.FONT_HERSHEY_SIMPLEX, .7, (20, 20, 20), 2, cv2.LINE_AA)
    blocks = asyncio.run(OcrService(provider, TextFilterService(Settings())).read(page))
    assert [normalize(block.text) for block in blocks] == ['open the settings and choose a language']


def test_reader_that_cannot_start_leaves_windows_ocr_working(monkeypatch):
    provider = WindowsOcrProvider()
    monkeypatch.setattr(bundled_reader, 'LatinReader', lambda: (_ for _ in ()).throw(OSError('missing')))
    assert asyncio.run(provider.recognize_moving(scenery(1))) is None
    page = np.full((90, 460, 3), 250, np.uint8)
    cv2.putText(page, 'The gate is open now.', (20, 50), cv2.FONT_HERSHEY_SIMPLEX, .8, (20, 20, 20), 2, cv2.LINE_AA)
    blocks = asyncio.run(OcrService(provider, TextFilterService(Settings())).read(page, moving=True))
    assert 'gate is open' in blocks[0].text


def test_opencv_runs_the_networks_where_onnx_runtime_cannot_load(monkeypatch):
    monkeypatch.setitem(sys.modules, 'onnxruntime', None)
    network = Network(bundled_reader.DATA / 'latin.onnx')
    assert network.session is None
    monkeypatch.undo()
    usual = Network(bundled_reader.DATA / 'latin.onnx')
    if usual.session is None:
        pytest.skip('ONNX Runtime is not installed')
    for width in (160, 320, 160):
        tensor = np.random.default_rng(width).normal(0, .5, (1, 3, 48, width)).astype(np.float32)
        assert np.allclose(network.run(tensor), usual.run(tensor), atol=1e-3)


def test_numbers_keep_their_order_inside_arabic():
    assert logical_order('4 مقر بابلا') == 'الباب رقم 4'
    assert logical_order('03:32 ةعاسلا') == 'الساعة 03:32'
    assert logical_order('ايرهش $19.99') == '$19.99 شهريا'
    assert clean_arabic('حتىالساعة ٢٣:٣٠') == 'حتى الساعة 23:30'
    assert clean_arabic('٤٥٪') == '45%'


ARABIC_LINES = ['عليك العثور على المفتاح قبل غروب الشمس.', 'هل وصلت إلى المحطة؟', 'أنا أنتظرك عند الباب رقم 4',
                'لديك 1,250 قطعة ذهبية', 'النقاط ٢٠٠', 'خصم 50% حتى الساعة 23:30']


@pytest.fixture(scope='module')
def draw_arabic():
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])

    def draw(lines, size=24):
        image = QImage(760, 60 * len(lines) + 20, QImage.Format_RGB888)
        image.fill(QColor('#15181d'))
        painter = QPainter(image)
        font = QFont('Segoe UI')
        font.setPixelSize(size)
        painter.setFont(font)
        painter.setPen(QColor('#f2f2f2'))
        painter.setLayoutDirection(Qt.RightToLeft)
        for index, line in enumerate(lines):
            painter.drawText(QRect(20, 10 + 60 * index, 720, 56), Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter, line)
        painter.end()
        data = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())
        return data[:, :760 * 3].reshape(image.height(), 760, 3)[:, :, ::-1].copy()
    draw.app = app
    return draw


def test_arabic_lines_are_read_in_order_with_their_numbers(draw_arabic):
    blocks = ArabicReader().read(draw_arabic(ARABIC_LINES))
    assert [normalize(block.text) for block in blocks] == [normalize(clean_arabic(line)) for line in ARABIC_LINES]
    assert all(abs(block.rect.right - 740) < 14 for block in blocks)


def test_an_unchanged_arabic_screen_is_not_read_again(draw_arabic):
    reader = ArabicReader()
    image = draw_arabic(ARABIC_LINES[:3])
    first = [block.text for block in reader.read(image)]
    reader.read_line = lambda crop: pytest.fail('read twice')
    assert [block.text for block in reader.read(image)] == first


def test_arabic_provider_reports_values_separately(draw_arabic):
    provider = ArabicOcrProvider()
    blocks = asyncio.run(OcrService(provider, TextFilterService(Settings(source_language='ar'))).read(
        draw_arabic(['هل وصلت إلى المحطة؟', '85 / 100'])))
    assert [normalize(block.text) for block in blocks] == [normalize('هل وصلت إلى المحطة؟')]
    assert len(provider.last_values) == 1


@pytest.mark.parametrize('text,value', [('9m/s', True), ('117 m', True), ('×4.0', True), ('200-', True), ('30 fps', True),
                                        ('Level 7', False), ('5 gold coins', False), ('2 more to go', False), ('3 enemies', False)])
def test_gauges_and_timers_stay_in_the_game(text, value):
    assert bool(READOUT.fullmatch(text)) is value
