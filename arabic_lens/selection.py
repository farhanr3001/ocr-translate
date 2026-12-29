from PySide6.QtCore import Qt, QFileInfo, QRect, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QCursor
from PySide6.QtWidgets import QWidget, QApplication, QComboBox, QFileIconProvider
from .app_scope import app_key, choosable_apps, clean_app
from .design import STYLE
from .languages import source_of
from .models import Rect
from .overlay import logical_to_physical, physical_to_logical
from .windows import exclude_capture


class AppChoice(QComboBox):
    """All apps, or the one app the drawn areas are for."""
    picked = Signal(object)

    def __init__(self, parent, localization):
        super().__init__(parent)
        self.setStyleSheet(STYLE + 'QComboBox { background: #f4faf2; font-size: 13px; padding: 5px 10px; }'
                           'QComboBox QAbstractItemView::item { min-height: 28px; }')
        self.setLayoutDirection(Qt.RightToLeft if localization.settings.language == 'ar' else Qt.LeftToRight)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)  # Enter and Esc stay with the capture screen.
        self.setMaxVisibleItems(12)
        self.setToolTip(localization.t('Translate these areas only while the chosen app is showing in them.'))
        self.view().setTextElideMode(Qt.ElideRight)
        self.everything = localization.t('All apps')
        self.icons_ready = False
        self.activated.connect(lambda index: self.picked.emit(self.itemData(index) or {}))
        self.offer([], {})

    def offer(self, apps, chosen):
        self.clear()
        self.addItem(self.everything, {})
        for app in apps:
            self.addItem(app['name'], app)
        self.icons_ready = False
        self.choose(chosen)

    def choose(self, app):
        key = app_key(app['path']) if app else ''
        self.setCurrentIndex(next((i for i in range(1, self.count())
            if key and app_key(self.itemData(i)['path']) == key), 0))

    def showPopup(self):
        if not self.icons_ready:
            self.icons_ready, provider = True, QFileIconProvider()
            for index in range(1, self.count()):
                self.setItemIcon(index, provider.icon(QFileInfo(self.itemData(index)['path'])))
        self.view().setMinimumWidth(max(self.width(), min(340, self.view().sizeHintForColumn(0) + 30)))
        super().showPopup()

    def wheelEvent(self, event):
        event.accept()  # Never changes the app unseen.


class SelectionWindow(QWidget):
    selected = Signal(object)
    cancelled = Signal()
    finished = Signal()
    area_removed = Signal(int)

    def __init__(self, screen, localization):
        super().__init__()
        self.screen, self.localization = screen, localization
        self.anchor = self.current = None
        self.multi = False
        self.areas = []
        self.setup_label = ''
        self.apps = AppChoice(self, localization)
        self.apps.hide()
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        exclude_capture(self)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            point = event.position().toPoint()
            if self.multi and self.done_rect().contains(point):
                self.finished.emit(); return
            if self.multi and self.cancel_rect().contains(point):
                self.cancelled.emit(); return
            if self.multi and self.bar_rect().contains(point):
                return  # Just beside a button.
            index = self.area_at_remove_button(point) if self.multi else None
            if index is not None:
                self.area_removed.emit(index)
                self.update_cursor(point)
                return
            self.anchor = self.current = point
            self.grabMouse()
            self.update()
        elif event.button() == Qt.RightButton:
            self.cancelled.emit()

    def mouseMoveEvent(self, event):
        if self.anchor is not None:
            self.current = event.position().toPoint()
            self.update()
        elif self.multi:
            self.update_cursor(event.position().toPoint())

    def update_cursor(self, point):
        over_controls = (self.done_rect().contains(point) or self.cancel_rect().contains(point)
                         or self.area_at_remove_button(point) is not None)
        self.setCursor(Qt.PointingHandCursor if over_controls else Qt.CrossCursor)

    def showEvent(self, event):
        super().showEvent(event)
        if self.multi:
            self.apps.setGeometry(self.apps_rect())
            self.apps.show()
            self.update_cursor(self.mapFromGlobal(QCursor.pos()))

    def mouseReleaseEvent(self, event):
        if self.anchor is None or event.button() != Qt.LeftButton:
            return
        self.releaseMouse()
        selection = QRect(self.anchor, event.position().toPoint()).normalized().intersected(self.rect())
        self.anchor = self.current = None
        self.update()
        if selection.width() < 8 or selection.height() < 8:
            if not self.multi:
                self.cancelled.emit()
            return
        global_pos = self.mapToGlobal(selection.topLeft())
        self.selected.emit(logical_to_physical(self.screen, Rect(global_pos.x(), global_pos.y(), selection.width(), selection.height())))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.cancelled.emit()
        elif self.multi and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.finished.emit()

    def bar_rect(self):
        return QRect(self.width() // 2 - 154, 9, 308, 52)

    def apps_rect(self):
        bar = self.bar_rect()
        return QRect(bar.x() + 10, bar.y() + 9, 196, 34)

    def done_rect(self):
        return QRect(self.bar_rect().x() + 216, 17, 36, 36)

    def cancel_rect(self):
        return QRect(self.bar_rect().x() + 260, 17, 36, 36)

    def local_areas(self):
        for index, area in enumerate(self.areas):
            screen, logical = physical_to_logical(area)
            if screen is self.screen:
                yield index, QRect(logical.x - self.x(), logical.y - self.y(), logical.w, logical.h)

    def remove_rect(self, box):
        size = 24
        x = max(0, min(box.right() - size + 1, self.width() - size))
        y = max(0, min(box.top(), self.height() - size))
        button = QRect(x, y, size, size)
        if button.intersects(self.bar_rect()):
            button.moveTop(self.bar_rect().bottom() + 5)
        return button

    def area_at_remove_button(self, point):
        for index, box in reversed(list(self.local_areas())):
            if self.remove_rect(box).contains(point):
                return index
        return None

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(6, 12, 19, 92))
        if self.multi:
            areas = list(self.local_areas())
            for index, box in areas:
                p.setCompositionMode(QPainter.CompositionMode_Clear)
                p.fillRect(box, Qt.transparent)
                p.setCompositionMode(QPainter.CompositionMode_SourceOver)
                p.setPen(QPen(QColor('#9cedb5'), 2))
                p.drawRoundedRect(box, 5, 5)
                p.setBrush(QColor('#246447'))
                p.drawRoundedRect(QRect(box.x(), box.y(), 28, 25), 5, 5)
                p.setPen(QColor('white'))
                p.drawText(QRect(box.x(), box.y(), 28, 25), Qt.AlignCenter, str(index + 1))
                p.setBrush(Qt.NoBrush)
        if self.anchor is not None:
            r = QRect(self.anchor, self.current).normalized()
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillRect(r, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#6ce5c5"), 1.5))
            p.drawRect(r)
        p.setPen(QColor("#eef8f5"))
        p.setFont(QFont("Segoe UI", 12))
        if self.multi:
            p.setRenderHint(QPainter.Antialiasing)
            for _, area in areas:
                rect = self.remove_rect(area)
                p.setBrush(QColor('#814945'))
                p.setPen(QPen(QColor('#f2e2df'), 1))
                p.drawEllipse(rect.adjusted(1, 1, -1, -1))
                p.setPen(QColor('white'))
                p.drawText(rect, Qt.AlignCenter, '×')
            p.setPen(QPen(QColor('#91a99a'), 1))
            p.setBrush(QColor(232, 243, 231, 235))
            p.drawRoundedRect(self.bar_rect(), 15, 15)
            for rect, symbol, color in ((self.done_rect(), '✓', '#317e59'), (self.cancel_rect(), '×', '#a54d48')):
                p.setBrush(QColor(color)); p.setPen(Qt.NoPen); p.drawEllipse(rect)
                p.setPen(QColor('white')); p.setFont(QFont('Segoe UI', 20, QFont.Bold))
                p.drawText(rect, Qt.AlignCenter, symbol)
        else:
            p.drawText(QRect(0, 36, self.width(), 40), Qt.AlignCenter, self.localization.t(
                "Drag around Arabic text · Esc to cancel" if source_of(self.localization.settings) == 'ar'
                else "Drag around English text · Esc to cancel"))


class SelectionManager:
    def __init__(self, localization, callback, before_finish=None, on_cancel=None):
        self.localization, self.callback = localization, callback
        self.before_finish = before_finish
        self.on_cancel = on_cancel
        self.windows = []
        self.mode = 'single'
        self.areas = []
        self.only_app = {}
        self.multi_finished = None
        self.multi_cancelled = None

    def begin(self):
        if self.windows:
            self.cancel()
            return
        apps = []
        if self.mode == 'multi':
            apps = choosable_apps()
            chosen = self.only_app
            if chosen and not any(app_key(app['path']) == app_key(chosen['path']) for app in apps):
                apps.insert(0, chosen)  # Not open now, still the choice.
        for screen in QApplication.screens():
            window = SelectionWindow(screen, self.localization)
            window.multi = self.mode == 'multi'
            window.areas = self.areas
            window.setup_label = getattr(self, 'setup_label', '')
            window.apps.offer(apps, self.only_app)
            window.apps.picked.connect(self.choose_app)
            window.selected.connect(self.add_area if window.multi else self.finish)
            window.cancelled.connect(self.cancel)
            window.finished.connect(self.finish_multi)
            window.area_removed.connect(self.remove_area)
            self.windows.append(window)
            window.show()
        if self.windows:
            from PySide6.QtGui import QCursor
            focused = next((w for w in self.windows if w.geometry().contains(QCursor.pos())), self.windows[0])
            focused.activateWindow()
            focused.setFocus()

    def cancel(self, cancelled=True):
        for window in self.windows:
            window.releaseMouse()
            window.hide()
            window.close()
            window.deleteLater()
        self.windows.clear()
        if cancelled:
            if self.mode == 'multi' and self.multi_cancelled:
                self.multi_cancelled()
            elif self.on_cancel:
                self.on_cancel()
        self.mode = 'single'

    def begin_multi(self, areas, on_finish, on_cancel, label='Watch area setup', only_app=None):
        if self.windows:
            return
        self.mode = 'multi'
        self.areas = list(areas)
        self.only_app = clean_app(only_app)
        self.multi_finished = on_finish
        self.multi_cancelled = on_cancel
        self.setup_label = label
        self.begin()

    def choose_app(self, app):
        self.only_app = app
        for window in self.windows:
            window.apps.choose(app)

    def add_area(self, area):
        if any(existing.overlap(area) > .8 for existing in self.areas):
            return
        if len(self.areas) >= 12:
            return
        self.areas.append(area)
        for window in self.windows:
            window.update()

    def remove_area(self, index):
        if 0 <= index < len(self.areas):
            del self.areas[index]
            for window in self.windows:
                window.update()

    def finish_multi(self):
        if not self.areas:
            return
        if self.before_finish:
            self.before_finish()
        result = self.areas.copy()
        callback = self.multi_finished
        self.cancel(False)
        callback(result)

    def finish(self, rect):
        if self.before_finish:
            self.before_finish()
        self.cancel(False)
        self.callback(rect)
