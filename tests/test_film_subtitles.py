"""Subtitles over a film: every part of the picture changes all the time."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

import arabic_lens.engine as engine_module
from arabic_lens.anchors import VisualAnchors
from arabic_lens.bundled_reader import continued
from arabic_lens.engine import Engine, piece_of
from arabic_lens.models import Rect, TextBlock
from arabic_lens.ocr import WindowsOcrProvider
from arabic_lens.readings import believable, text_appeared
from arabic_lens.scene import TextScene
from arabic_lens.text import continued_rows, group_lines, is_list_item, repair_reading

TILE = Rect(512, 624, 896, 456)
CORE = Rect(768, 720, 384, 360)


def line(text, *rect):
    return TextBlock(text, Rect(*rect))


# Reading ------------------------------------------------------------------

def test_two_rows_with_tall_outlined_boxes_are_one_subtitle():
    rows = [line('...you have your robotics, and I', 561, 899, 801, 74), line('just want to be awesome in space.', 521, 966, 872, 60)]
    assert [b.text for b in group_lines(rows, 1313)] == ['...you have your robotics, and I just want to be awesome in space.']


def test_a_sentence_that_ends_in_a_time_goes_on_in_the_next_row():
    rows = [line('The next ferry leaves at 18:45', 242, 26, 315, 26), line('and takes about 40 minutes.', 247, 58, 305, 25)]
    assert [b.text for b in group_lines(rows, 800)] == ['The next ferry leaves at 18:45 and takes about 40 minutes.']


@pytest.mark.parametrize('text, item', [('Gold: 50', True), ('Price: $12', True), ('Score:7', True), ('Room 4: 20', True),
                                        ('The next ferry leaves at 18:45', False), ('23:33 Farhan: hi', False)])
def test_label_and_value_rows_are_items_and_times_are_not(text, item):
    assert is_list_item(text) is item


@pytest.mark.parametrize('seen, meant', [
    ("Why don'tyou just admit that", "Why don't you just admit that"),
    ('Why donftyou just admit that', "Why don't you just admit that"),
    ('I dont know him', "I don't know him"),
    ("I'mfine now, thanks", "I'm fine now, thanks"),
    ('myou have your robotics, and I', '...you have your robotics, and I'),
    ('4O YEARS LATER', '40 YEARS LATER'),
])
def test_slips_over_a_moving_picture_are_repaired(seen, meant):
    assert repair_reading(seen) == meant


@pytest.mark.parametrize('text', ['The mall is closed today', 'His font is too small', 'Take the O ring', "It's the farmer's son", 'PS5 and 2OS'])
def test_ordinary_words_stay_as_they_are(text):
    assert repair_reading(text) == text


def test_forms_of_known_words_are_believable():
    assert believable("Robot's memory synced and locked!")
    assert not believable("Rbt's mmry snced nd lckd")


def test_a_wide_space_after_a_full_stop_does_not_split_the_row():
    def found(*words):
        return [SimpleNamespace(words=[SimpleNamespace(text=t, bounding_rect=SimpleNamespace(x=x, y=100, width=w, height=48))
                                       for t, x, w in words])]
    provider = WindowsOcrProvider.__new__(WindowsOcrProvider)
    image = np.zeros((300, 1400, 4), np.uint8)
    rows, _ = provider._blocks(image, found(('Whatever,', 81, 259), ('Thom.', 376, 144), ("We're", 574, 98), ('done.', 717, 115)), 1.0)
    assert [r.text for r in rows] == ["Whatever, Thom. We're done."]
    rows, _ = provider._blocks(image, found(('Name', 81, 100), ('Level', 260, 100), ('Guild', 440, 100)), 1.0)
    assert [r.text for r in rows] == ['Name', 'Level', 'Guild']


# One overlay per subtitle -------------------------------------------------

def paragraph():
    rows = [line('...you have your robotics, and I', 561, 899, 801, 74), line('just want to be awesome in space.', 521, 975, 872, 52)]
    whole = group_lines(rows, 1313)[0]
    return whole, whole.rect


@pytest.mark.parametrize('text, rect', [
    ('snace', (1240, 978, 150, 48)),  # The last word of the second row.
    ('just want to be awesame', (521, 975, 640, 52)),
    ('our robotics,', (840, 899, 330, 74)),
])
def test_what_a_neighbouring_tile_sees_of_a_paragraph_is_no_text_of_its_own(text, rect):
    whole, place = paragraph()
    assert piece_of(text, Rect(*rect), whole, place, 52)


def test_a_label_beside_a_short_last_row_stays():
    rows = [line('Return to the captain before the evening and', 100, 100, 700, 30), line('report to him.', 100, 134, 220, 30)]
    whole = group_lines(rows, 1000)[0]
    assert len(whole.text.split()) == 11
    assert not piece_of('Skip', Rect(700, 134, 90, 30), whole, whole.rect, 30)


# Sooner -------------------------------------------------------------------

def picture(seed, text='', size=(110, 896)):
    """Out-of-focus scenery, different in every picture, with sharp letters on it."""
    noise = np.random.default_rng(seed).integers(0, 255, (size[0] // 22 + 1, size[1] // 22 + 1), np.uint8)
    image = cv2.resize(noise, (size[1], size[0]), interpolation=cv2.INTER_CUBIC) // 3
    if text:
        cv2.putText(image, text, (120, 72), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 0, 9, cv2.LINE_AA)
        cv2.putText(image, text, (120, 72), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 255, 3, cv2.LINE_AA)
    return cv2.cvtColor(image, cv2.COLOR_GRAY2BGRA)


def test_letters_that_were_there_before_have_not_appeared():
    first, second, third = picture(1), picture(2, 'Whatever you say.'), picture(3, 'Whatever you say.')
    assert text_appeared(second, third, before=first)
    assert not text_appeared(second, third, before=picture(4, 'Whatever you say.'))
    assert not text_appeared(picture(2), picture(3), before=first)


def film(frames, clock):
    """A watch whose subtitle just went; `frames` are the next looks at its row."""
    scene = TextScene('watch-12-')
    state = {'scene': scene, 'bounds': TILE, 'core': CORE, 'scenery_at': clock[0], 'last_ocr': clock[0],
             'text_rows': {'watch-12-1': (970, 48, 48, clock[0])}}
    looks = iter(frames)

    def capture(area):
        return next(looks) if area.h < 200 else np.zeros((area.h, area.w, 4), np.uint8)
    return SimpleNamespace(zone_states={12: state}, capture=SimpleNamespace(capture=capture), _masked=lambda image, _: (image, [])), state


def test_the_next_subtitle_is_noticed_where_the_last_one_stood():
    clock = [50.0]
    said = 'Whatever you say.'
    watch, state = film([picture(n, said if n >= 5 else '') for n in range(9)], clock)
    noticed = None
    for look in range(9):
        clock[0] += .06
        state['scenery_at'] = clock[0]
        Engine._watch_empty_rows(watch, clock[0])
        if state.get('urgent_ocr'):
            noticed = look
            break
    assert noticed == 6  # The second look at the new letters.
    row = state['pending_dirty'][0]
    assert row.y <= 970 and row.bottom >= 1018 and state['image'].shape[:2] == (TILE.h, TILE.w)


def test_empty_rows_are_left_alone_on_a_still_screen_and_after_a_while():
    clock = [50.0]
    watch, state = film([], clock)
    state['scenery_at'] = 40.0
    Engine._watch_empty_rows(watch, clock[0])  # Any look would raise: there are no frames.
    state['scenery_at'] = 70.0
    Engine._watch_empty_rows(watch, 70.0)
    assert not state['text_rows'] and not state.get('urgent_ocr')


def test_a_unit_with_new_text_goes_before_the_others_and_may_go_twice():
    entries = [(n, None, None, None, True) for n in range(4)]
    states = {n: {'last_ocr': 0} for n in range(4)}
    waiting, again, order = list(entries), list(entries), []
    states[2]['urgent_ocr'] = True
    while waiting:
        entry = Engine._next_scan(states, waiting, again, 10)
        order.append(entry[0])
        states[entry[0]].pop('urgent_ocr', None)
        if order == [2, 0]:
            states[0]['urgent_ocr'] = True  # Its text changed right after its turn.
    assert order == [2, 0, 0, 1, 3]


def test_words_in_the_margin_are_passed_to_the_tile_they_belong_to():
    owner = {'scene': TextScene('b'), 'bounds': TILE, 'core': CORE, 'last_ocr': 49.9}
    left = {'scene': TextScene('a'), 'bounds': Rect(128, 624, 896, 456), 'core': Rect(384, 720, 384, 360), 'last_ocr': 50}
    watch = SimpleNamespace(zone_states={11: left, 12: owner}, _masked=lambda image, _: (image, []),
                            capture=SimpleNamespace(capture=lambda area: np.zeros((area.h, area.w, 4), np.uint8)))
    Engine._tell_owner(watch, left, Rect(705, 975, 319, 50), 50)
    assert owner['urgent_ocr'] and owner['pending_dirty'][0].intersect(Rect(705, 975, 319, 50)).w == 319
    owner.pop('urgent_ocr')
    Engine._tell_owner(watch, left, Rect(705, 975, 319, 50), 50.1)
    assert 'urgent_ocr' not in owner  # Not again and again for words it does not show.


def test_calm_corners_of_a_film_are_read_like_the_rest(monkeypatch):
    monkeypatch.setattr(engine_module, 'SCENERY', .5)
    tiles = {n: {'core': CORE, 'outer': 'screen', **({'scenery_from': 40.0, 'scenery_at': 50.0} if n < 5 else {})} for n in range(15)}
    watch = SimpleNamespace(zone_states=tiles, fast_watch=True)
    assert Engine._film(watch, tiles[14], 50.5)
    assert Engine._film(watch, tiles[14], 54)  # A calm shot of the same film.
    assert not Engine._film(watch, tiles[14], 60)
    page = {n: {'core': CORE, 'outer': 'screen', 'scenery_from': 50.0, 'scenery_at': 50.0} for n in range(15)}
    assert not Engine._film(SimpleNamespace(zone_states=page, fast_watch=True), page[0], 50.2)  # Scrolled once.


def test_a_row_found_in_two_pieces_is_one_row():
    piece = lambda text, x, w, h=26: ([(text, Rect(x, 707, w, h))], .97)
    joined = lambda *pieces: [' '.join(word for word, _ in words) for words, _ in continued(list(pieces))]
    assert joined(piece('to Tag', 354, 47), piece('him', 416, 26)) == ['to Tag him']
    assert joined(piece('him', 416, 26), piece('to Tag', 354, 47), piece('now', 449, 40)) == ['to Tag him now']
    for right in (piece('him', 440, 26), piece('Him', 416, 26), piece('him', 416, 26, 60)):  # Far, new, large.
        assert len(joined(piece('to Tag', 354, 47), right)) == 2
    assert len(joined(piece('Done.', 354, 47), piece('him', 416, 26))) == 2
    # The Windows reader does the same.
    rows = continued_rows([line('him', 412, 707, 30, 21), line('TAGGING', 48, 652, 111, 30), line('Keep target in center to Tag', 53, 707, 346, 26)])
    assert [r.text for r in rows] == ['TAGGING', 'Keep target in center to Tag him'] and rows[1].rect == Rect(53, 707, 389, 26)


@pytest.mark.parametrize('brightness', [255, 60, 36])
def test_text_read_while_it_faded_is_not_seen_in_the_empty_place(brightness):
    empty = np.full((30, 128), 14, np.uint8)
    empty[:, 60:] = 17  # Not perfectly even.
    letters = empty.copy()
    cv2.putText(letters, 'STABILIZE', (2, 23), cv2.FONT_HERSHEY_SIMPLEX, .7, brightness, 2, cv2.LINE_AA)
    noise = np.random.default_rng(5).integers(-2, 3, letters.shape)
    assert VisualAnchors.identical(np.clip(letters + noise, 0, 255).astype(np.uint8), letters)
    assert not VisualAnchors.identical(empty, letters)


def test_rows_of_a_known_paragraph_stay_that_paragraph():
    rows = [line('The road north is closed after sunset. Travellers should', 71, 465, 416, 26),
            line('stay on the stone path, because the guards watch it.', 71, 491, 395, 26)]
    scene, area = TextScene('watch-4-'), Rect(0, 400, 600, 200)
    image = np.zeros((700, 640, 4), np.uint8)
    whole = TextBlock(rows[0].text + ' ' + rows[1].text, rows[0].rect.union(rows[1].rect))
    whole._last_line = rows[1]
    scene.reconcile([whole], [area], image, 1)
    known = list(scene.segments)
    blocks = scene.rejoined([line(r.text.replace('stone', 'stane'), r.rect.x, r.rect.y, r.rect.w, r.rect.h) for r in rows])
    assert len(blocks) == 1 and blocks[0].rect == whole.rect
    added, _, _, removed, _ = scene.reconcile(blocks, [area], image, 2)
    assert not added and not removed and list(scene.segments) == known
    other = [rows[0], line('Beware of the wolves near the old mill!', 71, 491, 395, 26)]
    assert scene.rejoined(other) == other  # Another second row: nothing is taken for the known text.


def test_a_piece_shown_early_goes_when_its_neighbour_has_the_whole_row():
    row = line('Keep target in center of the screen to Tag him', 53, 88, 389, 25)
    states = {6: {'scene': TextScene('a'), 'bounds': Rect(128, 264, 896, 552)}, 10: {'scene': TextScene('b'), 'bounds': Rect(0, 620, 640, 460)}}
    blank = np.zeros((552, 896, 4), np.uint8)
    him = line('him', 284, 443, 30, 21)
    states[6]['scene'].reconcile([him], [Rect(0, 0, 896, 552)], blank, 1)
    states[10]['scene'].reconcile([row], [Rect(0, 0, 640, 460)], blank, 1)
    gone = []

    def retire(state, identifier):
        gone.append(identifier)
        state['scene'].remove(identifier)
    fake = SimpleNamespace(zone_states=states, _retire_segment=retire)
    assert engine_module.reconcile_zone_blocks(fake, states[6], states[6]['bounds'], [him]) == []
    assert len(gone) == 1 and not states[6]['scene'].segments and states[10]['scene'].segments


def test_a_tall_first_row_in_a_box_still_belongs_to_its_paragraph():
    box = Rect(61, 158, 428, 71)
    rows = [TextBlock(text, rect, container=box) for text, rect in (
        ('The road north is closed after sunset. Travel with a lantern and', Rect(73, 160, 414, 20)),
        ('stay on the stone path, because the guards will not open the', Rect(71, 186, 395, 14)),
        ('gate for anyone without a pass.', Rect(71, 207, 205, 14)))]
    assert len(group_lines(rows)) == 1
    rows[0].text = 'NEW GAME'
    rows[1].text = 'continue the last game from here'
    assert len(group_lines(rows[:2])) == 2
