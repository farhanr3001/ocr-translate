from types import SimpleNamespace

import pytest

from arabic_lens import engine as module
from arabic_lens.engine import Engine
from arabic_lens.models import Rect
from arabic_lens.windows import monitor_rect

SCREEN, OTHER = Rect(0, 0, 1920, 1080), Rect(1920, 0, 1920, 1080)


@pytest.fixture
def desktop(monkeypatch):
    state = SimpleNamespace(unfocused=True, beneath=None)
    monkeypatch.setattr(module, 'unfocused', lambda: state.unfocused)
    monkeypatch.setattr(module, 'monitor_rect', lambda: SCREEN)
    monkeypatch.setattr(module, 'window_at_rect', lambda screen: state.beneath)
    return state


def test_full_screen_watch_goes_on_a_second_after_the_focus_is_gone(desktop):
    engine = SimpleNamespace(context=None)
    look = lambda now: Engine._screen_without_focus(engine, now)
    assert look(10) is None and look(10.9) is None  # Switching windows takes a moment.
    assert look(11) == (0, SCREEN, '')
    engine.context = (True, (OTHER,))
    assert look(12) == (0, OTHER, '')  # It stays on the screen it was watching.
    desktop.beneath = (77, 5, OTHER)
    assert look(13)[0] == 77  # So that an excluded app is still recognized.


def test_our_own_window_in_front_still_pauses_it(desktop):
    engine = SimpleNamespace(context=None)
    Engine._screen_without_focus(engine, 10)
    desktop.unfocused = False
    assert Engine._screen_without_focus(engine, 20) is None
    desktop.unfocused = True
    assert Engine._screen_without_focus(engine, 20.5) is None  # The second starts anew.


def test_the_screen_with_the_pointer_is_found():
    assert monitor_rect().w >= 640
