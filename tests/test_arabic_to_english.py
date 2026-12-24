"""Arabic on screen, English shown: reading, grouping, translating and placing."""
import asyncio
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from arabic_lens.config import Settings
from arabic_lens.engine import Engine
from arabic_lens.localization import LocalizationService
from arabic_lens.models import Rect, TextBlock, Translation
from arabic_lens.offline import TranslationProvider
from arabic_lens.overlay import OverlayManager
from arabic_lens.scene import settle_delay
from arabic_lens.storage import TranslationStore
from arabic_lens.text import TextFilterService, group_lines, normalize
from arabic_lens.translation import TranslationService
from arabic_lens.ui import SettingsWindow


@pytest.fixture(scope='module')
def qt():
    return QApplication.instance() or QApplication([])


def lines(*rows, h=20):
    return [TextBlock(text, Rect(x, y, w, h)) for text, x, y, w in rows]


def test_direction_is_a_setting_that_stays_english_to_arabic_by_default():
    assert Settings().source_language == 'en'
    assert TextFilterService(Settings()).reason(TextBlock('اعثر على المفتاح قبل الغروب', Rect(0, 0, 200, 20)))
    assert not TextFilterService(Settings(source_language='ar')).reason(TextBlock('اعثر على المفتاح قبل الغروب', Rect(0, 0, 200, 20)))


@pytest.mark.parametrize('text', ['Open the settings', '12:45', '85 / 100', 'x', 'ا', '§± ~ 3'])
def test_arabic_reading_leaves_other_text_alone(text):
    assert TextFilterService(Settings(source_language='ar')).reason(TextBlock(text, Rect(0, 0, 90, 20)))


def test_ignored_words_also_match_their_arabic_wording():
    settings = Settings(source_language='ar', filter_ui=True)
    settings.ignored, settings.ignored_translations = ['Back', 'Cancel'], {'Back': 'رجوع', 'Cancel': 'إلغاء'}
    reasons = TextFilterService(settings)
    assert reasons.reason(TextBlock('إلغاء', Rect(0, 0, 50, 20))) == 'simple UI label'
    assert reasons.reason(TextBlock('الغاء', Rect(0, 0, 50, 20))) == 'simple UI label'  # Often typed without hamza.
    assert not reasons.reason(TextBlock('إلغاء الطلب الأخير', Rect(0, 0, 150, 20)))  # Whole entries only.


def test_arabic_paragraph_joins_from_its_right_edge_and_speakers_stay_apart():
    paragraph = group_lines(lines(('ذهب الفريق إلى المدينة القديمة في الصباح الباكر ثم عاد', 100, 100, 500),
                                  ('إلى المخيم قبل أن تغرب الشمس.', 330, 126, 270)))
    assert [block.text for block in paragraph] == [
        'ذهب الفريق إلى المدينة القديمة في الصباح الباكر ثم عاد إلى المخيم قبل أن تغرب الشمس.']
    chat = group_lines(lines(('سارة: هل وصلت إلى المحطة الآن', 300, 100, 300), ('أحمد: نعم أنا أنتظرك عند الباب', 290, 126, 310)))
    assert len(chat) == 2
    menu = group_lines(lines(('1. افتح الباب الخلفي', 400, 100, 200), ('2. أغلق النافذة الكبيرة', 390, 126, 210)))
    assert len(menu) == 2


def test_comparison_ignores_vowel_marks_and_hamza():
    assert normalize('أَهْلًا') == normalize('اهلا')
    assert normalize('الإعدادات') == normalize('الاعدادات')
    assert settle_delay('اعثر على المفتاح.') < settle_delay('اعثر على المفتاح') < settle_delay('ال')


def test_arabic_becomes_english_with_exact_values(tmp_path):
    async def scenario():
        settings = Settings(source_language='ar')
        store = TranslationStore(tmp_path / 'ar.db', settings)
        provider = TranslationProvider(settings)
        service = TranslationService(provider, store)
        try:
            english, _ = await service.translate('عليك العثور على المفتاح قبل غروب الشمس.')
            assert 'key' in english.lower() and 'sunset' in english.lower()
            assert (await service.translate('الإعدادات'))[0] == 'Settings'
            price, _ = await service.translate('السعر ٢٥٫٥٠ ريال حتى الساعة 23:30')
            assert '25.50' in price and '23:30' in price
            assert not re.search('[\u0621-\u064a]', price)
            assert (await service.translate('Windows 11'))[0] == 'Windows 11'
            assert store.get('الإعدادات') == 'Settings'
            arabic_model = provider.local
            settings.source_language = 'en'
            assert store.get('الإعدادات') is None  # The two directions never share a cache.
            assert provider.local is not arabic_model
            back, _ = await service.translate('You need to find the key before sunset.')
            assert 'المفتاح' in back
            await provider.release_unused()
            assert list(provider.locals) == ['en']
        finally:
            await provider.close()
            store.close()
    asyncio.run(scenario())


def test_reader_follows_the_chosen_language(monkeypatch):
    from types import SimpleNamespace
    engine = SimpleNamespace(settings=Settings(), ocr=None)
    english = Engine._get_ocr(engine)
    assert Engine._get_ocr(engine) is english and type(english.provider).__name__ == 'WindowsOcrProvider'
    engine.settings.source_language = 'ar'
    assert type(Engine._get_ocr(engine).provider).__name__ == 'ArabicOcrProvider'
    engine.settings.source_language = 'en'
    assert type(Engine._get_ocr(engine).provider).__name__ == 'WindowsOcrProvider'


def test_english_covers_the_arabic_and_grows_to_its_left(qt):
    settings = Settings(source_language='ar')
    settings.overlay.fade_ms, settings.overlay.position = 0, 'Replace'
    manager = OverlayManager(settings, lambda error: None)
    source = Rect(600, 200, 150, 26)
    manager.show(Translation('one', 'هل وصلت إلى المحطة؟', 'Have you reached the station yet, or are you still on the way?', source))
    mirrored = OverlayManager(Settings(overlay=settings.overlay), lambda error: None)
    mirrored.show(Translation('one', 'Reached the station?', 'هل وصلت إلى المحطة أم ما زلت في الطريق إليها الآن؟', source))
    qt.processEvents()
    english, arabic = manager.windows['one'], mirrored.windows['one']
    try:
        assert english.document.defaultTextOption().textDirection() == Qt.LeftToRight
        assert arabic.document.defaultTextOption().textDirection() == Qt.RightToLeft
        if english.capture_excluded and arabic.capture_excluded:
            # Both cover the source; one grows left of it, the other right.
            for overlay in (english, arabic):
                assert overlay.x() <= source.x and overlay.x() + overlay.width() >= source.right
                assert overlay.y() <= source.y and overlay.y() + overlay.height() >= source.bottom - 1
            assert english.x() + english.width() - source.right <= source.x - arabic.x() + 2
            assert source.x - english.x() >= english.x() + english.width() - source.right
    finally:
        manager.clear()
        mirrored.clear()


def test_settings_offer_a_from_and_into_choice(qt, tmp_path):
    settings = Settings()
    store = TranslationStore(tmp_path / 'ui.db', settings)
    window = SettingsWindow(settings, LocalizationService(settings), store)
    asked = []
    window.apply_requested.connect(asked.append)
    try:
        assert (window.language_from.currentData(), window.language_into.currentData()) == ('en', 'ar')
        window.language_into.setCurrentIndex(window.language_into.findData('en'))
        assert (window.language_from.currentData(), window.language_into.currentData()) == ('ar', 'en')
        qt.processEvents()
        assert asked == [{'source_language': 'ar'}]
        settings.source_language = 'ar'
        window.rebuild(2)
        assert (window.language_from.currentData(), window.language_into.currentData()) == ('ar', 'en')
        assert 'Arabic' in window.translation_input.placeholderText()
    finally:
        window.hide()
        window.deleteLater()
        store.close()
