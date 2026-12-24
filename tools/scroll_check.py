"""The real application over a real browser page that is scrolled with the wheel.

The page notes where it is at every moment, the application watches it as it
does for a user, and every overlay is compared with the words it should cover:
how far behind it is while the page moves, and how soon after a scroll it is
right again.

    python tools/scroll_check.py OUT_DIR [--source FOLDER] [--full]

`--source` runs another version of the application (a folder that contains
`arabic_lens`). It takes over the monitor, wheel and pointer for half a minute:
meant for a test machine.
"""
import ctypes
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from difflib import SequenceMatcher
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LEFT, WIDTH = 300, 700
# Seconds after the page has settled, wheel notches (down is positive), seconds between them.
SCROLLS = [(0, 3, .08), (3, 2, .08), (6, -5, .08), (9, 6, .15), (13, 1, 0), (15, -1, 0), (17, -6, .05)]
LENGTH = 20
POSTS = [
    ('Mara Lindqvist', 'The new bridge opens to cyclists on Monday. Cars will have to wait until the end of the month because the northern ramp is still being paved.'),
    ('Harbor Weather', 'Strong wind warning for the coast tonight. Secure loose objects and avoid the pier after nine.'),
    ('Pixel Foundry', 'We finally fixed the bug where your horse would refuse to leave the stable. Patch notes are coming tomorrow morning.'),
    ('Jonas Reed', 'Does anyone else reread the same book every winter? Mine is about a lighthouse keeper who learns to bake.'),
    ('City Library', 'Late fees are gone for good. Bring back anything you have, no questions asked.'),
    ('Trail Notes', 'The upper path is closed after the storm. Take the river route instead and add about forty minutes to your plan.'),
    ('Nadia Karim', "Small win today: my tomatoes survived the frost and the neighbor's cat."),
    ('Open Kitchen', 'Soup tip: toast the spices before you add the onions. It changes everything and costs you one minute.'),
    ('Night Train Club', 'The sleeper service to the mountains returns in spring. Tickets go on sale next week and they will not last long.'),
    ('Omar Bell', 'I spent three hours looking for a missing screw. It was in my shoe.'),
    ('Studio Lantern', 'Our next game is about repairing old radios and listening to strangers. The first trailer arrives on Friday.'),
    ('Science Desk', 'Researchers followed one whale for six years and found that it always returned to the same quiet bay.'),
    ('Market Watchers', 'Coffee prices fell for the third week in a row after a better harvest than expected.'),
    ('Rooftop Garden', 'Bees are back! We counted more than two hundred on the lavender this afternoon.'),
    ('Theo Grant', 'My grandfather built this table by hand. Today I finally learned how he hid the joints.'),
    ('Metro Updates', 'The blue line is running every twelve minutes because of a signal problem near the museum.'),
    ('Clara Moon', 'If you are having a bad day, remember that otters hold hands while they sleep.'),
]


def page():
    posts = ''.join(
        f'<div class=post><div class=face style="background:hsl({61 * i % 360},50%,45%)"></div><div><b>{html.escape(name)}</b>'
        f'<p>{html.escape(text)}</p>' + (f'<div class=pic style="background:hsl({47 * i % 360},50%,30%)"></div>' if i % 4 == 2 else '')
        + '</div></div>' for i, (name, text) in enumerate(POSTS))
    return f'''<!doctype html><meta charset=utf-8><title>Scroll test page</title>
<style>html{{background:#000;color:#e7e9ea;font:16px/22px "Segoe UI",sans-serif}}body{{margin:0 0 0 {LEFT}px;width:{WIDTH}px}}
::-webkit-scrollbar{{display:none}}.post{{display:flex;padding:14px 16px;border-bottom:1px solid #2f3336}}p{{margin:2px 0 0}}
.face{{width:40px;height:40px;border-radius:20px;flex:none;margin-right:12px}}.pic{{height:200px;width:560px;border-radius:16px;margin-top:12px}}</style>
{posts}<script>
const now = () => (performance.timeOrigin + performance.now()) / 1000, log = []
let last = -1
function frame() {{ if (scrollY !== last) log.push([now(), last = scrollY]); requestAnimationFrame(frame) }}
frame()
setInterval(() => {{
  const texts = [...document.querySelectorAll('p')].map(p => {{
    const range = document.createRange(); range.selectNodeContents(p); const r = range.getBoundingClientRect()
    return [p.textContent, r.x, r.y + scrollY, r.width, r.height] }})
  fetch('/log', {{method: 'POST', body: JSON.stringify({{log: log.splice(0), texts, height: innerHeight, width: innerWidth, ratio: devicePixelRatio}})}})
}}, 400)
</script>'''


def browser():
    for base in (os.environ.get('ProgramFiles(x86)'), os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA')):
        for name in ('Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe'):
            if base and (Path(base) / name).exists():
                return str(Path(base) / name)
    raise SystemExit('No browser found')


def lens(out, full):
    """The application as a user runs it, noting where its overlays are."""
    from arabic_lens.windows import enable_dpi
    enable_dpi()
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication
    import arabic_lens.app as application
    application.HotkeyManager.register = lambda *a, **k: []
    application.Application.check_updates = lambda *a, **k: None
    (out / 'data').mkdir(exist_ok=True)
    qt = QApplication([])
    qt.setQuitOnLastWindowClosed(False)
    app = application.Application(qt, str(out / 'data'), True)
    height = qt.primaryScreen().size().height()
    app.settings.watch_fullscreen, app.settings.cache_enabled = full, False
    if not full:
        app.settings.watch_areas = [[LEFT, 90, WIDTH, height - 260]]
    manager, looks = app.overlays, []

    def look():
        now = time.time()
        looks.append([now, time.process_time(), [
            [manager.results[key].source, w.x(), w.y(), w.width(), w.height()]
            for key, w in list(manager.windows.items()) if w.isVisible() and not w.closing and key in manager.results and w.y() > -5000]])

    def finish():
        if (out / 'stop').exists():
            (out / 'looks.json').write_text(json.dumps(looks, ensure_ascii=False), encoding='utf-8')
            os._exit(0)
    app.engine.prepare().result(90)
    app.engine.set_watch(True)
    timer, end = QTimer(), QTimer()
    timer.setTimerType(Qt.PreciseTimer)
    timer.timeout.connect(look)
    timer.start(12)
    end.timeout.connect(finish)
    end.start(300)
    (out / 'ready').write_text('')
    qt.exec()


def judge(record, looks, scrolls, area):
    plain = lambda text: re.sub('[^a-z0-9]', '', text.lower())
    texts = [(plain(text), text, y, h) for text, _, y, _, h in record['texts']]
    names = {}

    def which(source):
        if source not in names:
            ratio, entry = max((SequenceMatcher(None, plain(source), t[0]).ratio(), t) for t in texts)
            names[source] = entry if ratio > .75 else None
        return names[source]

    path = sorted(map(tuple, record['log']))

    def top(moment):
        at = [y for t, y in path if t <= moment]
        return at[-1] if at else 0

    behind, stops = [], []
    for first, last in scrolls:
        moves = [t for t, _ in path if first <= t <= last + .8]
        if not moves:
            continue
        stop, end = moves[-1], min([a for a, _ in scrolls if a > last] + [last + 2.6]) - .1
        before, after = top(moves[0] - .05), top(stop)
        for text in texts:
            y = text[2] - after
            if not (area[0] + 4 <= y and y + text[3] <= area[1] - 4):
                continue  # Only what is in full view.
            old = area[0] <= text[2] - before and text[2] - before + text[3] <= area[1]
            right = None
            for moment, _, overlays in looks:
                if stop <= moment < end:
                    mine = [o for o in overlays if which(o[0]) == text]
                    good = any(abs(o[2] + o[4] / 2 - y - text[3] / 2) <= 9 for o in mine)
                    right = (moment - stop if right is None else right) if good else None
            stops.append(dict(text=text[1][:40], same=old, after=None if right is None else round(right, 3)))
        for moment, _, overlays in looks:
            if moves[0] <= moment <= stop:
                for o in overlays:
                    text = which(o[0])
                    if text:
                        behind.append(abs(o[2] + o[4] / 2 - (text[2] - top(moment)) - text[3] / 2))
    middle = lambda values: sorted(values)[len(values) // 2] if values else None

    def times(same):
        found = [s['after'] for s in stops if s['same'] == same]
        known = sorted(v for v in found if v is not None)
        return dict(texts=len(found), middle=middle(known), slowest=known[-1] if known else None, never=found.count(None))
    begun, ended = scrolls[0][0], scrolls[-1][1] + 2
    cpu = [c for t, c, _ in looks if begun <= t <= ended]
    return dict(same_text=times(True), new_text=times(False), behind_px=behind and round(middle(behind)),
                cores=round((cpu[-1] - cpu[0]) / (ended - begun), 2)), stops


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    full = '--full' in sys.argv
    source = Path(sys.argv[sys.argv.index('--source') + 1]).resolve() if '--source' in sys.argv else Path(__file__).resolve().parents[1]
    sys.stdout.reconfigure(encoding='utf-8')
    if '--lens' in sys.argv:
        sys.path.insert(0, str(source))
        os.chdir(source)
        lens(out, full)
        return 0
    for name in ('ready', 'stop', 'looks.json'):
        (out / name).unlink(missing_ok=True)
    ctypes.windll.user32.SetProcessDPIAware()
    record = {'log': [], 'texts': []}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(page().encode())

        def do_POST(self):
            sent = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            record['log'] += sent.pop('log')
            record.update(sent)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *_):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = tempfile.mkdtemp(prefix='scroll-check-')
    window = subprocess.Popen([browser(), '--kiosk', f'http://127.0.0.1:{server.server_port}/', f'--user-data-dir={profile}',
                               '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-sync'])
    watcher = None
    try:
        end = time.time() + 60
        while not record['texts'] and time.time() < end:
            time.sleep(.2)
        watcher = subprocess.Popen([sys.executable, __file__, str(out), '--lens', '--source', str(source)] + ['--full'] * full)
        end = time.time() + 120
        while not (out / 'ready').exists() and time.time() < end and watcher.poll() is None:
            time.sleep(.2)
        ctypes.windll.user32.SetCursorPos(LEFT + WIDTH + 60, record['height'] // 2)
        time.sleep(7)
        begun, scrolls = time.time(), []
        for at, notches, pause in SCROLLS:
            time.sleep(max(0, begun + at - time.time()))
            first = time.time()
            for _ in range(abs(notches)):
                ctypes.windll.user32.mouse_event(0x0800, 0, 0, ctypes.c_ulong(-120 if notches > 0 else 120), 0)
                time.sleep(pause)
            scrolls.append((first, time.time()))
        time.sleep(3)
        (out / 'stop').write_text('')
        watcher.wait(20)
    finally:
        for process in (watcher, window):
            if process and process.poll() is None:
                process.kill()
        server.shutdown()
        shutil.rmtree(profile, ignore_errors=True)
    looks = json.loads((out / 'looks.json').read_text(encoding='utf-8'))
    area = (0, record['height']) if full else (90, record['height'] - 170)
    result, stops = judge(record, looks, scrolls, area)
    result = dict(windows=sys.getwindowsversion().build, screen=[record['width'], record['height'], record['ratio']],
                  watch='full screen' if full else 'drawn area', version=source.name, **result)
    (out / 'result.json').write_text(json.dumps(dict(result, stops=stops, record=record), indent=1), encoding='utf-8')
    print(f'::notice title=scrolling on build {result["windows"]}, {result["watch"]}, {source.name}::{json.dumps(result)}')
    for stop in stops:
        print('  ', stop)
    good = result['same_text']
    return 0 if good['texts'] and not good['never'] and good['middle'] <= .15 else 1


if __name__ == '__main__':
    raise SystemExit(main())
