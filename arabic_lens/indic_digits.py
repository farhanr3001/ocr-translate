"""Reading Arabic-Indic numbers (٠-٩) stroke by stroke. See tools/train_indic_digits.py."""
from pathlib import Path

import cv2
import numpy as np

from .models import Rect

CLASSES = '٠١٢٣٤٥٦٧٨٩٫٬/-'
SIDE = 16


def strokes(image):
    """[(Rect, mask)] of the separate strokes of one short row, left to right."""
    gray = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2GRAY)
    scale = max(1.0, 48 / gray.shape[0])
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    paper = int(np.median(np.concatenate((gray[0], gray[-1], gray[:, 0], gray[:, -1]))))
    apart = cv2.absdiff(gray, np.full_like(gray, paper))
    level, _ = cv2.threshold(apart, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = (apart > max(24, level * .9)).astype(np.uint8)
    count, names, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count < 2:
        return []
    tallest = max(stats[1:, 3])
    found = []
    for index in range(1, count):
        x, y, w, h, area = stats[index]
        if area < max(6, (tallest * .09) ** 2) or max(w, h) < tallest * .1:
            continue
        piece = names[y:y + h, x:x + w] == index
        cuts = [0, w]
        if h > tallest * .6 and w > h * 1.15:
            # Neighbouring digits that touch: cut where the ink is thinnest.
            parts = max(2, round(w / (h * .75)))
            weight = piece.sum(axis=0)
            reach = max(1, round(w / parts * .3))
            cuts = [0] + [int(c - reach + np.argmin(weight[c - reach:c + reach + 1]))
                          for c in (round(w * n / parts) for n in range(1, parts))] + [w]
        for left, right in zip(cuts, cuts[1:]):
            part = piece[:, left:right]
            rows = np.flatnonzero(part.any(axis=1))
            if right - left >= 2 and rows.size:
                found.append((Rect(int(x + left), int(y + rows[0]), int(right - left), int(rows[-1] - rows[0] + 1)),
                              part[rows[0]:rows[-1] + 1]))
    return sorted(found, key=lambda item: item[0].x + item[0].w / 2)


def shape_features(mask, box, row):
    """The stroke in a square, plus its size and height within the number."""
    side = max(mask.shape)
    square = np.zeros((side, side), np.float32)
    y, x = (side - mask.shape[0]) // 2, (side - mask.shape[1]) // 2
    square[y:y + mask.shape[0], x:x + mask.shape[1]] = mask
    small = cv2.resize(square, (SIDE, SIDE), interpolation=cv2.INTER_AREA)
    top, bottom = min(b.y for b in row), max(b.bottom for b in row)
    tall = max(1, max(b.h for b in row))
    place = [box.h / tall, box.w / tall, (box.y + box.h / 2 - top) / max(1, bottom - top),
             mask.mean(), min(3, box.w / max(1, box.h)) / 3]
    return np.concatenate((small.ravel(), np.float32(place) * 2))


class DigitReader:
    def __init__(self, path):
        data = np.load(path)
        self.w1, self.w2, self.b1, self.b2 = (data[k].astype(np.float32) for k in ('w1', 'w2', 'b1', 'b2'))

    def read(self, image):
        """(number as drawn, lowest certainty), e.g. ('١٠:٣٠', .98)."""
        found = strokes(image)
        if not found:
            return '', 0.0
        row = [box for box, _ in found]
        x = np.array([shape_features(mask, box, row) for box, mask in found], np.float32)
        scores = np.maximum(0, x @ self.w1 + self.b1) @ self.w2 + self.b2
        odds = np.exp(scores - scores.max(1, keepdims=True))
        odds /= odds.sum(1, keepdims=True)
        tall = max(box.h for box in row)
        text, sure = [], 1.0
        skip = 0
        for index, (box, choice, odd) in enumerate(zip(row, odds.argmax(1), odds.max(1))):
            if skip:
                skip -= 1
                continue
            # A word space is wider than digit spacing. Digits keep an even
            # pitch, so narrow ones (١ and ٠) are judged from their centres.
            if index and box.x - row[index - 1].right > tall * .48 and (
                    box.x + box.w / 2 - row[index - 1].x - row[index - 1].w / 2 > tall * 1.02):
                text.append(' ')
            following = row[index + 1] if index + 1 < len(row) else None
            third = row[index + 2] if index + 2 < len(row) else None
            if third and max(box.h, third.h) < tall * .6 < following.h and box.y != third.y and (
                    third.x - box.right < tall * .55) and abs(box.y - third.y) > tall * .25:
                text.append('%')  # A small ring or dot on each side of a slash.
                skip = 2
                continue
            if (following and max(box.h, following.h, box.w, following.w) < tall * .5
                    and abs(box.x + box.w / 2 - following.x - following.w / 2) < tall * .2
                    and abs(box.y - following.y) > tall * .2):
                text.append(':')  # Two dots, one above the other.
                skip = 1
                continue
            text.append(CLASSES[choice])
            sure = min(sure, float(odd))
        return ''.join(text), sure
