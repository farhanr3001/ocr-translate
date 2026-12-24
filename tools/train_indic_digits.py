"""Train the small classifier for Arabic-Indic digits (arabic_lens/data/reader/digits.npz).

The Arabic text network often drops or confuses these ten simple shapes, and a
wrong number is the worst kind of mistake. Every digit is one connected stroke
in ordinary fonts, so a two-layer network on single strokes reads them well.
Training pictures are drawn here with installed fonts; no data is downloaded.
Fonts in HELD_OUT are never trained on and give the reported accuracy.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen' if '--offscreen' in sys.argv else 'windows')
import cv2
import numpy as np
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from arabic_lens.indic_digits import CLASSES, strokes, shape_features  # noqa: E402

HELD_OUT = {'Tahoma', 'Sakkal Majalla', 'Times New Roman'}
app = QApplication.instance() or QApplication([])
rng = np.random.default_rng(7)


def picture(text, family, size, bold, ink, paper):
    image = QImage(size * (len(text) + 3), size * 3, QImage.Format_RGB888)
    image.fill(QColor(*paper))
    painter = QPainter(image)
    font = QFont(family)
    font.setPixelSize(size)
    font.setBold(bold)
    font.setStyleStrategy(QFont.NoFontMerging)
    painter.setFont(font)
    painter.setPen(QColor(*ink))
    painter.setLayoutDirection(Qt.LeftToRight)
    painter.drawText(QRect(size, 0, image.width() - size, image.height()), Qt.AlignLeft | Qt.AlignVCenter,
                     '\u202d' + text + '\u202c')  # Drawn in exactly this order.
    painter.end()
    data = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())
    return data[:, :image.width() * 3].reshape(image.height(), image.width(), 3)[:, :, ::-1].copy()


def families():
    wanted = []
    for family in QFontDatabase.families(QFontDatabase.Arabic):
        if family.startswith('@') or QFontDatabase.isPrivateFamily(family):
            continue
        drawn = [picture(d, family, 40, False, (0, 0, 0), (255, 255, 255)).tobytes() for d in '٠١٢٣٤٥٦٧٨٩']
        if len(set(drawn)) == 10:  # Ten different shapes: a real digit font.
            wanted.append(family)
    return wanted


def samples(names, count):
    features, labels = [], []
    while len(labels) < count:
        text = ''.join(rng.choice(list('٠١٢٣٤٥٦٧٨٩'), rng.integers(2, 6)))
        if rng.random() < .35:
            text = text[:1] + str(rng.choice(['٫', '٬', '/', '-', ':', '%', '٪'])) + text[1:]
        dark = rng.random() < .5
        low, high = rng.integers(0, 70, 3), rng.integers(170, 256, 3)
        size = int(rng.integers(11, 44))
        image = picture(text, str(rng.choice(names)), size, rng.random() < .35,
                        tuple(map(int, high if dark else low)), tuple(map(int, low if dark else high)))
        if rng.random() < .5:
            image = cv2.GaussianBlur(image, (3, 3), float(rng.uniform(.3, .9)))
        if rng.random() < .5:
            image = np.clip(image + rng.normal(0, rng.uniform(1, 9), image.shape), 0, 255).astype(np.uint8)
        found = strokes(image)
        glyphs = [c for c in text]
        # ":" is two dots and "%" three pieces; only clean one-to-one rows train.
        if len(found) != len(glyphs) or any(c in ':%٪' for c in glyphs):
            continue
        for (box, mask), glyph in zip(found, glyphs):
            features.append(shape_features(mask, box, [b for b, _ in found]))
            labels.append(CLASSES.index(glyph))
    return np.array(features, np.float32), np.array(labels)


def train(x, y, hidden=96, steps=3500):
    sizes = [(x.shape[1], hidden), (hidden, len(CLASSES))]
    weights = [rng.normal(0, (2 / a) ** .5, (a, b)).astype(np.float32) for a, b in sizes] + [
        np.zeros(hidden, np.float32), np.zeros(len(CLASSES), np.float32)]
    first, second = [np.zeros_like(w) for w in weights], [np.zeros_like(w) for w in weights]
    for step in range(1, steps + 1):
        pick = rng.integers(0, len(y), 256)
        a, target = x[pick] * (rng.random((256, x.shape[1])) > .08), y[pick]
        h = np.maximum(0, a @ weights[0] + weights[2])
        out = h @ weights[1] + weights[3]
        p = np.exp(out - out.max(1, keepdims=True))
        p /= p.sum(1, keepdims=True)
        p[np.arange(256), target] -= 1
        p /= 256
        back = (p @ weights[1].T) * (h > 0)
        grads = [a.T @ back + 1e-4 * weights[0], h.T @ p + 1e-4 * weights[1], back.sum(0), p.sum(0)]
        rate = 2e-3 * (.1 if step > steps * .7 else 1)
        for i, g in enumerate(grads):
            first[i] = .9 * first[i] + .1 * g
            second[i] = .999 * second[i] + .001 * g * g
            weights[i] -= (rate * first[i] / (1 - .9 ** step) / (np.sqrt(second[i] / (1 - .999 ** step)) + 1e-8)).astype(np.float32)
    return weights


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    names = families()
    known, unseen = [n for n in names if n not in HELD_OUT], [n for n in names if n in HELD_OUT]
    print(len(known), 'training fonts:', ', '.join(known))
    print('held out:', ', '.join(unseen))
    x, y = samples(known, 12000)
    weights = train(x, y)
    for title, group in (('same fonts, new pictures', known), ('unseen fonts', unseen)):
        tx, ty = samples(group, 2500)
        scores = np.maximum(0, tx @ weights[0] + weights[2]) @ weights[1] + weights[3]
        got = scores.argmax(1)
        print(f'{title}: {np.mean(got == ty):.2%} of {len(ty)}; confused:',
              ', '.join(f'{CLASSES[a]}->{CLASSES[b]}' for a, b in list(zip(ty[got != ty], got[got != ty]))[:12]))
    np.savez_compressed(ROOT / 'arabic_lens/data/reader/digits.npz',
                        **{k: w.astype(np.float16) for k, w in zip(('w1', 'w2', 'b1', 'b2'), weights)})
