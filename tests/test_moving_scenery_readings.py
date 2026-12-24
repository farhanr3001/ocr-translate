"""Words over moving scenery: OCR noise is not an edit, and an edit is not noise."""
import cv2
import numpy as np
import pytest

from arabic_lens.models import Rect, TextBlock
from arabic_lens.readings import (background_moves, believable, numbers, partial_reread, quality,
    same_line_reread, swap_numbers, text_appeared, words_remain)
from arabic_lens.scene import TextScene

AREA = Rect(0, 0, 640, 200)


def scenery(seed, still=False):
    if still:
        return np.full((200, 640, 3), 40, np.uint8)
    noise = np.random.default_rng(seed).integers(20, 150, (26, 80, 3), np.uint8)
    return cv2.resize(noise, (640, 200), interpolation=cv2.INTER_CUBIC)


def draw(image, text, at=(40, 110)):
    image = image.copy()
    cv2.putText(image, text, at, cv2.FONT_HERSHEY_SIMPLEX, .9, (0, 0, 0), 6, cv2.LINE_AA)
    cv2.putText(image, text, at, cv2.FONT_HERSHEY_SIMPLEX, .9, (255, 255, 255), 2, cv2.LINE_AA)
    return image


def block(text, drawn=None, at=(40, 110)):
    (w, h), base = cv2.getTextSize(drawn or text, cv2.FONT_HERSHEY_SIMPLEX, .9, 2)
    return TextBlock(text, Rect(at[0], at[1] - h, w, h + base))


def read(scene, text, image, now, drawn=None):
    return scene.reconcile([block(text, drawn)] if text else [], [AREA], image, now)


def only(scene):
    assert len(scene.segments) == 1, [s.text for s in scene.segments.values()]
    return next(iter(scene.segments.values()))


def test_garbled_rereads_keep_the_good_wording_and_do_not_restart_the_clock():
    scene, line = TextScene('t'), 'Platform is ready now'
    read(scene, line, draw(scenery(1), line), 1.0)
    first = only(scene).changed
    for step, noisy in enumerate(['Platforrn is reädy now', 'Platform is ready now', '•ePlatform is ready now'], 2):
        read(scene, noisy, draw(scenery(step), line), 1 + step / 10, drawn=line)
    segment = only(scene)
    assert segment.text == line and segment.changed == first


def test_a_better_reading_replaces_a_garbled_first_one():
    scene, line = TextScene('t'), 'Security check in progress'
    read(scene, 'Sesyrity check in progress', draw(scenery(1), line), 1.0, drawn=line)
    _, updated, *_ = read(scene, line, draw(scenery(2), line), 1.1)
    assert only(scene).text == line and updated == [only(scene).id]


def test_the_last_word_read_apart_is_no_text_of_its_own():
    scene, line, short = TextScene('t'), 'Keep the target in view to Tag him', 'Keep the target in view to Tag'
    for step in (1, 2):
        read(scene, line, draw(scenery(step), line), 1 + step / 10)
    whole = only(scene).rect
    left = block(short)
    last = TextBlock('him', Rect(left.rect.right + 14, left.rect.y - 3, whole.right - left.rect.right - 14, left.rect.h + 2))
    for step in range(3, 7):
        added, *_ = scene.reconcile(scene.rejoined([left, last]), [AREA], draw(scenery(step), line), 1 + step / 10)
        assert not added and only(scene).text == line and only(scene).rect.w == whole.w
    # Another short text beside the line stays a text of its own.
    other = TextBlock('Skip', Rect(whole.right + 20, whole.y, 50, whole.h))
    kept = scene.rejoined([left, last, other])
    assert [b.text for b in kept] == [line, 'Skip']
    # Two pieces that are not the known row are left as they were read.
    apart = [left, TextBlock('Exit', last.rect)]
    assert scene.rejoined(apart) == apart


def test_a_missed_read_keeps_words_that_are_still_drawn_but_not_forever():
    scene, line = TextScene('t'), 'Wait here for the next train'

    def plain(seed):  # Grass-like scenery touching letters that have no outline.
        grass = cv2.resize(np.random.default_rng(seed).integers(0, 170, (40, 120, 3), np.uint8), (640, 200))
        return cv2.putText(grass, line, (40, 110), cv2.FONT_HERSHEY_SIMPLEX, .9, (255, 255, 255), 2, cv2.LINE_AA)
    read(scene, line, plain(1), 1.0)
    kept = 0
    while scene.segments and kept < 10:
        kept += 1
        read(scene, '', plain(kept + 1), 1 + kept / 10)
    assert kept == 4, 'three missed reads are tolerated, not more'


def test_vanished_words_are_removed_on_the_first_read_without_them():
    scene, line = TextScene('t'), 'Wait here for the next train'
    read(scene, line, draw(scenery(1), line), 1.0)
    assert read(scene, '', scenery(2), 1.1)[3] and not scene.segments


def test_an_edit_on_a_still_page_is_taken_at_once():
    scene = TextScene('t')
    read(scene, 'Meet me at the station', draw(scenery(0, True), 'Meet me at the station'), 1.0)
    read(scene, 'Meet me at the stadium', draw(scenery(0, True), 'Meet me at the stadium'), 1.2)
    assert only(scene).text == 'Meet me at the stadium' and only(scene).changed == 1.2


def test_a_changed_number_over_scenery_needs_two_reads_and_then_wins():
    scene = TextScene('t')
    read(scene, 'The gate opens at 18:45 today', draw(scenery(1), 'The gate opens at 18:45 today'), 1.0)
    changed = 'The gate opens at 18:46 today'
    read(scene, changed, draw(scenery(2), changed), 1.1)
    read(scene, changed, draw(scenery(3), changed), 1.2)
    assert only(scene).text == changed


def test_typed_text_keeps_its_settling_delay():
    scene, now = TextScene('t'), 1.0
    for end in range(8, 24, 2):
        text = 'Where should we meet now'[:end]
        read(scene, text, draw(scenery(0, True), text), now)
        assert not only(scene).agreed(now)
        now += .12
    read(scene, text, draw(scenery(0, True), text), now)
    assert not only(scene).agreed(now), 'a pause while typing is not a finished line'


def test_two_agreeing_reads_finish_a_whole_line():
    scene, line = TextScene('t'), 'Wait here for the next train'
    read(scene, line, draw(scenery(1), line), 1.0)
    assert not only(scene).agreed(1.0)
    read(scene, line, draw(scenery(2), line), 1.1)
    assert only(scene).agreed(1.1) and not only(scene).agreed(2.0)


def test_stroke_evidence_separates_present_vanished_and_different_words():
    line = 'Everything is ready to go'
    box = block(line).rect
    def look(image):
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)[box.y:box.bottom, box.x:box.right]
    before = look(draw(scenery(1), line))
    assert words_remain(before, look(draw(scenery(2), line)), box.h)
    assert background_moves(before, look(draw(scenery(2), line)), box.h)
    assert not words_remain(before, look(scenery(2)), box.h)
    assert not words_remain(before, look(draw(scenery(2), 'Nothing here works at all')), box.h)


def test_new_text_is_noticed_over_moving_scenery():
    assert text_appeared(draw(scenery(1), 'Quest complete'), draw(scenery(2), 'Quest complete'))
    assert not text_appeared(scenery(1), scenery(2))
    known = block('Quest complete').rect
    assert not text_appeared(draw(scenery(1), 'Quest complete'), draw(scenery(2), 'Quest complete'), [known])


@pytest.mark.parametrize('text', ['The bridge is closed.', 'Press F to open the door.', 'Inventory full',
    'Score 1,240', 'HANDLER: Now, try to mark the target over there.', "I'll wait by the fountain.", 'Quests'])
def test_real_text_is_believable(text):
    assert believable(text)


@pytest.mark.parametrize('text', ['Thåt gate IeådS totheståiiOn', '8 ag', 'Q wests', 'Meet ne at 29960',
    'Platform€iæggdy.', 'YOU an sc Odgjhfbcuse'])
def test_noise_is_not_believable(text):
    assert not believable(text) and quality(text) < 1


def test_reread_rules():
    assert same_line_reread('the bridge is closed', 'the bridqe is closed')
    assert not same_line_reread('leaves at 18:45 today', 'leaves at 18:46 today')
    assert not same_line_reread('the bridge is closed', 'the market is open')
    assert partial_reread('keep target in center of the screen to tag him', 'keep target in center oi (he')
    assert not partial_reread('platform 3 is ready', 'platform 4 is')
    assert numbers('1,240 of 3') != numbers('1,250 of 3')


def test_digits_are_swapped_only_when_the_arabic_grammar_cannot_change():
    assert swap_numbers('Score 1,240', 'النتيجة 1,240', 'Score 1,250') == 'النتيجة 1,250'
    assert swap_numbers('9 coins', '9 عملات', '11 coins') is None
    assert swap_numbers('Score 1,240', 'النتيجة 1,240', 'Lives 1,250') is None
    assert swap_numbers('', '', 'Score 5') is None
