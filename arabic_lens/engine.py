import asyncio
import logging
import threading
import time
import math
from dataclasses import replace
from difflib import SequenceMatcher
from PySide6.QtCore import QObject, Signal
from .windows import CaptureService, PreviewCaptureService, active_window, window_identity, source_window_current, window_at_rect, monitor_rect, unfocused
from .models import Rect, Translation, neighboring_line_pitch
from .ocr import WindowsOcrProvider, OcrService
from .translation import HttpTranslationProvider, TranslationService, TranslationError
from .text import TextFilterService, belongs_to_region
from .detection import TextRegionDetector, RegionTracker
from .app_catalog import AppBlockService
from .app_scope import AppScope
from .anchors import VisualAnchors
from .icons import mark, plain, shifted
from .languages import source_of
from .scene import TextScene
from .screen_changes import ScreenChanges
from .scrolling import PageFollower, QuickFollower, move_segment, seen
from .readings import background_moves, believable, numbers, partial_reread, quality, same_line_reread, swap_numbers, text_appeared, words_remain

log = logging.getLogger(__name__)
SCENERY = .5  # Seconds of large changes after which an area counts as moving pictures.


def whole_screen_tiles(bounds, preview_shape):
    """Partition a focused window using one low-resolution change preview.

    Each tile owns only its core pixels. The padded capture supplies OCR context
    across tile boundaries, without letting neighbouring motion dirty that tile.
    """
    height, width = preview_shape[:2]
    # A small document/dialogue is one semantic block; splitting it would
    # truncate long lines and numerical values at tile boundaries.
    if bounds.w < 1200 or bounds.h < 650:
        columns = rows = 1
    else:
        columns = max(1, min(6, math.ceil(bounds.w / 384)))
        rows = max(1, min(4, math.ceil(bounds.h / 360)))
    for row in range(rows):
        y0, y1 = bounds.y + bounds.h * row // rows, bounds.y + bounds.h * (row + 1) // rows
        py0, py1 = height * row // rows, height * (row + 1) // rows
        for column in range(columns):
            x0, x1 = bounds.x + bounds.w * column // columns, bounds.x + bounds.w * (column + 1) // columns
            px0, px1 = width * column // columns, width * (column + 1) // columns
            core = Rect(x0, y0, x1 - x0, y1 - y0)
            # Wide context keeps a dialogue/tweet line intact even when its
            # centre falls in one tile and its ends cross tile boundaries.
            padded = Rect(x0 - 256, y0 - 96, core.w + 512, core.h + 192).intersect(bounds)
            yield core, padded, (px0, py0, px1, py1)


CARET = 12  # Preview pixels: a blinking text cursor changes no more than this, a scroll far more.


def different(current, previous, limit):
    """1 where any channel of two captures differs by more than `limit`, else 0."""
    import cv2
    return cv2.bitwise_not(cv2.inRange(cv2.absdiff(current, previous), (0,) * 4, (limit,) * 4)) & 1


def dirty_capture_rects(previous, current, bounds, preview_bounds=None, tracked=()):
    """Map changed preview islands to small physical OCR crops.

    A fullscreen tile previews only its non-overlapping core, while its OCR
    capture includes padding for sentences crossing tile edges. The mapping
    must therefore use *core* coordinates rather than padded-capture bounds.
    """
    import cv2
    import numpy as np

    if previous is None:
        return [bounds]
    mask = different(current, previous, 12)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_RECT, (5, 3)))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    view = preview_bounds or bounds
    height, width = mask.shape
    margin_x = min(256, max(64, round(view.w * .12)))
    margin_y = min(96, max(32, round(view.h * .09)))
    crops = []
    for x, y, w, h, area in stats[1:]:
        if area < 3:
            continue
        left = view.x + int(x * view.w / width) - margin_x
        top = view.y + int(y * view.h / height) - margin_y
        right = view.x + math.ceil((x + w) * view.w / width) + margin_x
        bottom = view.y + math.ceil((y + h) * view.h / height) + margin_y
        crop = Rect(left, top, right - left, bottom - top).intersect(bounds)
        if crop.w < 8 or crop.h < 8:
            continue
        # If one word within an existing sentence changed, read the entire
        # sentence again. A fixed crop around the changed letters can turn
        # "find the treasure" into just "treasure" and lose context.
        for old in tracked:
            if crop.intersect(old).w and crop.intersect(old).h:
                crop = crop.union(old).intersect(bounds)
        merged = True
        while merged:
            merged = False
            for index, existing in enumerate(crops):
                if crop.intersect(existing).w and crop.intersect(existing).h:
                    crop = crop.union(crops.pop(index))
                    merged = True
                    break
        crops.append(crop)
    if len(crops) > 8:
        return [bounds]
    return crops


def same_words(source, blocks):
    """Do OCR blocks still show `source`? Tolerates OCR noise (a caret read
    as a letter, punctuation) but not an edited or different sentence."""
    import re
    from .text import normalize
    from .scene import similarity
    key = normalize(source)
    if not key:
        return False
    compact = re.sub('[^a-z0-9\u0621-\u064a]', '', key)
    candidates = [normalize(block.text) for block in blocks]
    if len(candidates) > 1:
        candidates.append(normalize(' '.join(block.text for block in blocks)))
    for text in candidates:
        if not text:
            continue
        letters = re.sub('[^a-z0-9\u0621-\u064a]', '', text)
        if letters == compact or (len(compact) >= 8 and compact in letters):
            return True
        ratio = similarity(key, text)
        if ratio >= .94 or (len(key) >= 24 and ratio >= .9):
            return True
    return False


def same_bright_strokes(reference, current):
    """Match pale glyphs on dark backing without matching its changing scenery."""
    import numpy as np
    if reference is None or current is None or reference.shape != current.shape or not reference.size:
        return False
    old = reference >= 172
    new = current >= 172
    union = np.count_nonzero(old | new)
    if not 16 <= union <= reference.size * .60:
        return False
    if np.median(reference) > 100 or np.median(current) > 100:
        return False
    return np.count_nonzero(old & new) >= union * .90


def merge_dirty_rects(rects, bounds):
    merged = []
    for area in rects:
        combined = area
        again = True
        while again:
            again = False
            for index, existing in enumerate(merged):
                if combined.intersect(existing).w and combined.intersect(existing).h:
                    combined = combined.union(merged.pop(index))
                    again = True
                    break
        merged.append(combined)
        if len(merged) > 8:
            return [bounds]
    return merged


def contained_text(small_text, small_rect, large_text, large_rect):
    """A padded OCR tile may see just the final line of another tile's paragraph."""
    from .text import normalize
    area = small_rect.w * small_rect.h
    if large_rect.w * large_rect.h <= area * 1.2:
        return False
    intersection = small_rect.intersect(large_rect)
    if intersection.w * intersection.h < area * .9:
        return False
    small, large = normalize(small_text), normalize(large_text)
    if not small or len(large) <= len(small) + 3:
        return False
    # The same pixels, read a little differently: "mave nightmares".
    return small in large or len(small) >= 8 and sum(
        run.size for run in SequenceMatcher(None, small, large, autojunk=False).get_matching_blocks() if run.size >= 3) >= .8 * len(small)


def cut_from_line(small_text, small_rect, large_text, large_rect, large_line):
    """A tile's edge may cut a row anywhere and leave one word of it.

    `large_line` is the height of the longer reading's type. Within a single
    row the place alone decides: both units looked at the same pixels, so a
    word there is part of the row however it was read ("-Tag", "Taz").
    """
    if large_rect.h > large_line * 1.6 or len(small_text) >= len(large_text) * .6 or quality(large_text) < .6:
        return False
    inside = small_rect.intersect(large_rect)
    return (large_rect.w >= small_rect.w * 1.5 and small_rect.h <= large_rect.h * 1.6
            and inside.w >= small_rect.w * .9 and inside.h >= small_rect.h * .6)


def rows_of(block, rect):
    """The lines of a paragraph as (text, rectangle) where `rect` holds the whole."""
    lines = getattr(block, '_lines', None) or []
    if len(lines) < 2:
        return [(block.text, rect)]
    x, y = min(line.rect.x for line in lines), min(line.rect.y for line in lines)
    return [(line.text, Rect(rect.x + line.rect.x - x, rect.y + line.rect.y - y, line.rect.w, line.rect.h)) for line in lines]


def piece_of(small_text, small_rect, large_block, large_rect, large_line):
    """One tile holds text of which this is only what another tile saw."""
    return contained_text(small_text, small_rect, large_block.text, large_rect) or any(
        cut_from_line(small_text, small_rect, text, rect, large_line) for text, rect in rows_of(large_block, large_rect))


def typical_line_height(segment, segments):
    """One text size for a whole Watch area (or Quick selection).

    Every overlay in the area uses the same Arabic size. OCR boxes of one
    font read 12-16 px tall depending on their letters, and an inline emote
    can make a single line read taller, so the upper quartile of all lines
    in the area is used rather than any single line's measurement.
    """
    heights = sorted(s.line_height for s in segments) or [segment.line_height]
    return heights[min(len(heights) - 1, (len(heights) * 3) // 4)]


def readable_item(text):
    """Real on-screen text worth keeping clear of, not OCR noise from
    scenery (a single stray glyph, dashes, punctuation)."""
    import re
    return bool(re.search('[A-Za-z0-9\u0621-\u064a]{2}', text))


def same_place_text(a_text, a_rect, b_text, b_rect):
    """Two units read the same words at the same place (OCR may differ by a
    letter or two, e.g. a tile edge cutting a glyph)."""
    from .text import normalize
    from .scene import text_related
    return a_rect.overlap(b_rect) >= .5 and text_related(normalize(a_text), normalize(b_text))


def _gray_frame(engine, bounds):
    """What is on screen right now, or None where it cannot be seen."""
    from .scene import _gray
    try:
        frame, protected = engine._masked(engine.capture.capture(bounds).copy(), bounds)
    except OSError:
        return None
    return None if protected else _gray(frame)


def reconcile_zone_blocks(engine, state, bounds, blocks):
    """Suppress only overlapping fragments; never touch disjoint watch areas.

    Fullscreen tiles overlap through their padding, and Watch areas may
    overlap. A block that is merely part of another unit's longer block is a
    duplicate; a shorter block held by another unit yields to the longer one.
    """
    from .scene import first_line_height
    kept = []
    for block in blocks:
        absolute = Rect(bounds.x+block.rect.x,bounds.y+block.rect.y,block.rect.w,block.rect.h)
        duplicate = False
        for other in getattr(engine,'zone_states',{}).values():
            if other is state or 'bounds' not in other or 'scene' not in other:
                continue
            other_bounds = other['bounds']
            for segment in list(other['scene'].segments.values()):
                old_rect = Rect(other_bounds.x+segment.rect.x,other_bounds.y+segment.rect.y,segment.rect.w,segment.rect.h)
                same = same_place_text(block.text, absolute, segment.text, old_rect)
                if piece_of(block.text, absolute, segment.block, old_rect, segment.line_height) or (
                        same and len(block.text) <= len(segment.text) + 3):
                    duplicate = True
                    # Shown here before the other unit had it all? Then it goes.
                    for own in list(state['scene'].segments.values()):
                        r = own.rect
                        if same_place_text(own.text, Rect(bounds.x + r.x, bounds.y + r.y, r.w, r.h), block.text, absolute):
                            engine._retire_segment(state, own.id)
                    break
                if piece_of(segment.text, old_rect, block, absolute, first_line_height(block)) or same:
                    engine._retire_segment(other, segment.id)
            if duplicate: break
        if not duplicate: kept.append(block)
    return kept


def keep_unchanged_watch_lines(scene, blocks, image, np, verified=None):
    """Ignore repeat reads or fragments of a still-intact neighboring line."""
    from .scene import _gray, crop
    from .text import normalize
    unchanged = {}
    kept = []
    preserved = {}
    verified = verified or {}
    for block in blocks:
        key = normalize(block.text).rstrip(',;:')
        for segment in scene.segments.values():
            evidence = verified.get(segment.id)
            reference = evidence[0] if evidence is not None else segment.rect
            old = segment.key.rstrip(',;:')
            repeated = (key and segment.shown_key.rstrip(',;:') == key
                        and block.rect.overlap(reference) >= .25)
            overlap = block.rect.intersect(reference)
            fragment = (key and key != old and (key in old or partial_reread(old, key))
                        and overlap.w * overlap.h >= block.rect.w * block.rect.h * .72
                        and abs(block.rect.y - reference.y) <= max(3, reference.h * .4))
            if not (repeated or fragment):
                continue
            if repeated and block.icons and not segment.block.icons:
                continue  # The same words, but only this read saw their icon.
            if segment.id not in unchanged:
                current = crop(image, segment.rect)
                unchanged[segment.id] = (current is not None and segment.pixels is not None
                                         and np.array_equal(_gray(current), segment.pixels))
                if not unchanged[segment.id] and evidence is not None and segment.shown_key == segment.key:
                    source, top, pixels = evidence
                    row = source.y - top
                    actual = crop(image, source)
                    unchanged[segment.id] = (actual is not None and np.array_equal(
                        _gray(actual), pixels[row:row + source.h, source.x:source.right]))
                if not unchanged[segment.id] and current is not None and believable(segment.text):
                    # A cut-short read over moving scenery: every letter of the
                    # longer line is still there, so the longer line stands.
                    gray = _gray(current)
                    unchanged[segment.id] = (background_moves(segment.pixels, gray, segment.line_height)
                                             and segment.remains(image))
            if unchanged[segment.id]:
                old_block = segment.block
                if old_block.rect != segment.rect:
                    old_block = replace(old_block, rect=segment.rect)
                    if hasattr(segment.block, '_last_line'):
                        old_block._last_line = segment.block._last_line
                preserved[segment.id] = old_block
                break
        else:
            kept.append(block)
    for old in preserved.values():
        if not any(old.rect.overlap(block.rect) >= .5 and normalize(old.text) == normalize(block.text)
                   for block in kept):
            kept.append(old)
    return kept


def line_strips(rects, bounds):
    """Widen changed crops to whole text lines across the unit's width.

    A keystroke changes a few pixels at the end of a line; OCR of only those
    pixels would read a fragment. Reading the full-width strip keeps the line
    (and its neighbours above/below, via the vertical margin) intact.
    """
    return [Rect(bounds.x, area.y, bounds.w, area.h).intersect(bounds) for area in rects]


def fill_own_overlays(image, bounds, rects):
    """Blank our own visible overlays out of a capture of `bounds`.

    Used only when Windows refuses capture exclusion. Returns the protected
    rectangles relative to `bounds` (full-resolution coordinates).
    """
    if not rects:
        return []
    h, w = image.shape[:2]
    scale_x, scale_y = w / max(1, bounds.w), h / max(1, bounds.h)
    fill = image.reshape(-1, image.shape[2]).mean(axis=0).astype(image.dtype)
    protected = []
    for rect in rects:
        inter = rect.intersect(bounds)
        if not inter.w or not inter.h:
            continue
        relative = Rect(inter.x - bounds.x, inter.y - bounds.y, inter.w, inter.h)
        protected.append(relative)
        x0, y0 = int(relative.x * scale_x), int(relative.y * scale_y)
        x1, y1 = math.ceil(relative.right * scale_x), math.ceil(relative.bottom * scale_y)
        image[max(0, y0):min(h, y1), max(0, x0):min(w, x1)] = fill
    return protected


class Engine(QObject):
    fast_watch = True
    fast_watch_removal = True
    translated = Signal(object)
    removed = Signal(str)
    cleared = Signal()
    status = Signal(str)
    diagnostics = Signal(object)
    progress = Signal(object)
    ignore_translated = Signal(str, str)
    watch_changed = Signal(bool)
    tested = Signal(bool, str)
    manual_failed = Signal(str, object, object)
    source_moved = Signal(str, object)
    source_lost = Signal(str)
    region_alive = Signal(str)
    watch_cleared = Signal()
    page_moved = Signal(object)  # {id: (rectangle or None, rows that may be drawn)} after a scroll.
    merge_areas = staticmethod(lambda rects, bounds: merge_dirty_rects(rects, bounds))

    def __init__(self, settings, store):
        super().__init__()
        self.settings, self.store = settings, store
        self.app_blocks = AppBlockService(settings)
        self.app_scope = AppScope(settings)
        # Physical rectangles of our overlays that screen capture can see
        # (only when Windows refuses capture exclusion). Set by the app.
        self.own_overlays = lambda: ()
        self.watch = False
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, name="Lens processing", daemon=True)
        self.thread.start()
        self.ready.wait(5)

    def _run(self):
        import winrt.runtime
        import cv2
        cv2.setNumThreads(1)  # Small crops should not fan out across every CPU core.
        winrt.runtime.init_apartment(winrt.runtime.ApartmentType.MULTI_THREADED)
        asyncio.set_event_loop(self.loop)
        self.capture = CaptureService()
        self.screen_changed = asyncio.Event()
        self.follower = PageFollower(self)
        def changed():
            self.screen_changed.set()
            self.follower.changed.set()
        self.changes = ScreenChanges(lambda: self.loop.call_soon_threadsafe(changed))
        self.preview_capture = PreviewCaptureService()
        self.preview_capture.changes = self.changes
        self.ocr = None
        self.ocr_lock = asyncio.Lock()
        from .offline import TranslationProvider
        self.provider = TranslationProvider(self.settings)
        self.translator = TranslationService(self.provider, self.store)
        self.tracker = RegionTracker()
        self.zone_states = {}
        self.detector = TextRegionDetector()
        self.ocr_zone_tracking = True
        self.jobs = {}
        self.manual = self.watcher = None
        self.retire_probe = None
        self.page_watch = None
        self.context = None
        self.generation = 0
        self.backoff = 0
        self.anchors = VisualAnchors()
        self.anchor_watcher = None
        self.ready.set()
        try:
            self.loop.run_forever()
        finally:
            self.changes.stop()
            self.capture.close()
            self.preview_capture.close()
            winrt.runtime.uninit_apartment()
            self.loop.close()

    def _submit(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop)

    def prepare(self):
        """Prepare both engines on the processing loop without starting capture."""
        return self._submit(self._prepare())

    async def _prepare(self):
        results = await asyncio.gather(
            self._prepare_ocr(), self.provider.prepare(), return_exceptions=True,
        )
        for component, result in zip(('OCR', 'offline translation'), results):
            if isinstance(result, Exception):
                log.debug("Startup preparation for %s failed (%s)", component, type(result).__name__)

    def change_languages(self):
        """Load the reader and model for the newly chosen direction."""
        return self._submit(self._change_languages())

    async def _change_languages(self):
        self.anchors.items.clear()
        await self._prepare()
        await self.provider.release_unused()

    async def _prepare_ocr(self):
        import cv2
        import numpy as np

        async with self.ocr_lock:
            if self.ocr is None or getattr(self, 'ocr_source', None) != source_of(self.settings):
                sample = np.full((42, 180, 3), 255, dtype=np.uint8)
                cv2.putText(sample, 'Arabic Lens', (8, 28), cv2.FONT_HERSHEY_SIMPLEX, .65, (0, 0, 0), 1)
                provider = self._get_ocr().provider
                await provider.recognize(sample)
                if hasattr(provider, 'recognize_moving'):
                    # Ready before the first game or video, not during it.
                    await provider.recognize_moving(sample)

    def _get_ocr(self):
        language = source_of(self.settings)
        if self.ocr is None or getattr(self, 'ocr_source', language) != language:
            if language == 'ar':
                from .bundled_reader import ArabicOcrProvider
                provider = ArabicOcrProvider()
            else:
                provider = WindowsOcrProvider()
            self.ocr = OcrService(provider, TextFilterService(self.settings))
            self.ocr_source = language
        return self.ocr

    def translate_ignore_label(self, text):
        self._submit(self._translate_ignore_label(text))

    async def _translate_ignore_label(self, text):
        if source_of(self.settings) == 'ar':
            self.ignore_translated.emit(text, '')  # The loaded model reads Arabic.
            return
        try:
            arabic, _ = await self.translator.translate(text)
            self.ignore_translated.emit(text, arabic)
        except Exception:
            self.ignore_translated.emit(text, '')

    def _progress(self, key, rect, percent, stage, source_window=None):
        if self.settings.show_translation_boxes:
            self.progress.emit({'id':key, 'rect':rect, 'percent':percent, 'stage':stage,'source_window':source_window})

    async def _translate_progress(self, source, key, rect, source_window=None):
        Engine._progress(self, key, rect, 50, 'Queued',source_window)
        if isinstance(self.translator, TranslationService):
            return await self.translator.translate(source,
                on_started=lambda: Engine._progress(self,key,rect,75,'Translating',source_window))
        return await self.translator.translate(source)

    def toggle(self):
        self.set_watch(not self.watch)

    def set_watch(self, enabled):
        self._submit(self._set_watch(enabled))

    def _forget_zones(self):
        """Watch starts afresh: other areas, another window or switched off."""
        self.zone_states.clear()
        if getattr(self, 'follower', None):
            self.follower.clear()

    def _put_away(self, index):
        """Clear one unit alone, as another app now covers its area."""
        state = self.zone_states.pop(index, None)
        if state is None:
            return
        follower = getattr(self, 'follower', None)
        parts = [state]
        if follower and 'bounds' in state:
            area = follower.area(state)
            follower.looks.pop(area, None)
            follower.misses.pop(area, None)
            parts.append(follower.screens.pop(area, None) or {})
        for part in parts:
            for segment_id in (list(part['scene'].segments) if 'scene' in part else []) + list(part.get('away', ())):
                self._retire_segment(part, segment_id, already_removed=True)

    def _drop_watch_anchors(self):
        for key in list(self.anchors.items):
            if key.startswith('watch-'):
                self.anchors.items.pop(key, None)

    async def _set_watch(self, enabled):
        # Quick Translate results are independent of Watch: toggling Watch
        # retires only Watch overlays and anchors.
        self._drop_watch_anchors()
        self.watch = enabled
        self.generation += 1
        if self.retire_probe:
            self.retire_probe.cancel()
            await asyncio.gather(self.retire_probe, return_exceptions=True)
            self.retire_probe = None
        if self.page_watch:
            self.page_watch.cancel()
            await asyncio.gather(self.page_watch, return_exceptions=True)
            self.page_watch = None
        if self.watcher:
            self.watcher.cancel()
            await asyncio.gather(self.watcher, return_exceptions=True)
            self.watcher = None
        self._cancel_jobs()
        self.tracker.clear()
        Engine._forget_zones(self)
        self.context = None
        self.watch_cleared.emit()
        self.watch_changed.emit(enabled)
        self.app_scope.reset()
        if enabled:
            self.changes.start()
            self.watcher = asyncio.create_task(self._watch_loop())
            if self.fast_watch_removal:
                self.retire_probe = asyncio.create_task(self._probe_watch_sources())
            self.page_watch = asyncio.create_task(self.follower.run())
        else:
            self.changes.stop()

    def _cancel_jobs(self):
        for task in self.jobs.values():
            task.cancel()
        self.jobs.clear()

    async def _watch_loop(self):
        import numpy as np
        frame_generation = self.generation
        try:
            while self.watch:
                started = time.monotonic()
                if frame_generation != self.generation:
                    Engine._forget_zones(self)
                    frame_generation = self.generation
                active = active_window(False if self.settings.watch_fullscreen else self.settings.active_only)
                if active:
                    self.unfocused_since = None
                elif self.settings.watch_fullscreen:
                    active = Engine._screen_without_focus(self, started)
                if active and self.app_blocks.blocked(active[0]):
                    # An explicit app exclusion is different from a transient
                    # focus gap. Stop that Watch context and its jobs without
                    # touching unrelated Quick Capture translations.
                    if self.context is not None:
                        self.generation += 1
                        self._cancel_jobs()
                        for state in self.zone_states.values():
                            for segment_id in list(state['scene'].segments) + list(state.get('away', ())) if 'scene' in state else []:
                                self.removed.emit(segment_id)
                        self.tracker.clear()
                        Engine._forget_zones(self)
                        self._drop_watch_anchors()
                        self.context = None
                        frame_generation = self.generation
                    await asyncio.sleep(max(.05, min(self.settings.scan_ms, 250) / 1000))
                    continue
                configured = [] if self.settings.watch_fullscreen else (self.settings.watch_areas or ([self.settings.watch_region] if self.settings.watch_region else []))
                zones = []
                if active:
                    # A manually selected rectangle belongs to the screen, not
                    # to whichever window happened to have focus on this tick.
                    # A click outside it cannot change its capture geometry.
                    zones = [Rect(*area) for area in configured] if configured else [active[1]]
                    zones = [zone for zone in zones if zone.w >= 8 and zone.h >= 8]
                if not active:
                    # Our own Settings window or a momentary focus transition
                    # must not clear unchanged translated text. Closed/minimized
                    # source windows are handled by SourceWindowMonitor.
                    await asyncio.sleep(max(.05, min(self.settings.scan_ms, 250) / 1000))
                    continue
                identity = (self.settings.watch_fullscreen, tuple(zones))
                if identity != self.context:
                    self.generation += 1
                    self._cancel_jobs()
                    self.tracker.clear()
                    Engine._forget_zones(self)
                    self.watch_cleared.emit()
                    self.context = identity
                    self._drop_watch_anchors()
                    frame_generation = self.generation
                if active and not (self.manual and not self.manual.done()):
                    scan_plan, outer = [], {}
                    index = 0
                    # Areas may belong to one app: they rest while it is not what they show.
                    scope = self.app_scope if configured and self.settings.watch_only_app else None
                    drawn = {}
                    tiled = any(zone.w >= 1200 and zone.h >= 650 for zone in zones)
                    for bounds in zones:
                        large = bounds.w >= 1200 and bounds.h >= 650 or not configured
                        if scope and not scope.showing(bounds):
                            for _ in whole_screen_tiles(bounds, (180, 320)) if large else (bounds,):
                                Engine._put_away(self, index)
                                index += 1
                            continue
                        if large:
                            try:
                                overview = self.preview_capture.capture(bounds).copy()
                            except OSError:
                                # A mode switch can briefly invalidate desktop capture.
                                index += sum(1 for _ in whole_screen_tiles(bounds, (180, 320)))
                                continue
                            for core, padded, (x0,y0,x1,y1) in whole_screen_tiles(bounds,overview.shape):
                                scan_plan.append((index,Engine._reach(self,index,padded),overview[y0:y1,x0:x1],core,True))
                                outer[index] = drawn[index] = bounds
                                index += 1
                        else:
                            drawn[index] = bounds
                            scan_plan.append((index,bounds,None,None,len(zones)>1 or tiled))
                            index += 1
                    # Rotate service order, keeping stable zone IDs. A busy feed
                    # near the top-left cannot monopolize every translation slot.
                    cursor = getattr(self,'scan_cursor',0) % max(1,len(scan_plan))
                    self.scan_cursor = cursor + 1
                    scan_plan = scan_plan[cursor:] + scan_plan[:cursor]
                    if self.fast_watch and self.settings.provider == 'Built-in offline':
                        scan_plan.sort(key=lambda entry: Engine._watch_scan_priority(self.zone_states, entry, np))
                    if any(entry[3] is not None and 'settled' in self.zone_states.get(entry[0], {}) for entry in scan_plan):
                        await self._scan_moved_screen(scan_plan, active[2], np, active[0])
                    waiting, again = list(scan_plan), list(scan_plan)
                    while waiting:
                        if not self.watch or frame_generation != self.generation:
                            break
                        entry = Engine._next_scan(self.zone_states, waiting, again, time.monotonic())
                        index,bounds,preview,core,multiple = entry
                        if scope and not scope.showing(drawn[index]):
                            Engine._put_away(self, index)
                            continue
                        if core is not None:  # Another tile may have widened it by now.
                            bounds = self.zone_states.get(index, {}).get('reach') or bounds
                        owner = active[0]
                        if configured:
                            # A drawn area belongs to the window visible beneath
                            # it, not to whichever app has focus at the moment.
                            beneath = window_at_rect(bounds)
                            if beneath:
                                owner = beneath[0]
                        try:
                            await self._scan_zone(index,bounds,owner,active[2],np,started,
                                preview=preview,core=core,multiple=multiple,outer=outer.get(index))
                        except OSError:
                            # Retry this unit next tick. Keep Watch and the other
                            # units running through a temporary capture failure.
                            state = self.zone_states.get(index)
                            if state is not None:
                                state['preview'] = None
                        if scope and not scope.showing(drawn[index]):
                            Engine._put_away(self, index)  # It may have read the other app.
                fast_watch = self.fast_watch and self.settings.provider == 'Built-in offline' and self.settings.scan_ms == 500
                interval = 100 if fast_watch else min(self.settings.scan_ms, 250)
                if Engine._calm(self, zones, 5):
                    interval = max(interval, 300)  # A change still ends the wait at once.
                if any('settled' in state for state in self.zone_states.values()):
                    interval = 30  # A page is scrolling: read what comes into view.
                await Engine._until_next_look(self, max(.05 if interval > 50 else .01, interval / 1000 - (time.monotonic() - started)), zones, started)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception('Watch loop stopped')
            self._report(exc)
            self.watch = False
            self._cancel_jobs()
            self.watch_cleared.emit()
            self.watch_changed.emit(False)

    def _screen_without_focus(self, now):
        """Full-screen Watch goes on once nothing has had the focus for a second."""
        if not unfocused():  # Our own window is in front.
            self.unfocused_since = None
            return None
        if getattr(self, 'unfocused_since', None) is None:
            self.unfocused_since = now
        if now - self.unfocused_since < 1:
            return None
        context = self.context
        screen = context[1][0] if context and context[0] and context[1] else monitor_rect()
        beneath = window_at_rect(screen)  # An excluded app stays excluded.
        return beneath[0] if beneath else 0, screen, ''

    @staticmethod
    def _watch_scan_priority(states, entry, np):
        index, _bounds, preview, _core, _multiple = entry
        state = states.get(index, {})
        prior = state.get('preview')
        if state.get('urgent_ocr'):
            return 0
        if prior is not None and preview is not None:
            pixels = np.count_nonzero(different(preview, prior, 12))
            if 8 <= pixels <= preview.shape[0] * preview.shape[1] * .18:
                return 1
        return 2

    @staticmethod
    def _next_scan(states, waiting, again, now):
        """The next unit of this round. One where text was just seen to come or
        go need not wait for the others, not even if it had its turn already."""
        due = lambda entry: (states.get(entry[0], {}).get('urgent_ocr')
                             and now - states[entry[0]].get('last_ocr', 0) >= .16)
        for queue in (waiting, again):
            entry = next((entry for entry in queue if due(entry)), None)
            if entry is not None:
                if queue is again:
                    again.remove(entry)
                else:
                    waiting.remove(entry)
                return entry
        return waiting.pop(0)

    def _masked(self, image, bounds):
        """Hide our own capture-visible overlays from a capture (rare fallback)."""
        rects = tuple(self.own_overlays() or ())
        if not rects:
            return image, []
        return image, fill_own_overlays(image, bounds, rects)

    async def _scan_ocr_zone(self, index, bounds, hwnd, title, np, started,
            preview=None, core=None, multiple=None, outer=None):
        """Keep one Watch unit's on-screen text and Arabic overlays in sync.

        A cheap preview detects pixel changes. Changed areas, widened to whole
        lines, are OCR'd after a short quiet period (with a cadence cap during
        continuous change). Each read is reconciled into the unit's TextScene:
        grown/edited lines keep their overlay and are retranslated once their
        words settle, absorbed fragments and vanished text are retired at once.
        Unchanged units cost one preview per tick and never OCR again.
        """
        if multiple is None:
            multiple = len(self.settings.watch_areas) > 1
        namespace = f'{index}-' if multiple else ''
        state = self.zone_states.setdefault(index, {'preview': None, 'image': None,
            'scene': TextScene('watch-' + namespace)})
        scene = state['scene']
        state['namespace'] = namespace
        if state.get('bounds', bounds) != bounds:
            Engine._rebase(self, state, state['bounds'], bounds)
        state['bounds'] = bounds
        state['core'] = core
        state['outer'] = outer
        if 'settled' in state:
            await self._scan_moved_page(state, bounds, core, title, np, hwnd)
            return
        if preview is None:
            preview = self.preview_capture.capture(bounds)
        preview, _ = self._masked(preview.copy(), bounds)
        previous_preview = state['preview']
        now = time.monotonic()
        fast_tile = core is not None and self.fast_watch and self.settings.provider == 'Built-in offline'
        changed_pixels = max(8, min(64, preview.shape[0] * preview.shape[1] // 900))
        first_frame = previous_preview is None
        local_change = False
        changed = first_frame
        if not first_frame:
            pixels = np.count_nonzero(different(preview, previous_preview, 12))
            changed = pixels >= changed_pixels
            local_change = changed and pixels <= preview.shape[0] * preview.shape[1] * .18
            # A few strong pixels can be the final characters after an edit.
            # Weak noise still needs the ordinary full-preview threshold.
            if (not changed and now - state.get('last_visual_change', float('-inf')) < .75
                    and any(segment.line_height <= 12 for segment in scene.segments.values())):
                changed = np.count_nonzero(different(preview, previous_preview, 32)) >= 4
        follower, was_calm = getattr(self, 'follower', None), state.get('calm', True)
        state['calm'] = not changed or local_change
        if (changed and not first_frame and follower and self.settings.overlay.follow_content and pixels > CARET
                # (With a video on the page looks are rare; a scroll changes far more than it.)
                and (follower.due(PageFollower.area(state)) or not local_change and (core is None or was_calm)
                     and follower.hopeful(PageFollower.area(state)))
                and follower.look(PageFollower.area(state), fresh=.01) and 'settled' in state):
            await self._scan_moved_page(state, bounds, core, title, np, hwnd)
            return
        if changed and not first_frame and not local_change:
            # Most of the area keeps changing: a game or video, not a page
            # that scrolled once. Its text goes to the bundled reader.
            if now - state.get('scenery_at', float('-inf')) > .7:
                state['scenery_from'] = now
            state['scenery_at'] = now
        if changed:
            image = self.capture.capture(bounds).copy()
            image, state['protected'] = self._masked(image, bounds)
            state['preview'] = preview.copy()
            state['earlier'] = state.get('image')
            state['verify_count'] = 0
            state['image'] = image
            if self.settings.overlay.follow_content:
                self._follow_scene(state, image, bounds)
            tracked = [Rect(bounds.x + s.rect.x, bounds.y + s.rect.y, s.rect.w, s.rect.h)
                for s in scene.segments.values()]
            dirty = dirty_capture_rects(previous_preview, preview, bounds, core, tracked)
            if dirty:
                if not first_frame:
                    dirty = line_strips(dirty, bounds)
                state['pending_dirty'] = merge_dirty_rects(
                    state.get('pending_dirty', []) + dirty, bounds)
                state['last_change'] = now
                if not first_frame:
                    state['last_visual_change'] = now
        elif (not state.get('pending_dirty') and scene.segments
                and now - state.get('audit_at', now if first_frame else 0) >= 1.5):
            # Light audit: one full-resolution capture checks that every known
            # line still has the pixels it was read with. Small changes (a few
            # letters, a short word vanishing) can stay under the preview's
            # noise threshold; without this they would never be re-read.
            state['audit_at'] = now
            self._audit_scene(state, bounds, now)
        elif not state.get('pending_dirty') and state.get('verify_at') and now >= state['verify_at']:
            # The 320x180 change preview deliberately ignores a few pixels of
            # video noise, which also hides the final keystroke or two ("e.",
            # "?"). Re-check the lines just read at full resolution once the
            # area is quiet, and read them again if they really changed.
            state['verify_at'] = None
            self._verify_read(state, bounds, np, now)
        pending = state.get('pending_dirty', [])
        # During continuous change (typing, scrolling, video) OCR waits for a
        # short quiet period, with a cadence cap so text is never starved.
        video_cadence = .25 if (fast_tile or (core is None and bounds.h <= 240 and bounds.w >= bounds.h * 2)) else .7
        read_now = bool(pending) and (first_frame
            or (fast_tile and local_change and now - state.get('last_ocr', now) >= .12)
            or now - state.get('last_change', now) >= .16
            or now - state.get('last_ocr', now) >= video_cadence
            or (state.get('urgent_ocr') and now - state.get('last_ocr', 0) >= .16))
        if self.fast_watch and pending and changed and not first_frame and not state.get('urgent_ocr'):
            # Moving scenery: read when text appears or a known line changes,
            # not on every pass. A slow regular read remains the safety net.
            since = now - state.get('last_ocr', now)
            if not read_now and since >= .12:
                read_now = self._watch_text_changed(state)
            elif read_now and fast_tile and not local_change and since < .9:
                read_now = self._watch_text_changed(state)
        elif (self.fast_watch and read_now and fast_tile and not changed and not first_frame
                and not state.get('urgent_ocr') and now - state.get('last_ocr', 0) < 1.5):
            # Slowly drifting scenery pauses constantly. Right after a read,
            # only strokes that are on screen now and not yet known need another.
            fresh, _ = self._masked(self.capture.capture(bounds).copy(), bounds)
            read_now = self._watch_text_changed(state, fresh)
        if read_now:
            state['audit_at'] = now
            state['fast_ocr'] = fast_tile and changed
            await self._read_scene(state, bounds, core, np, now, hwnd)
        elif fast_tile and not changed and not pending and state.get('refine_dirty') and now - state.get('last_change', now) >= .22:
            state['pending_dirty'] = state.pop('refine_dirty')
            state['fast_ocr'] = False
            await self._read_scene(state, bounds, core, np, now, hwnd)
        if now >= self.backoff:
            self._schedule_scene(state, bounds, title, hwnd, now)
        if self.settings.debug:
            self.diagnostics.emit({'regions': [(s.id,
                Rect(bounds.x+s.rect.x, bounds.y+s.rect.y, s.rect.w, s.rect.h), s.key[:12])
                for s in scene.segments.values()],
                'scan_ms': round((time.monotonic() - started)*1000)})

    async def _scan_moved_page(self, state, bounds, core, title, np, hwnd):
        """A scan of a unit whose page has scrolled since the last one.

        Overlays already went along (see `scrolling.py`). Only what came into
        view is read, while the page still moves as well as when it stops.
        """
        if core is not None:
            return  # The tiles of a screen share one reading: `_scan_moved_screen`.
        if self.follower.settle(state):
            state['preview'] = self._masked(self.preview_capture.capture(bounds).copy(), bounds)[0]
            state['audit_at'] = time.monotonic()
            state.pop('settled', None)
        now = time.monotonic()
        since = now - state.get('last_ocr', float('-inf'))
        if state.get('pending_dirty') and (now - state['slid_at'] >= .04 or since >= .2):
            await self._read_scene(state, bounds, core, np, now, hwnd)
        self._schedule_moved(state, title, hwnd)

    def _schedule_moved(self, state, title, hwnd):
        """Translate what the scroll brought: all of it at once when it stops."""
        now = time.monotonic()
        if now < self.backoff:
            return
        stopped = now - state.get('slid_at', 0) >= .04 and not state.get('pending_dirty') and state.pop('unsettled', False)
        if stopped and self.fast_watch and self.settings.provider == 'Built-in offline' and self.settings.stability_ms == 400:
            waiting = {s.id for s in state['scene'].segments.values() if not s.is_shown and not s.view}
            self._schedule_scene(state, state['bounds'], title, hwnd, now, early_ids=waiting, fresh_ids=waiting, scrolled=True)
        self._schedule_scene(state, state['bounds'], title, hwnd, now)

    async def _scan_moved_screen(self, plan, title, np, hwnd):
        """Read what a scroll brought into view on a screen that has several tiles.

        One look at the whole strip instead of one for each tile it crosses:
        lines arrive whole, and all of them after a single reading.
        """
        for outer in {self.zone_states[index]['outer'] for index, _, _, core, _ in plan
                      if core is not None and 'settled' in self.zone_states.get(index, {})}:
            entries = [(self.zone_states[index], preview) for index, _, preview, _, _ in plan
                       if self.zone_states.get(index, {}).get('outer') == outer and self.zone_states[index].get('image') is not None]
            tiles = [state for state, _ in entries]
            if outer not in self.follower.looks:
                continue
            unit = self.follower.screen(outer, tiles)
            unit.setdefault('slid_at', time.monotonic())
            known = [Rect(s['bounds'].x - outer.x + r.x, s['bounds'].y - outer.y + r.y, r.w, r.h) for s in tiles
                     for r in [g.rect for g in s['scene'].segments.values() if not g.view] + s.get('ocr_lines', [])]
            done = self.follower.settle(unit, known)
            now = time.monotonic()
            if unit['pending_dirty'] and (done or now - unit['slid_at'] >= .04 or now - unit.get('last_ocr', 0) >= .25):
                strips, look = unit['pending_dirty'], self.follower.looks[outer]
                unit['pending_dirty'], unit['last_ocr'] = [], now
                travel, picture, found, values = unit.get('travel', 0), look.frame, [], []
                for strip in strips:
                    x, y = strip.x - outer.x, strip.y - outer.y
                    async with self.ocr_lock:
                        blocks = await self._get_ocr().read(picture[y:y + strip.h, x:x + strip.w])
                        values += [Rect(x + l.rect.x, y + l.rect.y, l.rect.w, l.rect.h)
                                   for l in list(getattr(self.ocr, 'last_lines', [])) + list(getattr(self.ocr, 'last_values', []))
                                   if not l.text or readable_item(l.text)]
                    found += [self._placed_block(block, x, y) for block in blocks]
                strips = [Rect(s.x - outer.x, s.y - outer.y, s.w, s.h) for s in strips]
                _, found, strips, values = self.follower.relocate(unit, picture, travel, found, strips, values)
                places = [(self.follower.view(s)[0], s.get('travel', 0)) for s in tiles]  # (It may move on meanwhile.)
                for state, (image, travel) in zip(tiles, places):
                    if not any(s is state for s in self.zone_states.values()):
                        return  # Watch was restarted meanwhile.
                    bounds, core, own = state['bounds'], state['core'], []
                    dx, dy = outer.x - bounds.x, outer.y - bounds.y
                    for block in found:
                        r = Rect(outer.x + block.rect.x, outer.y + block.rect.y, block.rect.w, block.rect.h)
                        if core.x <= r.x + r.w // 2 < core.right and core.y <= r.y + r.h // 2 < core.bottom:
                            origin, block = block._offset, self._placed_block(block, dx, dy)
                            block._offset = origin[0] + dx, origin[1] + dy
                            own.append((r, block))
                    for r, _ in own:
                        if r.intersect(bounds) != r:  # Longer than this tile: read again with more room.
                            Engine._widen(state, r, r.h, now)
                    own = [block for r, block in own if r.intersect(bounds) == r]
                    here = Rect(core.x - outer.x, core.y - outer.y, core.w, core.h)
                    areas = [Rect(a.x + dx, a.y + dy, a.w, a.h) for a in (s.intersect(here) for s in strips) if a.w and a.h]
                    if own or areas:
                        lines = [Rect(r.x + dx, r.y + dy, r.w, r.h) for r in values if r.overlap(here) > .5]
                        await self._read_scene(state, bounds, core, np, now, hwnd, given=(
                            image, travel, own, areas, lines))
                self.follower.hand_over(outer)
            if done and not unit['pending_dirty']:
                self.follower.screens.pop(outer, None)
                for state, preview in entries:
                    if state.pop('settled', None) is not None:
                        state['preview'] = self._masked(preview.copy(), state['core'])[0]
                        state['audit_at'] = now
            for state in tiles:
                self._schedule_moved(state, title, hwnd)

    @staticmethod
    def _placed_block(block, dx, dy):
        """A block of a partial picture in the coordinates of its unit."""
        moved = replace(block, rect=Rect(dx + block.rect.x, dy + block.rect.y, block.rect.w, block.rect.h),
            container=Rect(dx + block.container.x, dy + block.container.y,
                block.container.w, block.container.h) if block.container else None,
            icons=shifted(block.icons, dx, dy))
        for attribute in ('_last_line', '_lines'):
            if hasattr(block, attribute):
                setattr(moved, attribute, getattr(block, attribute))
        moved._offset = (dx, dy)  # Line rectangles stay crop-relative.
        return moved

    @staticmethod
    def _watch_text_changed(state, latest=None):
        from .scene import _gray, crop
        image, scene = state['image'], state['scene']
        earlier = state.get('earlier')
        if latest is not None:
            earlier, image = image, latest
        known = []
        for segment in scene.segments.values():
            if numbers(segment.text) or not believable(segment.text):
                return True  # Digits can change without disturbing the strokes much.
            current = _gray(crop(image, segment.rect))
            if not (segment.pixels is not None and current is not None and current.shape == segment.pixels.shape
                    and (VisualAnchors.identical(current, segment.pixels)
                         or segment.remains(image))):
                return True
            known.append(segment.rect)
        return text_appeared(earlier, image, known + state.get('ocr_lines', []))

    def _audit_scene(self, state, bounds, now):
        from .scene import _gray, blank, crop, locate
        scene = state['scene']
        image = self.capture.capture(bounds).copy()
        image, protected = self._masked(image, bounds)
        stale = []
        for segment in scene.segments.values():
            if segment.pixels is None:
                continue
            if segment.view and seen(segment.pixels, _gray(image), segment.rect, segment.line_height):
                continue  # Cut by the edge of the area; the rest is as it was.
            if any(segment.rect.intersect(p).w * segment.rect.intersect(p).h >= segment.rect.w * segment.rect.h * .5
                   for p in protected):
                continue
            current = _gray(crop(image, segment.rect))
            if (current is not None and not blank(current) and VisualAnchors.identical(current, segment.pixels)
                    and segment.icons_remain(image, still=True)):
                continue  # (One changed button is too little to notice in a long line.)
            found = locate(segment, image)
            if found is not None and (found != segment.rect or not segment.block.icons):
                continue  # Same words, moved: anchors/next read handle it.
            stale.append(Rect(bounds.x, bounds.y + segment.rect.y - 6, bounds.w, segment.rect.h + 12).intersect(bounds))
        state['audit_at'] = now
        if stale:
            state['image'] = image
            state['pending_dirty'] = merge_dirty_rects(state.get('pending_dirty', []) + stale, bounds)
            state['last_change'] = now - 1  # Quiet already: read on this tick.

    def _verify_read(self, state, bounds, np, now):
        image = state.get('image')
        strips = state.get('last_dirty') or []
        if image is None or not strips or state.get('verify_count', 0) >= 3:
            return
        changed = []
        for area in strips:
            absolute = Rect(bounds.x + area.x, bounds.y + area.y, area.w, area.h).intersect(bounds)
            if not absolute.w or not absolute.h:
                continue
            current = self.capture.capture(absolute).copy()
            current, _ = self._masked(current, absolute)
            before = image[absolute.y - bounds.y:absolute.bottom - bounds.y, absolute.x - bounds.x:absolute.right - bounds.x]
            if before.shape != current.shape:
                continue
            if np.count_nonzero(different(current, before, 24)) > 4:
                image[absolute.y - bounds.y:absolute.bottom - bounds.y, absolute.x - bounds.x:absolute.right - bounds.x] = current
                changed.append(absolute)
        if changed:
            state['verify_count'] = state.get('verify_count', 0) + 1
            state['pending_dirty'] = merge_dirty_rects(changed, bounds)
            state['last_change'] = now - 1  # Already quiet: read on this tick.
            state['last_visual_change'] = now

    def _follow_scene(self, state, image, bounds):
        """Move overlays with scrolling text between OCR reads (no OCR)."""
        scene = state['scene']
        verified = state.get('verified_rows', {})
        if verified and not state.get('protected'):
            from .scene import _gray, crop
            gray = _gray(image)
            for identifier, evidence in list(verified.items()):
                segment = scene.segments.get(identifier)
                if segment is None or not segment.shown_key:
                    verified.pop(identifier, None)
                    continue
                moved = self._find_watch_row(gray, evidence)
                if moved is None:
                    latest = crop(gray, segment.rect)
                    if (segment.shown_key == segment.key and latest is not None and segment.pixels is not None
                            and VisualAnchors.identical(latest, segment.pixels)):
                        continue
                    rect, top, pixels = evidence
                    offset = rect.y - top
                    glyphs = pixels[offset:offset + rect.h, max(0, rect.x):rect.right]
                    on_screen = crop(gray, rect)
                    if on_screen is not None and VisualAnchors.identical(on_screen, glyphs):
                        continue
                    if words_remain(glyphs, on_screen, segment.line_height) or segment.remains(gray):
                        verified.pop(identifier, None)  # Same words, new scenery behind them.
                        continue
                    if Engine._drift(self, state, bounds, segment, gray):
                        continue
                    # This overlay was published against exact source pixels.
                    # Leave ordinary OCR reconciliation to recognize any edit.
                    segment.shown_key = segment.shown_source = ''
                    verified.pop(identifier, None)
                    self.anchors.items.pop(identifier, None)
                    self.removed.emit(identifier)
                elif moved != evidence[0]:
                    rect, top, pixels = evidence
                    verified[identifier] = (moved, top + moved.y - rect.y, pixels)
                    segment.rect = moved
                    self.source_moved.emit(identifier, Rect(
                        bounds.x + moved.x, bounds.y + moved.y, moved.w, moved.h))
        keys = {key for key in self.anchors.items if key in scene.segments and key not in verified and not scene.segments[key].view}
        if not keys:
            return
        moved, _lost = self.anchors.update(image, bounds, keys=keys)
        # A lost anchor is not proof the words vanished (hover, caret, colour);
        # the next OCR read of that area decides.
        for key, old, new in moved:
            segment = scene.segments.get(key)
            if segment is None:
                continue
            segment.rect = Rect(new.x - bounds.x, new.y - bounds.y, segment.rect.w, segment.rect.h)
            self.source_moved.emit(key, new)

    def _drift(self, state, bounds, segment, gray):
        """Take an overlay along with words that slide over the screen."""
        now = time.monotonic()
        if not getattr(self, 'fast_watch', False) or now - state.get('scenery_at', float('-inf')) > 2:
            return False  # Pages scroll; VisualAnchors follows those exactly.
        place = segment.drifted(gray)
        if place is None:
            return False
        if place != segment.rect:
            segment.slide(place, gray, now)
            state.get('verified_rows', {}).pop(segment.id, None)
            absolute = Rect(bounds.x + place.x, bounds.y + place.y, place.w, place.h)
            anchor = self.anchors.items.get(segment.id)
            if anchor:
                anchor.rect, anchor.pixels = absolute, segment.pixels
            if segment.shown_key:
                self.source_moved.emit(segment.id, absolute)
        return True

    def _calm(self, zones, seconds):
        """Windows reported no change in any of these areas for that long."""
        changes, since = getattr(self, 'changes', None), time.monotonic() - seconds
        return changes is not None and bool(zones) and all(changes.quiet(zone, since) for zone in zones)

    async def _until_next_look(self, seconds, zones, started):
        """Wait for the next look, or until something changes on a still screen."""
        changes, until = getattr(self, 'changes', None), time.monotonic() + seconds
        if changes is None or not zones or not all(changes.quiet(zone, started - .15) for zone in zones):
            await asyncio.sleep(seconds)  # A video or game: look on the clock.
            return
        while (left := until - time.monotonic()) > 0:
            self.screen_changed.clear()
            try:
                await asyncio.wait_for(self.screen_changed.wait(), left)
            except asyncio.TimeoutError:
                return
            if not all(changes.quiet(zone, started) for zone in zones):
                return

    def _watch_empty_rows(self, now):
        """Look for the next subtitle where the last one stood.

        In a film every part of the picture changes all the time, and a round of
        reading them all takes half a second. The next subtitle almost always
        comes at the place of the last one, so that row is looked at more often.
        """
        states = [state for state in self.zone_states.values() if 'scene' in state and state.get('core')]
        if not any(now - state.get('scenery_at', float('-inf')) < 2 for state in states):
            return
        for state in states:
            bounds, segments, rows = state['bounds'], state['scene'].segments, state.setdefault('text_rows', {})
            for segment in segments.values():
                if segment.shown_key and ' ' in segment.key:
                    rows[segment.id] = (bounds.y + segment.rect.y, segment.rect.h, segment.line_height, now)
            empty = None
            for identifier, (y, h, line, seen) in list(rows.items()):
                if now - seen > 15:
                    rows.pop(identifier)
                elif identifier not in segments and not any(
                        s.rect.y < y + h - bounds.y and y - bounds.y < s.rect.bottom for s in segments.values()):
                    empty = max(empty or (seen, y, h, line), (seen, y, h, line))
            if empty is None or state.get('urgent_ocr'):
                state.pop('row_looks', None)
                continue
            _, y, h, line = empty
            row = Rect(bounds.x, y - line // 2, bounds.w, h + line).intersect(bounds)
            try:
                frame, protected = self._masked(self.capture.capture(row).copy(), row)
            except OSError:
                continue
            looks = [look for look in state.get('row_looks', []) if look[0] == row]
            state['row_looks'] = looks[-1:] + [(row, frame)]
            if protected or len(looks) < 2 or not text_appeared(looks[1][1], frame, before=looks[0][1]):
                continue
            if now - state.get('last_ocr', 0) < .16:
                state['row_looks'] = looks  # Too soon after the last read; look again.
                continue
            try:
                state['image'] = self._masked(self.capture.capture(bounds).copy(), bounds)[0]
            except OSError:
                continue
            state['pending_dirty'] = merge_dirty_rects(state.get('pending_dirty', []) + [row], bounds)
            state['urgent_ocr'] = True

    async def _probe_watch_sources(self):
        """Confirm strong changes to visible text without waiting for OCR."""
        import numpy as np
        from .scene import _gray, crop, locate

        suspects = set()
        previews = {}
        cursor = 0
        while self.watch:
            await asyncio.sleep(.045)
            Engine._watch_empty_rows(self, time.monotonic())
            zones = [state for state in self.zone_states.values()
                     if state['bounds'].w * state['bounds'].h <= 1_100_000
                     and not state.get('protected') and 'settled' not in state
                     and any(s.shown_key for s in state['scene'].segments.values())]
            if not zones:
                suspects.clear()
                previews.clear()
                continue
            # Every overlay has been checked several times since the screen last
            # changed: wait for the next change, looking twice a second anyway.
            areas = [zone['bounds'] for zone in zones]
            if not suspects and Engine._calm(self, areas, 1 + .15 * len(zones)):
                await Engine._until_next_look(self, .45, areas, time.monotonic())
                if not self.watch:
                    return
            live_scenes = {zone['scene'] for zone in zones}
            previews = {scene: image for scene, image in previews.items() if scene in live_scenes}
            sliding = [zone for zone in zones if any(time.monotonic() - s.followed < .6
                                                     for s in zone['scene'].segments.values())]
            # Words on the move get every other look, so their overlay glides.
            state = sliding[cursor // 2 % len(sliding)] if sliding and cursor % 2 else zones[cursor // (2 if sliding else 1) % len(zones)]
            cursor += 1
            bounds, scene = state['bounds'], state['scene']
            previous = {item for item in suspects if item[0] is scene}
            suspects = {item for item in suspects
                        if item[0] is not scene and item[0] in live_scenes}
            try:
                preview = self.preview_capture.capture(bounds).copy()
                old_preview = previews.get(scene)
                previews[scene] = preview
                baseline = old_preview if old_preview is not None else state.get('preview')
                if baseline is not None and not previous and np.array_equal(preview, baseline):
                    continue
                follower = getattr(self, 'follower', None)
                if baseline is not None and follower and self.settings.overlay.follow_content:
                    # A scroll first: searching for each text takes far longer.
                    area = PageFollower.area(state)
                    if (baseline.shape != preview.shape or np.count_nonzero(different(preview, baseline, 12)) > CARET) \
                            and follower.due(area) and follower.look(area, fresh=.01) or 'settled' in state:
                        continue
                frame, protected = self._masked(self.capture.capture(bounds).copy(), bounds)
            except OSError:
                continue
            if protected:
                continue
            gray = _gray(frame)
            for segment in list(scene.segments.values()):
                if not segment.shown_key or segment.shown_key != segment.key or segment.pixels is None or segment.view:
                    continue
                current = crop(gray, segment.rect)
                # An OCR reread can refine the line's bounds after the older
                # verification sample was recorded. Check the current bounds
                # against their own pixels before comparing that older sample.
                if current is not None and VisualAnchors.identical(current, segment.pixels):
                    continue
                if segment.block.standalone and same_bright_strokes(segment.pixels, current):
                    continue
                if segment.remains(gray) or Engine._drift(self, state, bounds, segment, gray):
                    continue
                evidence = state.get('verified_rows', {}).get(segment.id)
                original = segment.pixels
                if evidence:
                    source, y, row = evidence
                    offset = source.y - y
                    original = row[offset:offset + source.h, max(0, source.x):source.right]
                if current is None or current.shape != original.shape or not original.size:
                    continue
                if VisualAnchors.identical(current, original):
                    continue
                if np.mean(np.abs(current.astype(np.int16) - original) > 35) < .19:
                    continue
                if (evidence and self._find_watch_row(gray, evidence) is not None) or locate(segment, gray):
                    continue
                identity = (scene, segment.id, segment.shown_key)
                if identity not in previous:
                    suspects.add(identity)
                    continue
                self._retire_segment(state, segment.id)
                # The preview may already have sampled the next subtitle.
                # Explicitly read this row even if nothing changes again.
                row = Rect(bounds.x, bounds.y + segment.rect.y - 16,
                           bounds.w, segment.rect.h + 32).intersect(bounds)
                state['pending_dirty'] = merge_dirty_rects(state.get('pending_dirty', []) + [row], bounds)
                state['image'] = frame
                state['urgent_ocr'] = True

    def _reach(self, index, padded):
        """The capture area of a tile: wider while it holds a line that is."""
        state = self.zone_states.get(index) or {}
        reach, bounds = state.get('reach'), state.get('bounds')
        if reach is None:
            return padded
        now = time.monotonic()
        if any(bounds.x + s.rect.x < padded.x or bounds.x + s.rect.right > padded.right
               for s in state['scene'].segments.values()):
            state['reach_at'] = now
        if now - state['reach_at'] > 20 or reach.intersect(padded) != padded:
            state.pop('reach')
            return padded
        return reach

    def _rebase(self, state, old, new):
        """Carry a tile's text over to a wider or narrower capture area.

        Everything in a scene counts from the corner of its area. Overlays stay
        where they are; translations still under way start again.
        """
        dx, dy = old.x - new.x, old.y - new.y
        move = lambda r: Rect(r.x + dx, r.y + dy, r.w, r.h)
        for segment in state['scene'].segments.values():
            if segment.pending_key:
                self._cancel_segment(segment)
            block = segment.block
            segment.block = replace(block, rect=move(block.rect), container=move(block.container) if block.container else None,
                                    icons=shifted(block.icons, dx, dy))
            for attribute in ('_last_line', '_lines'):
                if hasattr(block, attribute):
                    setattr(segment.block, attribute, getattr(block, attribute))
            if hasattr(block, '_offset'):
                segment.block._offset = (block._offset[0] + dx, block._offset[1] + dy)
            if segment.shown_icons == block.icons:
                segment.shown_icons = segment.block.icons
            segment.rect = move(segment.rect)
            if segment.ink is not None:
                segment.ink = (move(segment.ink[0]), segment.ink[1])
            segment.votes = None
        for segment, _ in state.get('away', {}).values():
            move_segment(segment, dx, dy)
        state['ocr_lines'] = [move(r) for r in state.get('ocr_lines', [])]
        for name in ('settled', 'aside', 'verified_rows', 'ocr_rows', 'confirm_frame', 'last_dirty', 'earlier', 'verify_at'):
            state.pop(name, None)
        state['preview'] = state['image'] = None  # Read the new area in full.

    @staticmethod
    def _widen(state, span, line, now):
        """Let this tile capture enough to read a line of that extent whole."""
        area = state.get('reach') or state['bounds']
        x, right = min(area.x, span.x - 2 * line), max(area.right, span.right + 2 * line)
        reach = Rect(x, area.y, right - x, area.h).intersect(state['outer'])
        if reach == state['bounds']:
            return False
        state['reach'], state['reach_at'] = reach, now
        return True

    async def _whole_rows(self, state, bounds, core, blocks, now):
        """Leave out lines that this tile's edge cuts, and widen it for its own.

        A subtitle may be wider than a tile with its margins. Every tile it
        crosses sees a piece of it; the one with the middle of the line shows it.
        """
        from .scene import first_line_height, text_related
        from .text import normalize
        outer, kept = state['outer'], []
        rows = [row for row in state.get('cut_rows', []) if now < row[3] + 10]
        known = [row for row in rows if now < row[3]]
        passed_on = [row for row in rows if now >= row[3] and row[2] == 'other']
        for block in blocks:
            r, line = block.rect, first_line_height(block)
            edge = 5 * line  # A reader may leave out the word that is cut.
            if not (r.x <= edge and bounds.x > outer.x or bounds.w - r.right <= edge and bounds.right < outer.right):
                kept.append(block)
                continue
            key, span = normalize(block.text), None
            here = Rect(bounds.x + r.x, bounds.y + r.y, r.w, r.h)
            row = next((row for row in known if abs(row[1].y - here.y) <= line and text_related(row[0], key)
                        and (row[2] != 'whole' or max(abs(row[1].x - here.x), abs(row[1].right - here.right)) <= line)), None)
            if row is None:
                area = Rect(outer.x, bounds.y + r.y - line, outer.w, r.h + 2 * line).intersect(outer)
                moment, seen_area, found = getattr(self, 'last_row', (float('-inf'), area, []))
                if not (time.monotonic() - moment < .3 and seen_area.w == area.w and seen_area.intersect(area).h >= .8 * area.h
                        and any(text_related(normalize(b.text), key) for b in found)):
                    # (The tile beside this one may just have read the same row.)
                    try:
                        async with self.ocr_lock:
                            frame, _ = self._masked(self.capture.capture(area).copy(), area)
                            moving = self.fast_watch and now - state.get('scenery_at', float('-inf')) < 2
                            found = await (self._get_ocr().read(frame, moving=True, scale=1.0) if moving
                                           else self._get_ocr().read(frame, audit=False))
                    except (OSError, RuntimeError):
                        found = []
                    seen_area, self.last_row = area, (time.monotonic(), area, found)
                spans = [Rect(seen_area.x + b.rect.x, seen_area.y + b.rect.y, b.rect.w, b.rect.h) for b in found]
                spans = [b for b in spans if b.intersect(here).w >= .9 * r.w and b.intersect(here).h >= .5 * min(r.h, b.h)]
                span = max(spans, key=lambda b: b.w, default=None)
                if span is None or span.w <= r.w + max(8, line):
                    verdict = 'whole'  # It merely ends beside the edge, or cannot be read better.
                elif core.x <= span.x + span.w // 2 < core.right:
                    verdict = 'own'
                elif (any(text_related(old[0], key) and abs(old[1].y - here.y) <= line for old in passed_on)
                        and not Engine._shown_elsewhere(self, state, here)):
                    verdict = 'whole'  # The tile with the middle never came to show it.
                else:
                    verdict = 'other'
                    for owner in self.zone_states.values():  # It need not find out by itself.
                        area = owner.get('core')
                        if (owner is not state and area and owner.get('outer') == outer and area.x <= span.x + span.w // 2 < area.right
                                and area.y <= here.y + here.h // 2 < area.bottom):
                            Engine._widen(owner, span, line, now)
                            Engine._read_soon(self, state, owner, span, line)
                row = (key, here, verdict, now + (20 if verdict == 'whole' else 3))
                known.append(row)
            if row[2] == 'whole':
                kept.append(block)
            elif span is not None and row[2] == 'own':
                state['widened'] = Engine._widen(state, span, line, now)
                known.remove(row)
        state['cut_rows'] = known + passed_on
        return kept

    def _tell_owner(self, state, here, now):
        """This tile's margin shows new words that a neighbour has yet to read."""
        x, y = here.x + here.w // 2, here.y + here.h // 2
        for owner in self.zone_states.values():
            area = owner.get('core')
            if (owner is state or not area or not (area.x <= x < area.right and area.y <= y < area.bottom)
                    or owner.get('urgent_ocr') or owner.get('last_ocr', now) >= now or now < owner.get('told_at', 0)):
                continue
            owner['told_at'] = now + .8
            Engine._read_soon(self, state, owner, here, here.h)

    def _read_soon(self, state, owner, span, line):
        """Have the tile with the middle of a line read it now, not next round."""
        if Engine._shown_elsewhere(self, state, span):
            return
        area = owner['bounds']
        row = Rect(area.x, span.y - line, area.w, span.h + 2 * line).intersect(area)
        try:
            owner['image'] = self._masked(self.capture.capture(area).copy(), area)[0]
        except OSError:
            return
        owner['pending_dirty'] = merge_dirty_rects(owner.get('pending_dirty', []) + [row], area)
        owner['urgent_ocr'] = True

    def _shown_elsewhere(self, state, here):
        """Another tile has text that covers this place on the screen."""
        for other in self.zone_states.values():
            if other is state or 'bounds' not in other or 'scene' not in other:
                continue
            corner = other['bounds']
            for segment in other['scene'].segments.values():
                r = segment.rect
                both = Rect(corner.x + r.x, corner.y + r.y, r.w, r.h).intersect(here)
                if both.w >= .8 * here.w and both.h >= .5 * min(here.h, r.h):
                    return True
        return False

    def _film(self, state, now):
        """Much of this screen is a moving picture: a game or a film.

        Its calmer corners go to the bundled reader too. The thorough reading
        meant for still pages takes up to .4 s, and all other tiles wait.
        """
        tiles = [s for s in self.zone_states.values() if s.get('outer') == state.get('outer') and s.get('core')]
        moving = [s['scenery_at'] - s['scenery_from'] for s in tiles if now - s.get('scenery_at', float('-inf')) < 2]
        many = lambda seconds: sum(lasted >= seconds for lasted in moving) * 3 >= len(tiles) > 1
        if many(1.5):
            self.film_until = now + 5  # A calm shot may follow.
        return self.fast_watch and (many(SCENERY) or now < getattr(self, 'film_until', 0))

    async def _read_scene(self, state, bounds, core, np, now, hwnd=None, given=None):
        """OCR the accumulated changed strips of one unit and reconcile.

        `given` is a reading made for several units at once: its picture, how
        far the page had travelled, and the blocks, areas and lines in it.
        """
        from .text import normalize
        scene = state['scene']
        image = state['image']
        dirty = state.pop('pending_dirty', [])
        fast = state.pop('fast_ocr', False)
        if fast:
            state['refine_dirty'] = merge_dirty_rects(state.get('refine_dirty', []) + dirty, bounds)
        else:
            dirty = merge_dirty_rects(dirty + state.pop('refine_dirty', []), bounds)
        urgent = state.pop('urgent_ocr', False)
        state['last_ocr'] = now
        state['last_dirty'] = [Rect(a.x - bounds.x, a.y - bounds.y, a.w, a.h) for a in dirty]
        state['verify_at'] = now + .4
        if image is None:
            return
        blocks, areas, seen_lines = [], [], []
        travel = state.get('travel', 0)
        if given:
            image, travel, blocks, areas, seen_lines = given
        for area in dirty:
            ox, oy = area.x - bounds.x, area.y - bounds.y
            relative = Rect(ox, oy, area.w, area.h)
            areas.append(relative)
            crop_image = image[oy:oy + area.h, ox:ox + area.w]
            if not crop_image.size:
                continue
            # Blank strips contain no English and need no OCR.
            if int(np.max(crop_image[:, :, :3])) - int(np.min(crop_image[:, :, :3])) < 12:
                continue
            async with self.ocr_lock:
                ocr = self._get_ocr()
                scenery = self.fast_watch and now - state.get('scenery_at', float('-inf')) < 2
                if (scenery and (fast or state['scenery_at'] - state['scenery_from'] >= SCENERY)
                        or core is not None and Engine._film(self, state, now)):
                    recognized = await ocr.read(crop_image, moving=True, scale=.67 if fast else 1.0)
                else:
                    recognized = await (ocr.read(crop_image, audit=False) if fast else ocr.read(crop_image))
                # Every OCR'd item, including values deliberately left
                # untranslated ("85 / 100"), so overlays never cover them.
                seen_lines += [Rect(ox + l.rect.x, oy + l.rect.y, l.rect.w, l.rect.h)
                               for l in list(getattr(self.ocr, 'last_lines', [])) + list(getattr(self.ocr, 'last_values', []))
                               if not l.text or readable_item(l.text)]
            for block in recognized:
                moved = Engine._placed_block(block, ox, oy)
                center_x = bounds.x + moved.rect.x + moved.rect.w // 2
                center_y = bounds.y + moved.rect.y + moved.rect.h // 2
                if core is not None and not (core.x <= center_x < core.right
                        and core.y <= center_y < core.bottom):
                    if fast and ' ' in moved.text.strip():
                        Engine._tell_owner(self, state, Rect(bounds.x + moved.rect.x, bounds.y + moved.rect.y,
                                                             moved.rect.w, moved.rect.h), now)
                    continue
                if any(normalize(old.text) == normalize(moved.text)
                        and old.rect.overlap(moved.rect) > .65 for old in blocks):
                    continue
                blocks.append(moved)
        scrolled = now - state.get('slid_at', float('-inf')) < 1.5
        if scrolled or state.get('travel', 0) != travel:
            # The page went on while this picture of it was read.
            image, blocks, areas, seen_lines = self.follower.relocate(state, image, travel, blocks, areas, seen_lines)
            travel, scrolled = state.get('travel', 0), True
        state['ocr_lines'] = [r for r in state.get('ocr_lines', [])
            if not any(r.intersect(a).w * r.intersect(a).h >= r.w * r.h * .5 for a in areas)] + seen_lines
        blocks = scene.rejoined(blocks)
        blocks = reconcile_zone_blocks(self, state, bounds, blocks)
        if core is not None and state.get('outer') and not given:
            blocks = await Engine._whole_rows(self, state, bounds, core, blocks, now)
            if state.get('travel', 0) != travel:
                image, blocks, areas, _ = self.follower.relocate(state, image, travel, blocks, areas, [])
        if any(segment.view for segment in scene.segments.values()):
            blocks = self.follower.without_cut(state, blocks, image)
        blocks = scene.split_by_history(blocks)
        blocks = keep_unchanged_watch_lines(scene, blocks, image, np, state.get('verified_rows'))
        added, updated, moved_ids, removed, replaced = scene.reconcile(
            blocks, areas, image, now, protected=state.get('protected', ()))
        if self.fast_watch and self.settings.provider == 'Built-in offline' and self.settings.stability_ms == 400:
            from .scene import _gray, crop
            rows = state.setdefault('ocr_rows', {})
            for identifier in set(rows) - scene.segments.keys():
                rows.pop(identifier)
            for segment in scene.segments.values():
                if segment.confirmed != now:
                    continue
                rect = segment.rect
                top = max(0, rect.y - 2)
                row = _gray(crop(image, Rect(0, top, bounds.w, rect.h + 4)))
                if row is not None and row.nbytes <= 250_000:
                    rows[segment.id] = (segment.text, (rect, top, row.copy()))
        for segment_id in removed:
            self._retire_segment(state, segment_id, already_removed=True)
        if scrolled:
            for segment_id in updated:
                scene.segments[segment_id].grown = float('-inf')  # The rest of it came into view; nobody types.
        for segment_id in replaced:
            # Entirely different words now: never leave the old Arabic on them.
            segment = scene.segments.get(segment_id)
            if segment is not None:
                self._cancel_segment(segment)
                segment.shown_key = segment.shown_source = ''
            self.anchors.items.pop(segment_id, None)
            self.removed.emit(segment_id)
        latest = None
        for segment_id in moved_ids:
            segment = scene.segments.get(segment_id)
            if segment is not None and segment.shown_key:
                if time.monotonic() - segment.followed < 1:
                    # The picture just read is older than the last look at
                    # these sliding words: go to where they are by now.
                    if latest is None:
                        latest = _gray_frame(self, bounds)
                    if latest is not None and Engine._drift(self, state, bounds, segment, latest):
                        continue
                rect = Rect(bounds.x + segment.rect.x, bounds.y + segment.rect.y, segment.rect.w, segment.rect.h)
                anchor = self.anchors.items.get(segment_id)
                if anchor:
                    # Its sample must come from the same place, or the next
                    # look finds the old sample and moves the overlay back.
                    anchor.rect = rect
                    if segment.pixels is not None and segment.pixels.size:
                        anchor.pixels = segment.pixels
                self.source_moved.emit(segment_id, rect)
        if self.settings.show_translation_boxes:
            source_window = window_identity(hwnd) if hwnd else None
            for segment_id in added + updated:
                segment = scene.segments.get(segment_id)
                if segment is not None and not segment.shown_key:
                    self.progress.emit({'id': segment_id, 'rect': Rect(bounds.x + segment.rect.x,
                        bounds.y + segment.rect.y, segment.rect.w, segment.rect.h),
                        'percent': 25, 'stage': 'Detected', 'source_window': source_window})
        # Compute complete, newly recognized lines while Watch confirms their
        # source. Edited/typewriter segments retain the usual settle policy.
        if (self.fast_watch and self.settings.provider == 'Built-in offline'
                and self.settings.stability_ms == 400 and time.monotonic() >= self.backoff):
            self._schedule_scene(state, bounds, title=self.context_title(hwnd), hwnd=hwnd,
                                 now=now, early_ids=set(added + replaced + (updated if self.fast_watch_removal else []))
                                 | {segment.id for segment in scene.segments.values()
                                    if segment.confirmed == now and not segment.is_shown and segment.agreed(now)},
                                 subtitle=urgent or (core is None and bounds.h <= 240 and bounds.w >= bounds.h * 2),
                                 fresh_ids=set(added + replaced + (updated if scrolled else [])), scrolled=scrolled)

    def context_title(self, hwnd):
        active = active_window()
        return active[2] if active and active[0] == hwnd else ''

    def _cancel_segment(self, segment):
        task = self.jobs.pop(segment.id, None)
        if task:
            task.cancel()
        segment.pending_key = ''

    def _retire_segment(self, state, segment_id, already_removed=False):
        if not already_removed:
            state['scene'].remove(segment_id)
        task = self.jobs.pop(segment_id, None)
        if task:
            task.cancel()
        self.anchors.items.pop(segment_id, None)
        self.removed.emit(segment_id)

    def _schedule_scene(self, state, bounds, title, hwnd, now, early_ids=None, subtitle=False, fresh_ids=(), scrolled=False):
        scene = state['scene']
        base = max(.2, min(.8, self.settings.stability_ms / 1000))
        capacity = max(0, min(12, self.settings.max_regions) - len(self.jobs))
        if not capacity or state.get('image') is None:
            return
        source_window = window_identity(hwnd) if hwnd else None
        if early_ids is None:
            ready = scene.due(now, base, capacity, image=state['image'])
        else:
            ready = [segment for segment in scene.segments.values()
                     if segment.id in early_ids and not segment.pending_key
                     and (not segment.shown_key or scrolled and not segment.is_shown and segment.id in fresh_ids
                         or segment.key == segment.shown_key and not segment.is_shown or (self.fast_watch_removal
                         and segment.shown_key != segment.key
                         and not segment.shown_key.startswith(segment.key)
                         and not segment.key.startswith(segment.shown_key)))
                     and segment.retry_after <= now and '\n' not in segment.text
                     and (segment.agreed(now) or Engine._early_watch_text(segment, state['image'], subtitle, base, segment.id in fresh_ids)
                          or swap_numbers(segment.shown_source, segment.shown_arabic, segment.text))][:capacity]
        if now - state.get('slid_at', float('-inf')) < .06:  # More of it may come into view with the next step.
            ready = [segment for segment in ready if not PageFollower.at_edge(state, segment)]
        for segment in ready:
            reference = state.get('ocr_rows', {}).get(segment.id)
            evidence = (reference[1] if reference and reference[0] == segment.text
                        and not state.get('protected') else None)
            if early_ids is not None and evidence is None:
                continue
            self._cancel_segment(segment)
            segment.pending_key = segment.key
            arguments = (state, segment, segment.key, segment.block, bounds, title,
                         self.generation, source_window, state['image'])
            coroutine = (self._translate_segment(*arguments, evidence=evidence, early=early_ids is not None) if evidence is not None
                         else self._translate_segment(*arguments))
            task = asyncio.create_task(coroutine)
            self.jobs[segment.id] = task
            task.add_done_callback(lambda completed, key=segment.id:
                self.jobs.pop(key, None) if self.jobs.get(key) is completed else None)

    @staticmethod
    def _early_watch_text(segment, image, subtitle, base, fresh=False):
        import re
        from .compact_text import has_dark_backing
        from .scene import settle_delay

        text = segment.text
        if (subtitle or text.endswith(('.', '?', '!', '؟'))) and len(text.split()) >= 4:
            return True
        if fresh and believable(text):
            # Typed lines start as a word or two; three words or a finished
            # phrase appeared whole. A short label gets a longer second look.
            return True
        if segment.block.standalone and settle_delay(text, base) <= max(.5, base):
            return True
        # Names and compounds can be valid tooltips even if the dictionary
        # would classify their last word as unfinished typing.
        return bool(re.fullmatch("[A-Za-z\u0621-\u064a]{2,}(?:[ '-][A-Za-z\u0621-\u064a]{2,}){0,4}[.!?؟]?", text)
                    and has_dark_backing(image, segment.rect))

    async def _translate_segment(self, state, segment, key, block, bounds, title, generation,
            source_window, image, evidence=None, early=False):
        import numpy as np
        from .scene import similarity
        scene = state['scene']
        source = block.text[:6000]
        start = time.monotonic()
        physical = Rect(bounds.x + block.rect.x, bounds.y + block.rect.y, block.rect.w, block.rect.h)
        try:
            if source_window and (not source_window_current(source_window)
                    or self.app_blocks.blocked(source_window[0])):
                segment.pending_key = ''
                return
            # A running counter or clock keeps its wording: change the digits
            # of the Arabic on screen at once instead of translating again.
            swapped = (swap_numbers(segment.shown_source, segment.shown_arabic, source)
                       if segment.shown_key and len(segment.shown_icons) == len(block.icons) else None)
            arabic, cached = (swapped, True) if swapped else await Engine._translate_progress(
                self, mark(source, block.icons), segment.id, physical, source_window)
            if early and not swapped:
                # A line that ends a sentence is complete. Anything else may
                # still be being typed: look again a moment after it was read.
                finished = source.rstrip().endswith(('.', '?', '!', '…', '؟')) and believable(source)
                pause = .03 if finished else .10 if len(source.split()) >= 3 or block.standalone else .20
                if segment.agreed(time.monotonic()):
                    pause = 0
                await asyncio.sleep(max(0, pause - (time.monotonic() - start)))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._report(exc)
            if segment.pending_key == key:
                segment.pending_key = ''
            if isinstance(exc, TranslationError) and exc.code == 'rate_limit':
                self.backoff = time.monotonic() + 30
            segment.failures += 1
            segment.retry_after = time.monotonic() + min(30, 2 * segment.failures)
            Engine._progress(self, segment.id, physical, 50, 'Retrying', source_window)
            return
        if segment.pending_key == key:
            segment.pending_key = ''
        segment.failures = 0
        if generation != self.generation or scene.segments.get(segment.id) is not segment:
            return
        if source_window and (not source_window_current(source_window)
                or self.app_blocks.blocked(source_window[0])):
            return
        verified_capture = evidence is not None
        if state.get('slid_at', float('-inf')) > start - 1:
            # The follower knows where the words are now, if they are still there.
            self.follower.look(PageFollower.area(state), fresh=.012)
            if scene.segments.get(segment.id) is not segment:
                return
            latest, gray = self.follower.view(state)
            if gray is not None and segment.pixels is not None and seen(segment.pixels, gray, segment.rect, segment.line_height):
                evidence, verified_capture, image = None, True, latest
                state.get('verified_rows', {}).pop(segment.id, None)
        if evidence is not None:
            if segment.text[:6000] != source:
                return
            confirmed = None
            if believable(source) and not numbers(source):
                # The letters are intact, whatever moved behind them.
                from .scene import _gray, crop
                frame = Engine._confirm_frame(self, state, bounds)
                rect, top, pixels = evidence
                original = pixels[rect.y - top:rect.y - top + rect.h, max(0, rect.x):rect.right]
                live = crop(_gray(frame), rect) if frame is not None else None
                if live is not None and not np.array_equal(original, live) and words_remain(original, live, segment.line_height):
                    confirmed = (rect, frame)
                    evidence = None
                    state.get('verified_rows', {}).pop(segment.id, None)
            if confirmed is None:
                confirmed = self._confirm_watch_row(state, bounds, evidence)
            if confirmed is None and block.standalone:
                from .scene import _gray, crop
                frame = state.get('confirm_frame', (0, None))[1]
                if frame is not None:
                    rect, top, pixels = evidence
                    start_y = rect.y - top
                    original = pixels[start_y:start_y + rect.h, rect.x:rect.right]
                    if same_bright_strokes(original, crop(_gray(frame), rect)):
                        confirmed = (rect, frame)
                        evidence = None  # No exact row to use for scroll following.
            if confirmed is None and segment.key == key and segment.agreed(time.monotonic()):
                # The regular reads have already returned these words twice.
                frame = state.get('image')
                if frame is not None:
                    confirmed = (segment.rect, frame)
                    evidence = None
                    state.get('verified_rows', {}).pop(segment.id, None)
            if confirmed is None:
                segment.pending_key = key
                try:
                    confirmed = await self._confirm_watch_text(state, bounds, segment, source)
                finally:
                    if segment.pending_key == key:
                        segment.pending_key = ''
                if confirmed is None and segment.key == key and segment.agreed(time.monotonic()):
                    confirmed = (segment.rect, state['image'])
                if (confirmed is None or generation != self.generation
                        or scene.segments.get(segment.id) is not segment or segment.text[:6000] != source
                        or (source_window and not source_window_current(source_window))):
                    return
                # A new background is valid evidence for this OCR result,
                # but it is no longer the immutable pixel row we started with.
                state.get('verified_rows', {}).pop(segment.id, None)
                evidence = None
            segment.rect, image = confirmed
            if evidence is not None:
                rect, top, pixels = evidence
                state.setdefault('verified_rows', {})[segment.id] = (
                    segment.rect, top + segment.rect.y - rect.y, pixels)
        if segment.key != key:
            # The words moved on while translating (typing). Show this interim
            # result only when it is closer to what is on screen than what is
            # already shown; the newer words are scheduled separately.
            if similarity(key, segment.key) < .6:
                return
            if segment.shown_key and similarity(segment.shown_key, segment.key) >= similarity(key, segment.key):
                return
        slid = False
        if self.fast_watch and time.monotonic() - state.get('scenery_at', float('-inf')) < 2:
            # The words may have slid on while they were being translated.
            latest = _gray_frame(self, bounds)
            slid = latest is not None and not segment.remains(latest) and Engine._drift(self, state, bounds, segment, latest)
        self.store.record(source, plain(arabic), title)
        rect = Rect(bounds.x + segment.rect.x, bounds.y + segment.rect.y, segment.rect.w, segment.rect.h)
        result = Translation(segment.id, source, arabic, rect, title, cached,
            round((time.monotonic() - start) * 1000), icons=block.icons)
        result.source_window = source_window
        # One font reads 12-16 px tall in OCR boxes depending on its letters;
        # use the typical height of similar lines so sizes match line to line.
        result.line_height = typical_line_height(segment, scene.segments.values())
        result.line_pitch = neighboring_line_pitch(segment.rect, state.get('ocr_lines', ()))
        placed = segment.block if segment.key == key else block  # (A scroll moved it along.)
        if placed.container:
            c = placed.container
            result.container = Rect(bounds.x + c.x, bounds.y + c.y, c.w, c.h)
        # Keep subtitles off neighbouring lines that are still being read.
        result.avoid_regions = [Rect(bounds.x + other.rect.x - 4, bounds.y + other.rect.y - 4,
            other.rect.w + 8, other.rect.h + 8) for other in scene.segments.values()
            if other is not segment and other.rect.overlap(segment.rect) < .1]
        result.avoid_regions += [Rect(bounds.x + r.x - 2, bounds.y + r.y - 2, r.w + 4, r.h + 4)
            for r in state.get('ocr_lines', []) if r.overlap(segment.rect) < .1]
        if self.settings.overlay.match_game:
            from .appearance import sample_cell_style
            result.style_hint = sample_cell_style(image, block)
        segment.shown_key, segment.shown_source, segment.shown_arabic = key, source, arabic
        segment.shown_icons = block.icons
        self.translated.emit(result)
        if segment.view:
            self.page_moved.emit({segment.id: PageFollower.placement(segment, bounds)})
        if self.settings.overlay.follow_content:
            current = image if verified_capture else state.get('image')
            if current is not None:
                self.anchors.add(result, current, segment.rect, float('inf'), capture_bounds=bounds)
                if slid and segment.id in self.anchors.items:
                    self.anchors.items[segment.id].pixels = segment.pixels
        if self.settings.debug:
            self.diagnostics.emit({'text': source, 'normalized': key, 'confidence': 'not provided by Windows OCR',
                'cached': cached, 'latency_ms': result.latency_ms, 'id': result.id})

    async def _confirm_watch_text(self, state, bounds, segment, source):
        """Check the actual words when moving video breaks exact pixel matching."""
        import numpy as np
        from .scene import crop
        from .text import normalize
        rect = segment.rect
        padding = 16
        if segment.block.standalone:
            area = Rect(rect.x - padding, rect.y - padding, rect.w + padding * 2, rect.h + padding * 2)
        else:
            area = Rect(0, rect.y - padding, bounds.w, rect.h + padding * 2)
        area = area.intersect(Rect(0, 0, bounds.w, bounds.h))
        try:
            async with self.ocr_lock:
                prior = state.get('image')
                frame, masked = self._masked(self.capture.capture(bounds).copy(), bounds)
                if masked or not area.h:
                    return None
                if time.monotonic() - state.get('scenery_at', float('-inf')) < 2 and self.fast_watch:
                    blocks = await self._get_ocr().read(crop(frame, area), moving=True, scale=1.0)
                else:
                    blocks = await self._get_ocr().read(crop(frame, area))
        except (OSError, RuntimeError):
            return None
        for block in blocks:
            observed = Rect(block.rect.x + area.x, block.rect.y + area.y, block.rect.w, block.rect.h)
            seen, wanted = normalize(block.text), normalize(source)
            if observed.overlap(rect) >= .5 and (seen == wanted or (believable(source) and same_line_reread(wanted, seen))):
                return observed, frame
        # Finishing a tiny word can change too few pixels in the preview.
        # A fresh capture has just disproved the scheduled OCR result.
        if prior is not None and state.get('image') is prior and segment.line_height <= 12:
            before, after = crop(prior, area), crop(frame, area)
            if before is not None and after is not None and before.shape == after.shape:
                changed = np.count_nonzero(different(after, before, 24))
                if changed > 4:
                    row = Rect(bounds.x + area.x, bounds.y + area.y, area.w, area.h)
                    state['image'] = frame
                    state['pending_dirty'] = merge_dirty_rects(state.get('pending_dirty', []) + [row], bounds)
        return None

    def _confirm_frame(self, state, bounds):
        """A capture taken just now, shared by lines finishing together."""
        try:
            now = time.monotonic()
            observed, frame = state.get('confirm_frame', (0, None))
            if frame is None or now - observed > .018:
                frame, protected = self._masked(self.capture.capture(bounds).copy(), bounds)
                if protected:
                    return None
                state['confirm_frame'] = (now, frame)
            return frame
        except OSError:
            return None

    def _confirm_watch_row(self, state, bounds, evidence):
        """Accept the exact OCR source, including a row that scrolled intact."""
        from .scene import _gray
        frame = Engine._confirm_frame(self, state, bounds)
        if frame is None:
            return None
        moved = Engine._find_watch_row(_gray(frame), evidence)
        return (moved, frame) if moved is not None else None

    @staticmethod
    def _find_watch_row(gray, evidence):
        import cv2
        import numpy as np
        rect, top, pixels = evidence
        height = pixels.shape[0]
        y = top
        # Adjacent pixels can be animated while the letters stay exactly put.
        offset = rect.y - top
        glyphs = pixels[offset:offset + rect.h, rect.x:rect.right]
        live_glyphs = gray[rect.y:rect.bottom, rect.x:rect.right]
        if glyphs.size and np.array_equal(live_glyphs, glyphs):
            return rect
        if not np.array_equal(gray[y:y + height], pixels):
            scores = cv2.matchTemplate(gray, pixels, cv2.TM_SQDIFF_NORMED)
            _, _, (_, y), _ = cv2.minMaxLoc(scores)
            if not np.array_equal(gray[y:y + height], pixels):
                return None
        return Rect(rect.x, rect.y + y - top, rect.w, rect.h)

    async def _scan_zone(self, index, bounds, hwnd, title, np, started, preview=None, core=None, multiple=None, outer=None):
        await self._scan_ocr_zone(index, bounds, hwnd, title, np, started,
            preview=preview, core=core, multiple=multiple, outer=outer)
        state = self.zone_states.get(index, {})
        if state.pop('widened', False):
            # A line reaches beyond this tile: read it whole at once.
            await self._scan_ocr_zone(index, state['reach'], hwnd, title, np, started,
                preview=preview, core=core, multiple=multiple, outer=outer)

    def translate_region(self, rect, title="", source_window=None):
        self._submit(self._manual_start(rect, title, source_window))

    def cancel_manual(self):
        self._submit(self._cancel_manual())

    async def _manual_start(self, rect, title, source_window=None):
        self.removed.emit('manual')
        await Engine._cancel_manual(self)
        self.manual = asyncio.create_task(self._manual_translate(rect, title, source_window))

    async def _cancel_manual(self):
        for key in list(self.anchors.items):
            if key.startswith('manual'):
                self.anchors.items.pop(key, None)
        if self.anchor_watcher:
            self.anchor_watcher.cancel()
            self.anchor_watcher = None
        # A Quick Capture is independent of Watch. In particular it must not
        # change Watch's context tuple, clear a zone tracker or cancel its jobs;
        # doing so made the newly translated manual overlay vanish on the next
        # Watch tick and needlessly reprocessed every selected area.
        if self.manual:
            self.manual.cancel()
            await asyncio.gather(self.manual, return_exceptions=True)

    async def _manual_translate(self, rect, title, source_window=None):
        try:
            if not source_window_current(source_window):
                self.manual_failed.emit('selection_changed', rect, source_window)
                return
            self.status.emit("reading")
            image, _ = self._masked(self.capture.capture(rect).copy(), rect)
            async with self.ocr_lock:
                blocks = await self._get_ocr().read(image, manual=True)
                ocr_lines = [line.rect for line in getattr(self.ocr, 'last_lines', [])]
                visible_lines = [Rect(rect.x + l.rect.x - 2, rect.y + l.rect.y - 2, l.rect.w + 4, l.rect.h + 4)
                                 for l in list(getattr(self.ocr, 'last_lines', [])) + list(getattr(self.ocr, 'last_values', []))]
            if not blocks:
                self.status.emit("no_text")
                self.manual_failed.emit("no_text", rect, source_window)
                return
            tracked_keys = set()
            for index, block in enumerate(blocks):
                box = block.rect
                key = 'manual' if index == 0 else f'manual:{index}'
                Engine._progress(self,key,Rect(rect.x+box.x,rect.y+box.y,box.w,box.h),25,'Detected',source_window)
            if self.settings.overlay.follow_content:
                for index, block in enumerate(blocks):
                    box = block.rect
                    key = 'manual' if index == 0 else f'manual:{index}'
                    placeholder = Translation(key, block.text, '', Rect(rect.x+box.x,rect.y+box.y,box.w,box.h),source_window=source_window)
                    self.anchors.add(placeholder, image, box, float('inf'), capture_bounds=rect)
                    if key in self.anchors.items:
                        tracked_keys.add(key)
                if self.anchors.items:
                    self.anchor_watcher = asyncio.create_task(self._anchor_loop())
            self.status.emit("translating")
            failures = []
            for index, block in enumerate(blocks):
                source = block.text[:6000]
                started = time.monotonic()
                key = 'manual' if index == 0 else f'manual:{index}'
                box = block.rect
                physical = Rect(rect.x+box.x,rect.y+box.y,box.w,box.h)
                try:
                    arabic, cached = await Engine._translate_progress(self,mark(source, block.icons),key,physical,source_window)
                except TranslationError as exc:
                    self._report(exc)
                    failures.append(exc.code)
                    Engine._progress(self,key,physical,50,'Unavailable',source_window)
                    continue
                if not source_window_current(source_window):
                    return
                self.store.record(source, plain(arabic), title)
                box = block.rect
                physical = Rect(rect.x + box.x, rect.y + box.y, box.w, box.h)
                key = 'manual' if index == 0 else f'manual:{index}'
                if key in tracked_keys:
                    anchor = self.anchors.items.get(key)
                    if anchor is None:
                        # The tracker lost the text while translation ran. Only
                        # drop the result if the pixels truly changed; otherwise
                        # (tracker false alarm) show it where it was selected.
                        if not self._source_unchanged(rect, image, box):
                            self.manual_failed.emit('selection_changed', rect, source_window)
                            continue
                        # Still on screen: keep tracking it so it leaves with its text.
                        tracked = Translation(key, block.text, '', physical, source_window=source_window)
                        self.anchors.add(tracked, image, box, float('inf'), capture_bounds=rect)
                    else:
                        physical = anchor.rect
                result = Translation(key, source, arabic, physical, title, cached, round((time.monotonic() - started) * 1000),
                    icons=block.icons)
                result.source_window = source_window
                from .scene import first_line_height
                heights = sorted(first_line_height(b) for b in blocks)
                result.line_height = heights[min(len(heights) - 1, (len(heights) * 3) // 4)]
                result.line_pitch = neighboring_line_pitch(box, ocr_lines)
                result.avoid_regions = [r for r in visible_lines if r.overlap(physical) < .1]
                if self.settings.overlay.match_game:
                    from .appearance import sample_cell_style
                    result.style_hint = sample_cell_style(image, block)
                self.translated.emit(result)
            self.status.emit("ready")
            if len(failures) == len(blocks):
                self.manual_failed.emit(failures[0],rect,source_window)
            if self.anchors.items and (self.anchor_watcher is None or self.anchor_watcher.done()):
                self.anchor_watcher = asyncio.create_task(self._anchor_loop())
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._report(exc)

            code = exc.code if isinstance(exc, TranslationError) else ("ocr_language" if str(exc) == "ocr_language" else "capture_failed")
            self.manual_failed.emit(code, rect, source_window)

    def _source_unchanged(self, rect, image, box):
        """True when the selected text is still pixel-identical on screen."""
        try:
            import cv2
            now = self.capture.capture(rect).copy()
            def gray(img):
                crop = img[max(0, box.y):box.bottom, max(0, box.x):box.right]
                return cv2.cvtColor(crop, cv2.COLOR_BGRA2GRAY if crop.shape[2] == 4 else cv2.COLOR_BGR2GRAY)
            return bool(VisualAnchors.identical(gray(now), gray(image)))
        except Exception:
            return False

    def hide(self):
        self._submit(self._hide())

    def invalidate_source(self):
        self._submit(self._invalidate_source())

    async def _invalidate_source(self):
        await self._hide()
        self.tracker.clear()
        Engine._forget_zones(self)
        self.context = None

    async def _hide(self):
        self.anchors.clear()
        if self.anchor_watcher:
            self.anchor_watcher.cancel()
        self.generation += 1
        self._cancel_jobs()
        if self.manual:
            self.manual.cancel()
        self.cleared.emit()

    def forget_anchor(self, key):
        async def forget():
            self.anchors.items.pop(key, None)
        self._submit(forget())

    def _follow_sources(self, image, bounds, namespace='', tracker=None, keys=None):
        tracker = tracker or self.tracker
        if keys is None:
            keys = {key for key in self.anchors.items if key.startswith('watch-' + namespace)}
        moved, lost = self.anchors.update(image, bounds, keys=keys)
        shifted = set()
        for key, old, new in moved:
            self.source_moved.emit(key, new)
            if key.startswith('watch-'):
                group = key[6:].split(':')[0]
                if namespace and group.startswith(namespace):
                    group = group[len(namespace):]
                region = tracker.regions.get(group)
                if region and group not in shifted:
                    r = region.rect
                    region.rect = Rect(r.x + new.x - old.x, r.y + new.y - old.y, r.w, r.h)
                    shifted.add(group)
        for key in lost:
            if not key.startswith('watch-'):
                self.source_lost.emit(key)
            # A hover/click can change the pixels under a Watch anchor without
            # changing its English. The region's OCR/tracker decides whether to
            # replace or retire that overlay; never remove it on pixels alone.
        return [key for key in lost if key.startswith('watch-')]

    async def _follow_manual_sources(self, image, bounds, protected=(), cut=()):
        """Confirm a missing Quick source with OCR before removing its Arabic.

        Cursor hover, focus and pressed-button colours can all change pixels
        without changing a word. Only suspicious patches enter this OCR path;
        unchanged captures and successfully followed scrolling use no OCR.
        """
        from .text import normalize
        # (What an edge cuts was just checked by the part of it that shows.)
        keys = {key for key in self.anchors.items if key.startswith('manual') and key not in cut}
        originals = {key: self.anchors.items[key] for key in keys}
        moved, lost = self.anchors.update(image, bounds, keys=keys)
        for key, _, rect in moved:
            self.source_moved.emit(key, rect)
        for key in lost:
            anchor = originals[key]
            relative = Rect(anchor.rect.x - bounds.x, anchor.rect.y - bounds.y,
                anchor.rect.w, anchor.rect.h)
            covered = sum(relative.intersect(p).w * relative.intersect(p).h for p in protected)
            if covered >= relative.w * relative.h * .5:
                # Beneath our own capture-visible overlay: unknown, not gone.
                self.anchors.items[key] = anchor
                continue
            probe = Rect(relative.x - 12, relative.y - 12,
                relative.w + 24, relative.h + 24).intersect(
                    Rect(0, 0, image.shape[1], image.shape[0]))
            same_text = False
            if anchor.source_text and probe.w >= 12 and probe.h >= 8:
                try:
                    async with self.ocr_lock:
                        blocks = await self._get_ocr().read(
                            image[probe.y:probe.bottom, probe.x:probe.right], manual=True)
                    same_text = same_words(anchor.source_text, blocks)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # A transient OCR failure is not proof that text vanished.
                    same_text = True
            if same_text:
                result = Translation(key, anchor.source_text, '', anchor.rect,
                    source_window=anchor.source_window)
                self.anchors.add(result, image, relative, float('inf'), capture_bounds=bounds)
            else:
                self.source_lost.emit(key)

    async def _anchor_loop(self):
        previous = watched = follower = None
        checked = slid = failing = looked = float('-inf')
        changes = getattr(self, 'changes', None)
        try:
            if changes:
                changes.start()  # Nothing is captured while Windows reports no change.
            while any(key.startswith('manual') for key in self.anchors.items):
                now = time.monotonic()
                await asyncio.sleep(.01 if now - slid < .25 else .045)
                if not self.settings.overlay.follow_content:
                    for key in list(self.anchors.items):
                        if key.startswith('manual'):
                            self.anchors.items.pop(key, None)
                    break
                anchor = next((item for key, item in self.anchors.items.items()
                    if key.startswith('manual')), None)
                if anchor is None:
                    break
                if not source_window_current(anchor.source_window):
                    for key in list(self.anchors.items):
                        if key.startswith('manual'):
                            self.source_lost.emit(key)
                            self.anchors.items.pop(key, None)
                    break
                bounds = anchor.source_window[2] if anchor.source_window else anchor.capture_bounds
                if bounds is None:
                    key = next(key for key, item in self.anchors.items.items() if item is anchor)
                    self.anchors.items.pop(key, None)
                    self.source_lost.emit(key)
                    break
                import numpy as np
                now = time.monotonic()
                if follower is None or follower.bounds != bounds:
                    follower, watched = QuickFollower(self, bounds), None
                try:
                    # Only the texts themselves are looked at often.
                    rects = [item.rect for item in follower.anchors().values()]
                    around = rects[0]
                    for rect in rects:
                        around = around.union(rect)
                    around = around.intersect(bounds)
                    still = watched is not None and watched[0] == around
                    if not (still and changes and changes.quiet(around, looked)):
                        looked = now
                        small = self.capture.capture(around).copy() if around.w > 0 and around.h > 0 else None
                        still = (still and small is not None
                                 and watched[1].shape == small.shape and np.array_equal(watched[1], small))
                    if not still or follower.last is None:
                        image, protected = self._masked(self.capture.capture(bounds).copy(), bounds)
                        missing = None
                        if not protected:  # (Our own overlays in the picture: rows cannot be compared.)
                            missing = follower.look(image)
                        watched = (around, small) if small is not None and missing is None else None
                        if missing is not None:
                            slid = now
                            previous = None  # Whatever else changed is checked once it stops.
                            continue
                    if now - checked < max(.25, self.settings.scan_ms / 1000) or now - slid < .1:
                        continue
                    checked = now
                    preview, _ = self._masked(self.preview_capture.capture(bounds).copy(), bounds)
                    if previous is None or previous.shape != preview.shape or np.count_nonzero(
                            different(preview, previous, 12)) >= 3:
                        previous = preview.copy()
                        image, protected = self._masked(self.capture.capture(bounds).copy(), bounds)
                        await self._follow_manual_sources(image, bounds, protected, follower.cut)
                        watched = None
                    failing = float('-inf')
                except OSError:
                    # The lock screen or a display change interrupts captures for a moment.
                    if failing == float('-inf'):
                        failing = now
                    if now - failing > 5:
                        raise
                    follower = previous = None
                    await asyncio.sleep(.25)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception('Quick source tracking failed')
            # A failed tracker must not leave stale translations pasted on top.
            for key in list(self.anchors.items):
                if key.startswith('manual'):
                    self.source_lost.emit(key)
                    self.anchors.items.pop(key, None)
        finally:
            if changes and not self.watch:
                changes.stop()

    def test_provider(self, text=None):
        self._submit(self._test(text))

    async def _test(self, text=None):
        try:
            result = (await self.translator.translate(text))[0] if text else await self.provider.translate(
                "عليك العثور على المفتاح قبل غروب الشمس." if source_of(self.settings) == 'ar' else "You need to find the key before sunset.")
            self.tested.emit(True, result)
        except Exception as exc:
            code = exc.code if isinstance(exc, TranslationError) else "translation_failed"
            self.tested.emit(False, code)

    def _report(self, exc):
        code = exc.code if isinstance(exc, TranslationError) else ("ocr_language" if str(exc) == "ocr_language" else "capture_failed")
        # Log types/codes only: never API bodies, credentials, URLs, or screen text.
        log.warning("Processing failure: %s (%s)", code, type(exc).__name__)
        self.status.emit(code)

    def close(self):
        async def shutdown():
            await self._set_watch(False)
            if self.manual:
                self.manual.cancel()
                await asyncio.gather(self.manual, return_exceptions=True)
            pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            await self.provider.close()
        try:
            self._submit(shutdown()).result(timeout=5)
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join(5)
