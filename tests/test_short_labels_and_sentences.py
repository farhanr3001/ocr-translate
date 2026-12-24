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
    ('Hold E to open the door', 'Press and hold E to open the door'), ('Hold [RT] to aim', 'Press and hold [RT] to aim'),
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
