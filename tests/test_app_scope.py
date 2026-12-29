"""Watch areas that belong to one app rest while something else is on top of them."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import arabic_lens.app as app_module
import arabic_lens.app_scope as scope_module
import arabic_lens.engine as engine_module
import arabic_lens.selection as selection_module
from arabic_lens.app import Application
from arabic_lens.app_scope import AppScope, app_key, app_name
from arabic_lens.config import Settings, SettingsService
from arabic_lens.engine import Engine
from arabic_lens.localization import LocalizationService
from arabic_lens.models import Rect
from arabic_lens.scene import TextScene
from arabic_lens.selection import SelectionManager

CLAUDE = {'name': 'Claude', 'path': r'C:\Program Files\WindowsApps\Claude_1.2.3.0_x64__abc\app\claude.exe'}
CHROME = {'name': 'Google Chrome', 'path': r'C:\Program Files\Google\Chrome\Application\chrome.exe'}
AREA = Rect(0, 0, 600, 300)


def scope_over(monkeypatch, at, own=()):
    """A scope for Claude over made-up windows: 1 Claude, 2 Chrome, 3 one of ours."""
    paths = {1: CLAUDE['path'], 2: CHROME['path']}
    monkeypatch.setattr(AppScope, '_key', lambda self, hwnd: None if hwnd == 3 else app_key(paths[hwnd]))
    clock = iter(range(10_000))
    monkeypatch.setattr(scope_module.time, 'monotonic', lambda: next(clock))
    return AppScope(Settings(watch_only_app=dict(CLAUDE)), at=at)


def test_all_apps_never_looks_at_windows():
    def at(x, y):
        raise AssertionError('No app was chosen')
    assert AppScope(Settings(), at=at).showing(AREA)


def test_an_area_shows_the_app_that_covers_most_of_it(monkeypatch):
    split = [600]
    scope = scope_over(monkeypatch, lambda x, y: 1 if x < split[0] else 2)
    assert scope.showing(AREA)
    split[0] = 400  # A small window over its right edge.
    assert scope.showing(AREA)
    split[0] = 200
    assert not scope.showing(AREA)


def test_our_own_window_on_top_changes_nothing(monkeypatch):
    window = [1]
    scope = scope_over(monkeypatch, lambda x, y: window[0])
    assert scope.showing(AREA)
    window[0] = 3
    assert scope.showing(AREA)
    window[0] = 2
    assert not scope.showing(AREA)
    window[0] = 3
    assert not scope.showing(AREA)


def test_an_updated_app_is_still_the_same_app():
    assert app_key(CLAUDE['path']) == app_key(CLAUDE['path'].replace('1.2.3.0', '1.3.0.12'))
    assert app_key(CLAUDE['path']) != app_key(CHROME['path'])
    assert app_key(r'D:\Games\Portal\game.exe') != app_key(r'D:\Games\Portal 2\game.exe')


def test_apps_without_a_name_are_called_by_their_window(monkeypatch):
    monkeypatch.setattr(scope_module.version, 'GetFileVersionInfoSizeW', lambda *args: 0)
    assert app_name(r'C:\Windows\notepad.exe', 'Private list - Notepad') == 'Notepad'
    assert app_name(r'C:\Games\sv.exe', 'Stardew Valley') == 'Stardew Valley'


def watched(index, area, text='Hello there'):
    scene = TextScene(f'watch-{index}-')
    scene.segments[f'watch-{index}-1'] = SimpleNamespace(shown_key=text)
    return {'bounds': area, 'scene': scene, 'preview': None, 'image': None}


def test_only_the_covered_area_rests_and_it_resumes_with_its_app(monkeypatch):
    first, second = Rect(0, 0, 200, 100), Rect(200, 0, 200, 100)
    shown, scans, removed = {first: True, second: False}, [], []
    states = {0: watched(0, first), 1: watched(1, second)}
    kept = states[0]
    job = SimpleNamespace(cancel=lambda: removed.append('job'))
    fake = SimpleNamespace(watch=True, generation=1, zone_states=states, jobs={'watch-1-1': job},
        context=(False, (first, second)), app_blocks=SimpleNamespace(blocked=lambda _: False),
        app_scope=SimpleNamespace(showing=lambda area: shown[area]), manual=None, fast_watch=True,
        anchors=SimpleNamespace(items={'watch-0-1': 1, 'watch-1-1': 1}), removed=SimpleNamespace(emit=removed.append),
        settings=Settings(watch_areas=[[0, 0, 200, 100], [200, 0, 200, 100]], watch_only_app=dict(CLAUDE)))
    fake._retire_segment = lambda *args, **kwargs: Engine._retire_segment(fake, *args, **kwargs)
    monkeypatch.setattr(engine_module, 'active_window', lambda *_: (None, first.union(second), 'Fixture'))
    monkeypatch.setattr(engine_module, 'window_at_rect', lambda _: None)

    async def scan(index, bounds, *args, **kwargs):
        scans.append(bounds)
        if len(scans) == 2:
            assert scans == [first, first] and 1 not in fake.zone_states
            shown[second] = True  # Back to the chosen app.
        if second in scans:
            fake.watch = False
    fake._scan_zone = scan
    asyncio.run(Engine._watch_loop(fake))
    assert removed == ['job', 'watch-1-1']
    assert fake.zone_states[0] is kept and fake.anchors.items == {'watch-0-1': 1}
    assert second in scans


def test_text_read_just_as_another_app_came_up_is_not_kept(monkeypatch):
    area = Rect(0, 0, 200, 100)
    shown, removed = [True], []
    fake = SimpleNamespace(watch=True, generation=1, zone_states={}, jobs={},
        context=(False, (area,)), app_blocks=SimpleNamespace(blocked=lambda _: False),
        app_scope=SimpleNamespace(showing=lambda _: shown[0]), manual=None, fast_watch=True,
        anchors=SimpleNamespace(items={}), removed=SimpleNamespace(emit=removed.append),
        settings=Settings(watch_areas=[[0, 0, 200, 100]], watch_only_app=dict(CLAUDE)))
    fake._retire_segment = lambda *args, **kwargs: Engine._retire_segment(fake, *args, **kwargs)
    monkeypatch.setattr(engine_module, 'active_window', lambda *_: (None, area, 'Fixture'))
    monkeypatch.setattr(engine_module, 'window_at_rect', lambda _: None)

    async def scan(index, bounds, *args, **kwargs):
        fake.zone_states[0] = watched(0, area)
        shown[0], fake.watch = False, False
    fake._scan_zone = scan
    asyncio.run(Engine._watch_loop(fake))
    assert removed == ['watch-0-1'] and not fake.zone_states


def test_the_choice_is_saved_and_old_presets_stay_unrestricted(tmp_path):
    service = SettingsService(tmp_path)
    service.settings.watch_only_app = dict(CLAUDE)
    service.settings.watch_presets = [
        {'name': 'Old', 'app': CHROME['path'], 'areas': [[1, 2, 300, 200]]},
        {'name': 'New', 'only_app': dict(CLAUDE), 'areas': [[1, 2, 300, 200]]}]
    service.save()
    loaded = SettingsService(tmp_path).settings
    assert loaded.watch_only_app == CLAUDE
    assert [preset['only_app'] for preset in loaded.watch_presets] == [{}, CLAUDE]
    data = json.loads(service.path.read_text(encoding='utf-8'))
    data['watch_only_app'] = 'nonsense'
    service.path.write_text(json.dumps(data), encoding='utf-8')
    assert SettingsService(tmp_path).settings.watch_only_app == {}


@pytest.fixture
def selector(monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(selection_module, 'choosable_apps', lambda: [dict(CLAUDE), dict(CHROME)])
    manager = SelectionManager(LocalizationService(Settings()), lambda _: None)
    yield manager
    if manager.windows:
        manager.cancel()


def test_capture_bar_offers_open_apps_and_starts_with_all(selector):
    finished = []
    selector.begin_multi([Rect(100, 200, 80, 60)], lambda areas: finished.append((areas, selector.only_app)), lambda: None)
    window = selector.windows[0]
    choice = window.apps
    assert choice.isVisible() and choice.currentText() == 'All apps'
    assert [choice.itemText(i) for i in range(choice.count())] == ['All apps', 'Claude', 'Google Chrome']
    assert not window.apps_rect().intersects(window.done_rect()) and window.bar_rect().contains(window.apps_rect())
    # A click that just misses a button does not start an area.
    QTest.mousePress(window, Qt.LeftButton, pos=window.done_rect().topLeft() - QPoint(3, 4))
    assert window.anchor is None
    choice.activated.emit(1)
    assert all(w.apps.currentText() == 'Claude' for w in selector.windows)
    QTest.mouseClick(window, Qt.LeftButton, pos=window.done_rect().center())
    assert finished == [([Rect(100, 200, 80, 60)], CLAUDE)]


def test_adding_an_area_keeps_a_choice_that_is_not_open(selector):
    game = {'name': 'Some Game', 'path': r'D:\Games\game.exe'}
    selector.begin_multi([], lambda _: None, lambda: None, 'Watch area setup', game)
    choice = selector.windows[0].apps
    assert choice.currentText() == 'Some Game' and choice.count() == 4
    choice.activated.emit(0)
    assert selector.only_app == {} and choice.currentText() == 'All apps'
    selector.cancel()
    selector.begin_multi([], lambda _: None, lambda: None)
    assert selector.only_app == {}


def test_quick_translate_has_no_app_choice(selector):
    selector.begin()
    assert not selector.windows[0].apps.isVisible()


def test_starting_remembers_the_app_with_the_areas_and_all_apps_clears_it(monkeypatch):
    app = Application.__new__(Application)
    app.settings = Settings()
    app.preset_dialog = None
    app.selection_purpose = 'watch_multi'
    app.selection_window = None
    app.window = SimpleNamespace(rebuild=lambda page: None)
    app.service = SimpleNamespace(save=lambda: None)
    app.hide_for_watch = lambda: None
    monkeypatch.setattr(app_module, 'window_at_rect', lambda rect: None)
    monkeypatch.setattr(app_module, 'QTimer', SimpleNamespace(singleShot=lambda *args: None))
    Application.watch_areas_selected(app, [Rect(10, 10, 100, 50)], dict(CLAUDE))
    assert app.settings.watch_only_app == app.settings.watch_previous_only_app == CLAUDE
    Application.start_watch_choice(app, 'previous')
    assert app.settings.watch_only_app == CLAUDE
    app.settings.watch_presets = [{'name': 'Any', 'areas': [[1, 2, 30, 40]]}]
    Application.start_watch_preset(app, 0)
    assert app.settings.watch_only_app == {}
