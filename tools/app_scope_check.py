"""The real application watching two areas for one app, with a second app coming over them.

    python tools/app_scope_check.py OUT_DIR

python.exe shows the chosen app's window, pythonw.exe the other one. It takes
over the monitor for under a minute: meant for a test machine.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP, LOW = [120, 100, 760, 220], [120, 400, 760, 220]
MINE = ['The bridge opens to cyclists on Monday.', 'Bring back every book before winter.']
OTHER = 'Coffee prices fell again this week.'


def window(kind):
    from arabic_lens.windows import enable_dpi
    enable_dpi()
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLabel, QWidget
    app = QApplication([])
    frame = QWidget()
    frame.setWindowFlags(Qt.FramelessWindowHint)
    frame.setWindowTitle(kind)
    frame.setStyleSheet('background:#fff; color:#111; font: 28px "Segoe UI"')
    left, top, width, height = (80, 60, 840, 620) if kind != 'over-top' else (80, 60, 840, 300)
    frame.setGeometry(left, top, width, height)
    for text, area in zip(MINE if kind == 'mine' else [OTHER, OTHER], (TOP, LOW)):
        label = QLabel(text, frame)
        label.setGeometry(area[0] - left + 20, area[1] - top + 80, 700, 50)
    frame.show()
    frame.raise_()
    frame.activateWindow()
    app.exec()


def run(out, restricted):
    from arabic_lens.windows import enable_dpi
    enable_dpi()
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    import arabic_lens.app as application
    from arabic_lens.app_scope import choosable_apps
    application.HotkeyManager.register = lambda *a, **k: []
    application.Application.check_updates = lambda *a, **k: None
    data = out / ('one-app' if restricted else 'all-apps')
    data.mkdir(parents=True, exist_ok=True)
    qt = QApplication([])
    qt.setQuitOnLastWindowClosed(False)
    app = application.Application(qt, str(data), True)
    app.settings.watch_fullscreen, app.settings.watch_areas = False, [TOP, LOW]
    looks, children = [], []
    base = Path(sys.base_prefix)

    def start(kind, program):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT)] + [p for p in sys.path if p]))
        child = subprocess.Popen([str(base / program), __file__, '--window', kind], env=env)
        children.append(child)
        return child

    def look():
        looks.append((time.monotonic(), {key: (app.overlays.results[key].source, w.y() < 360)
            for key, w in list(app.overlays.windows.items())
            if w.isVisible() and not w.closing and key in app.overlays.results and key.startswith('watch-')}))

    def wait(seconds, until=None):
        """Until something is on screen; how long it took."""
        begun = time.monotonic()
        while time.monotonic() - begun < seconds:
            qt.processEvents()
            look()
            if until and until(looks[-1][1]):
                return round(time.monotonic() - begun, 2)
            time.sleep(.01)
        return None if until else seconds

    upper = lambda shown: [text for text, high in shown.values() if high]
    lower = lambda shown: [text for text, high in shown.values() if not high]
    result = {'windows': sys.getwindowsversion().build, 'watch': data.name}
    try:
        app.engine.prepare().result(90)
        start('mine', 'python.exe')
        wait(4)
        names = [entry for entry in choosable_apps() if Path(entry['path']).name.casefold() == 'python.exe']
        result['offered'] = len(names)
        if restricted:
            app.settings.watch_only_app = names[0]
        app.engine.set_watch(True)
        result['both_shown_after'] = wait(12, lambda shown: upper(shown) and lower(shown))
        wait(1.5)
        kept = {key for key, (_, high) in looks[-1][1].items() if not high}
        mark = len(looks)
        other = start('over-top', 'pythonw.exe')
        result['top_cleared_after_start'] = wait(10, lambda shown: not upper(shown))
        wait(4)
        covered = looks[mark:]
        result['top_empty_while_covered'] = not upper(looks[-1][1])
        result['other_app_translated'] = any('offee' in text for _, shown in covered for text, _ in shown.values())
        result['bottom_undisturbed'] = all(kept and kept <= set(shown) for _, shown in covered)
        other.kill()
        result['top_back_after'] = wait(10, lambda shown: upper(shown))
        mark = len(looks)
        other = start('over-all', 'pythonw.exe')
        wait(6)
        result['all_empty_while_covered'] = not looks[-1][1]
        other.kill()
        result['both_back_after'] = wait(10, lambda shown: upper(shown) and lower(shown))
        result['other_app_translated'] |= any('offee' in text for _, shown in looks[mark:] for text, _ in shown.values())
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
    print(f'::notice title=one app only, build {result["windows"]}, {data.name}::{json.dumps(result)}', flush=True)
    timed = all(result.get(name) is not None for name in ('both_shown_after', 'top_back_after', 'both_back_after'))
    if restricted:
        good = (timed and result['top_empty_while_covered'] and result['all_empty_while_covered']
                and result['bottom_undisturbed'] and not result['other_app_translated'])
    else:  # Without a chosen app the other one is translated too, or this check proves nothing.
        good = timed and result['other_app_translated']
    os._exit(0 if good else 1)


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    if '--window' in sys.argv:
        window(sys.argv[-1])
    elif '--all-apps' in sys.argv or '--one-app' in sys.argv:
        run(Path(sys.argv[1]).resolve(), '--one-app' in sys.argv)
    else:
        codes = [subprocess.run([sys.executable, __file__, sys.argv[1], mode]).returncode for mode in ('--one-app', '--all-apps')]
        raise SystemExit(any(codes))
