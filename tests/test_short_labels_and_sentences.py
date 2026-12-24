"""Interface words, instructions and several sentences in one line."""
import asyncio
import pytest
from arabic_lens.languages import ARABIC_LABELS, arabic_label, is_arabic, plain_instruction, sentences


@pytest.mark.parametrize('text, arabic', [('Save', 'حفظ'), ('VOLUME', 'مستوى الصوت'), ('Game Over', 'انتهت اللعبة'),
    ('Loading...', 'جارٍ التحميل...'), (' Main  menu ', 'القائمة الرئيسية'), ('Difficulty:', 'الصعوبة:'),
    ('Stop!', None), ('No.', None), ('Save the villagers', None), ('Level 7', None), ('', None)])
def test_bare_interface_words_have_their_usual_meaning(text, arabic):
    assert arabic_label(text) == arabic


def test_every_label_is_arabic_and_lower_case():
    assert all(key == key.lower() and is_arabic(value) for key, value in ARABIC_LABELS.items())


@pytest.mark.parametrize('text, parts', [
    ('Now, shoot this target. Aim for the head.', ['Now, shoot this target.', 'Aim for the head.']),
    ('Wait. Did you hear that? Someone is coming.', ['Wait.', 'Did you hear that?', 'Someone is coming.']),
    ('Dr. Smith met J. Brown at No. 5.', ['Dr. Smith met J. Brown at No. 5.']),
    ('It costs 3.50 today. See version 1.2.', ['It costs 3.50 today.', 'See version 1.2.']),
    ('هل وصلت؟ أنا هنا.', ['هل وصلت؟', 'أنا هنا.']), ('No full stop', ['No full stop'])])
def test_sentences_are_told_apart(text, parts):
    assert sentences(text) == parts


@pytest.mark.parametrize('text, rewritten', [('Hold to go prone', 'Press and hold to go prone'),
    ('Hold E to open the door', 'Press and hold E to open the door'), ('Hold [RT] to aim', 'Press and hold [RT] to aim the weapon'),
    ('Hold left mouse button to fire', 'Press and hold left mouse button to fire'),
    ('Hold on to me!', 'Hold on to me!'), ('Hold fire until I say so.', 'Hold fire until I say so.'),
    ('Hold him to his word.', 'Hold him to his word.')])
def test_hold_a_key_is_an_instruction(text, rewritten):
    assert plain_instruction(text) == rewritten


def test_real_model_keeps_every_sentence_and_the_speaker():
    from arabic_lens.config import Settings
    from arabic_lens.offline import TranslationProvider
    from arabic_lens.translation import TranslationService

    class Store:
        def get(self, text): return None
        def put(self, text, arabic): pass

    async def scenario():
        provider = TranslationProvider(Settings(provider='Built-in offline'))
        service = TranslationService(provider, Store())
        try:
            return [(await service.translate(text))[0] for text in (
                'HANDLER: Now, shoot this target. Aim for the head.', 'HANDLER: Take out your rifle and see for yourself.')]
        finally:
            await provider.close()
    first, second = asyncio.run(scenario())
    assert 'الرأس' in first and 'الهدف' in first
    assert first.split(':')[0] == second.split(':')[0] and is_arabic(first.split(':')[0])


@pytest.mark.parametrize('text, arabic', [
    ('Hold to go prone', 'اضغط مطولاً للانبطاح'), ('Hold E to open the door.', 'اضغط مطولاً على E لفتح الباب.'),
    ('Press and hold [RT] to aim', 'اضغط مطولاً على [RT] للتصويب'), ('PRESS TO OPEN THE TUTORIAL', 'اضغط لفتح الشرح التعليمي'),
    ('Press C2 to quit Binocular Mode', 'اضغط على C2 للخروج من وضع المنظار'), ('Hold @ to Stabilize Weapon', 'اضغط مطولاً على @ لتثبيت السلاح'),
    ('Quit to desktop', 'الخروج إلى سطح المكتب'), ('Aim for the head.', 'صوّب نحو الرأس.'), ('Are you sure?', 'هل أنت متأكد؟'),
    ('TAGGING PRACTICE', 'تدريب على وضع العلامات'), ('Let’s go!', 'هيا بنا!')])
def test_prompts_and_stock_phrases_have_one_settled_translation(text, arabic):
    from arabic_lens.phrases import known_phrase
    assert known_phrase(text) == arabic


@pytest.mark.parametrize('text', ['Hold on to me!', 'I want to go prone', 'Press the button to open the gate', 'He told me to get out of here',
                                  'Press E to befriend the dragon', 'Press charges to win', 'Never mind the noise', ''])
def test_ordinary_sentences_are_left_to_the_model(text):
    from arabic_lens.phrases import known_phrase
    assert known_phrase(text) is None


@pytest.mark.parametrize('text, arabic', [
    ('Sprint Left Shift', 'الركض السريع Left Shift'), ('Sprint Left Shit', 'الركض السريع Left Shift'), ('SPRINT LEFT SHIFT', 'الركض السريع LEFT SHIFT'),
    ('Jump Space', 'القفز Space'), ('Reload [R]', 'إعادة التلقيم [R]'), ('KickF', 'الركل F'), ('Interact: E', 'التفاعل E'), ('[Space] Jump', '[Space] القفز'),
    ('Skip [Hold]', 'التخطي (اضغط مطولاً)'), ('Skip [Hold)', 'التخطي (اضغط مطولاً)'), ('(Hold) Skip', '(اضغط مطولاً) التخطي'),
    ('Talk Hold E', 'التحدث: اضغط مطولاً على E'), ('Hold Left Shit to sprint', 'اضغط مطولاً على Left Shift للركض السريع'),
    ('Hold F', 'اضغط مطولاً على F'), ('Hold', 'اضغط مطولاً'), ('14 in.', '14 بوصة'), ('6 ft', '6 قدم')])
def test_control_hints_keep_the_name_of_their_key(text, arabic):
    from arabic_lens.offline import OfflineTranslationProvider
    provider = OfflineTranslationProvider()  # Settled words need no model.
    assert asyncio.run(provider.translate(text)) == arabic
    assert provider.model is None


@pytest.mark.parametrize('text', ['Outer Space', 'Open Space', 'Night Shift', 'Close Tab', 'Search Tab', 'Plan B', 'Vitamin C', 'Turn left', 'DROP IT',
                                  'Take A', 'Buy 2', 'Hold on', 'HOLD TO', '[Sighs] Come on', 'Door creaks [Loud]', 'Call (on hold)',
                                  'I need space', 'He stood on the left', 'Left click to attack', 'Press Enter', 'She got the night shift.'])
def test_words_that_only_look_like_a_key_are_translated(text):
    from arabic_lens.phrases import control_hint, known_phrase
    assert control_hint(text) is None and known_phrase(text) is None


@pytest.mark.parametrize('text, arabic', [('Day 4 Thu 221 PM', 'اليوم 4، الخميس، 2:21 مساءً'), ('Day 4 Thu 1105 AM', 'اليوم 4، الخميس، 11:05 صباحًا'),
                                          ('Sun.', 'الأحد'), ('Sun', None), ('Thu 981 PM', None), ('Day 4 Thu 221', None)])
def test_a_time_without_its_colon_and_a_weekday(text, arabic):
    from arabic_lens.phrases import known_phrase
    assert known_phrase(text) == arabic


def test_fixed_phrases_are_clean_arabic():
    import re
    from arabic_lens.phrases import ACTIONS, PHRASES
    for english, arabic in {**ACTIONS, **PHRASES}.items():
        assert english == english.lower() and re.fullmatch("[a-z' ]+", english), english
        assert re.fullmatch('[\u0621-\u0652 ]+', arabic), english
    assert all(arabic.startswith('ل') for arabic in ACTIONS.values())


def test_no_space_is_left_before_arabic_punctuation():
    from arabic_lens.text import clean_translation
    assert clean_translation('الآن ، أطلق النار. هل فهمت ؟') == 'الآن، أطلق النار. هل فهمت؟'


@pytest.mark.parametrize('text, arabic', [('Day 4 Thu 11:51 AM', 'اليوم 4، الخميس، 11:51 صباحًا'), ('Fri. 5', 'الجمعة 5'), ('Sun 7, 2:40 pm', 'الأحد 7، 2:40 مساءً'),
    ('11:51 AM', '11:51 صباحًا'), ('Wednesday 9:05', 'الأربعاء، 9:05'), ('Sun', None), ('11:51', None), ('Day 4', None), ('Sunny 7:30', None), ('Sat on 5', None)])
def test_calendar_lines_need_no_model(text, arabic):
    from arabic_lens.phrases import clock
    assert clock(text) == arabic


@pytest.mark.parametrize('text, plain', [('Check the supply chest now', 'Check the supplies crate now'), ('Open the chest', 'Open the crate'),
    ('My chest hurts', 'My chest hurts'), ('Share your loot', 'Share your spoils'), ('Loot the body', 'Loot the body'),
    ('Hold F2 and select the slot', 'Press and hold F2 and select the slot'), ('Hold on and wait', 'Hold on and wait'),
    ('Press and hold F2 and select it', 'Press and hold F2 and select it'),
    ('With a bow equipped, press Q to aim.', 'After equipping a bow, press Q to aim the weapon.'),
    ('Unequip them by holding \ue000.', 'Unequip them by pressing and holding \ue000.'), ('Win by holding Rome', 'Win by holding Rome'),
    ('With your pickaxe equipped, press E', 'After equipping your pickaxe, press E'),
    ('Press CTRL to aim at it', 'Press CTRL to aim the weapon at it'), ('I want to aim at it', 'I want to aim at it')])
def test_game_words_are_said_plainly(text, plain):
    from arabic_lens.phrases import plainer
    assert plainer(text) == plain
