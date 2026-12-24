"""The real application over a real full-screen moving picture.

One process plays a small "game": panning scenery with prompts, subtitles, a
counter and a label that slides with the scenery. It knows where every text is
at every moment. The application watches the full screen as it does for a user.
Every overlay is then compared with the words it should cover.

    python tools/fullscreen_check.py OUT_DIR [--picture FILE]

It takes over the monitor for half a minute: meant for a test machine.
"""
import json
import math
import os
import re
import subprocess
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

SECONDS = 27  # The scenery moves for this long,
STILL = 16  # then stands still, as a page does. The last ten seconds of it show the cost of waiting.
WHITE, CYAN, YELLOW = '#f4f4f4', '#36e0d0', '#ffd84a'
# text, first and last second, place as a share of the screen, size, font, colour, speed in px/s
TEXTS = [
    ('Hold E to open the door', 1, 8, .40, .70, 24, 'Segoe UI Semibold', WHITE, 0),
    ('We have to find another way out of here.', 3, 8, .33, .88, 28, 'Segoe UI', WHITE, 0),
    ('Follow the river until you reach the old mill.', 9.5, 15, .31, .88, 28, 'Segoe UI', YELLOW, 0),
    ('Mission complete', 11, 17, .42, .22, 40, 'Segoe UI Semibold', WHITE, 0),
    ('PROCEED TO SECOND TARGET', 12, 22, .18, .45, 22, 'Bahnschrift', CYAN, 45),
    ('Your weapon needs repair', 17, 23, .70, .12, 18, 'Segoe UI', WHITE, 0),
    ('Press any button', 18.5, 24, .44, .76, 26, 'Segoe UI Semibold', WHITE, 0),
    ('This picture stands still now.', 27, 44, .38, .60, 28, 'Segoe UI', WHITE, 0),
]


def scenery(width, height):
    import cv2
    import numpy as np
    random = np.random.default_rng(7)
    picture = np.zeros((height + 200, width + 500, 3), np.float32)
    for cells, weight in ((6, 60), (24, 30), (110, 14)):
        small = random.random((max(2, cells * height // width), cells, 3), dtype=np.float32)
        picture += cv2.resize(small, (width + 500, height + 200), interpolation=cv2.INTER_CUBIC) * weight
    return np.clip(picture, 0, 255).astype(np.uint8).copy()


def place(entry, seconds, width, height):
    """Left edge and baseline of a text at a moment, in pixels."""
    text, first, last, x, y, size, family, colour, speed = entry
    return x * width + speed * (seconds - first), y * height


def paint(painter, ground, seconds, width, height):
    from PySide6.QtCore import QPointF, QRect
    from PySide6.QtGui import QColor, QFont, QPainter
    x, y = 250 + 240 * math.sin(seconds * .35), 100 + 90 * math.sin(seconds * .5)
    painter.drawImage(QRect(0, 0, width, height), ground, QRect(round(x), round(y), width, height))
    painter.setRenderHint(QPainter.TextAntialiasing)
    for entry in TEXTS:
        text, first, last, _, _, size, family, colour, _ = entry
        if first <= seconds < last:
            font = QFont(family)
            font.setPixelSize(size)
            painter.setFont(font)
            left, base = place(entry, seconds, width, height)
            painter.setPen(QColor(0, 0, 0, 170))
            painter.drawText(QPointF(round(left) + 1, round(base) + 2), text)
            painter.setPen(QColor(colour))
            painter.drawText(QPointF(round(left), round(base)), text)


def ink(entry, seconds, width, height):
    """The rectangle the letters fill."""
    from PySide6.QtGui import QFont, QFontMetrics
    font = QFont(entry[6])
    font.setPixelSize(entry[5])
    box = QFontMetrics(font).tightBoundingRect(entry[0])
    left, base = place(entry, seconds, width, height)
    return round(left) + box.x(), round(base) + box.y(), box.width(), box.height()


def ground_image(width, height):
    from PySide6.QtGui import QImage
    pixels = scenery(width, height)
    return QImage(pixels.data, pixels.shape[1], pixels.shape[0], pixels.strides[0], QImage.Format_BGR888).copy()


def game(out):
    from arabic_lens.windows import enable_dpi
    enable_dpi()
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QPainter
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication([])
    area = app.primaryScreen().geometry()
    ground, begun, frames = ground_image(area.width(), area.height()), [time.perf_counter() + 1.5], [0]

    class Screen(QWidget):
        def paintEvent(self, _):
            painter = QPainter(self)
            paint(painter, ground, time.perf_counter() - begun[0], area.width(), area.height())
            frames[0] += 1
    screen = Screen(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
    screen.setWindowTitle('Moving test picture')
    screen.setAttribute(Qt.WA_OpaquePaintEvent)
    screen.setGeometry(area)
    screen.show()
    screen.activateWindow()
    (out / 'start.json').write_text(json.dumps(begun))

    settled = []

    def tick():
        if time.perf_counter() - begun[0] > SECONDS + .5 and not settled:
            settled.append(True)
            screen.update()
        if settled and time.perf_counter() - begun[0] <= SECONDS + STILL:
            return
        if settled:
            (out / 'frames.json').write_text(json.dumps(frames))
            app.quit()
        screen.update()
    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(33)
    app.exec()


def memory():
    """Megabytes this process keeps for itself."""
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [(f'n{i}', ctypes.c_size_t) for i in range(9)]
    counters = Counters(cb=ctypes.sizeof(Counters))
    ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(ctypes.windll.kernel32.GetCurrentProcess()), ctypes.byref(counters), counters.cb)
    return round(counters.n8 / 1e6)


def lens(out):
    from arabic_lens.windows import enable_dpi
    enable_dpi()
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    import arabic_lens.app as application
    application.HotkeyManager.register = lambda *a, **k: []
    application.Application.check_updates = lambda *a, **k: None
    (out / 'data').mkdir(exist_ok=True)
    qt = QApplication([])
    qt.setQuitOnLastWindowClosed(False)
    app = application.Application(qt, str(out / 'data'), True)
    app.settings.watch_fullscreen, app.settings.cache_enabled = True, False
    manager, looks, cpu = app.overlays, [], []

    def look():
        now = time.perf_counter()
        looks.append([now, [[key, manager.results[key].source, manager.results[key].arabic, w.x(), w.y(), w.width(), w.height()]
                            for key, w in list(manager.windows.items()) if w.isVisible() and not w.closing and key in manager.results]])
        cpu.append([now, time.process_time(), memory()])

    def finish():
        (out / 'looks.json').write_text(json.dumps(dict(looks=looks, cpu=cpu), ensure_ascii=False), encoding='utf-8')
        os._exit(0)
    app.engine.prepare().result(90)
    app.engine.set_watch(True)
    timer = QTimer()
    timer.timeout.connect(look)
    timer.start(50)
    (out / 'ready').write_text('')
    QTimer.singleShot((SECONDS + STILL + 9) * 1000, finish)
    qt.exec()


def judge(out):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication
    from arabic_lens.windows import enable_dpi
    enable_dpi()
    qt = QApplication.instance() or QApplication([])
    area = QGuiApplication.primaryScreen().geometry()
    width, height = area.width(), area.height()
    begun = json.loads((out / 'start.json').read_text())[0]
    record = json.loads((out / 'looks.json').read_text(encoding='utf-8'))
    plain = lambda text: re.sub('[^a-z0-9]', '', text.lower())
    alike = lambda a, b: SequenceMatcher(None, plain(a), plain(b)).ratio()
    rows, extra = [], {}
    for entry in TEXTS:
        text, first, last = entry[:3]
        seen, gone, off, covered = None, first, [], []
        for moment, overlays in record['looks']:
            seconds = moment - begun
            mine = [o for o in overlays if alike(o[1], text) > .75]
            if not mine:
                continue
            if first <= seconds < last:
                seen = seconds - first if seen is None else seen
                _, _, arabic, x, y, w, h = mine[0]
                left, top, wide, high = ink(entry, seconds, width, height)
                across = max(0, min(x + w, left + wide) - max(x, left)) * max(0, min(y + h, top + high) - max(y, top))
                covered.append(across / (wide * high))
                off.append(max(abs(y + h / 2 - top - high / 2), abs(x - left)))
            gone = max(gone, seconds)
        middle = lambda values: sorted(values)[len(values) // 2] if values else None
        rows.append(dict(text=text, arabic=arabic if seen is not None else None, after=seen and round(seen, 2),
                         covered=covered and round(middle(covered), 2), off=off and round(middle(off), 1),
                         gone=round(gone - last, 2) if seen is not None else None))
    for moment, overlays in record['looks']:
        for o in overlays:
            if all(alike(o[1], entry[0]) <= .75 for entry in TEXTS) and 0 <= moment - begun:
                extra.setdefault(o[1], moment - begun)
    def cores(first, last):
        times = [c for c in record['cpu'] if first <= c[0] - begun <= last]
        return round((times[-1][1] - times[0][1]) / (times[-1][0] - times[0][0]), 3)
    result = dict(windows=sys.getwindowsversion().build, screen=[width, height], frames=json.loads((out / 'frames.json').read_text())[0],
                  cores=cores(0, SECONDS), cores_still=cores(SECONDS + STILL - 10, SECONDS + STILL), megabytes=max(c[2] for c in record['cpu']), extra={k: round(v, 1) for k, v in extra.items()}, texts=rows)
    result['success'] = all(row['after'] is not None and row['covered'] >= .9 and row['gone'] <= 3 for row in rows)
    (out / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    return result


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.stdout.reconfigure(encoding='utf-8')
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 3 and sys.argv[2] == '--picture':
        from PySide6.QtGui import QImage, QPainter
        from PySide6.QtWidgets import QApplication
        qt = QApplication([])
        image = QImage(1920, 1080, QImage.Format_RGB32)
        painter = QPainter(image)
        paint(painter, ground_image(1920, 1080), 13.5, 1920, 1080)
        painter.setPen('red')
        for entry in TEXTS:
            if entry[1] <= 13.5 < entry[2]:
                painter.drawRect(*ink(entry, 13.5, 1920, 1080))
        painter.end()
        image.save(sys.argv[3])
        return 0
    if len(sys.argv) > 2:
        {'game': game, 'lens': lens}[sys.argv[2]](out)
        return 0
    for name in ('ready', 'start.json', 'looks.json', 'frames.json'):
        (out / name).unlink(missing_ok=True)
    start = lambda role: subprocess.Popen([sys.executable, __file__, str(out), role])
    watcher = start('lens')
    end = time.time() + 120
    while not (out / 'ready').exists() and time.time() < end and watcher.poll() is None:
        time.sleep(.2)
    player = start('game')
    player.wait(SECONDS + 60)
    watcher.wait(60)
    result = judge(out)
    title = f'title=full screen on build {result["windows"]}::'
    print('::notice ' + title + json.dumps({k: v for k, v in result.items() if k != 'texts'}, ensure_ascii=False))
    for row in result['texts']:
        print('::notice ' + title + json.dumps(row, ensure_ascii=False))
    return 0 if result['success'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
