"""The contact sheet: a grid of everything the current download has saved."""

import math
import os
import random
import subprocess
from collections import OrderedDict
from dataclasses import dataclass

from PySide6.QtCore import (QAbstractListModel, QModelIndex, QObject, QPointF,
                            QRect, QRectF, QRunnable, QSize, Qt, QThreadPool,
                            Signal)
from PySide6.QtGui import (QColor, QFont, QImage, QImageReader, QPainter,
                           QPainterPath, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import QListView, QStyle, QStyledItemDelegate

from . import paths, theme

GAP = 3
CELL = 148          # preferred cell size; the real one fills the width exactly
THUMB = 320         # longest crop we decode to, sharp enough for 200% displays


@dataclass
class Saved:
    path: str
    video: bool
    seconds: float
    url: str


def ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


# --------------------------------------------------------------------------
# Thumbnails

class _Signals(QObject):
    ready = Signal(str, QImage)


class _Load(QRunnable):
    def __init__(self, item, tool, signals):
        super().__init__()
        self.item, self.tool, self.signals = item, tool, signals

    def run(self):
        try:
            image = self._frame() if self.item.video else self._photo()
        except (OSError, subprocess.SubprocessError):
            image = QImage()
        try:
            self.signals.ready.emit(self.item.path, image)
        except RuntimeError:
            pass  # the window closed while we were reading

    def _photo(self):
        reader = QImageReader(self.item.path)
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid():
            reader.setScaledSize(size.scaled(
                THUMB, THUMB, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
        return _square(reader.read())

    def _frame(self):
        if not self.tool:
            return QImage()
        flags = subprocess.CREATE_NO_WINDOW if paths.WINDOWS else 0
        result = subprocess.run(
            [self.tool, "-v", "error", "-i", self.item.path, "-frames:v", "1",
             "-vf", f"scale={THUMB}:{THUMB}:force_original_aspect_ratio="
             "increase", "-f", "image2pipe", "-c:v", "mjpeg", "-"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=20,
            creationflags=flags)
        return _square(QImage.fromData(result.stdout))


def _square(image):
    if image.isNull():
        return image
    side = min(image.width(), image.height())
    return image.copy((image.width() - side) // 2,
                      (image.height() - side) // 2, side, side)


class Thumbs(QObject):
    """Loads thumbnails when they are first painted, keeps the recent ones."""

    ready = Signal(str)
    KEEP = 900

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cache = OrderedDict()
        self._waiting = set()
        self._tool = ffmpeg()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(3)
        self._signals = _Signals()
        self._signals.ready.connect(self._store)

    def get(self, item):
        """A pixmap, None while loading, or a null pixmap if unreadable."""
        if item.path in self._cache:
            self._cache.move_to_end(item.path)
            return self._cache[item.path]
        if item.path not in self._waiting:
            self._waiting.add(item.path)
            # Last asked, first loaded: what's on screen matters most.
            self._pool.start(_Load(item, self._tool, self._signals),
                             len(self._waiting))
        return None

    def _store(self, path, image):
        self._waiting.discard(path)
        self._cache[path] = QPixmap.fromImage(image)
        while len(self._cache) > self.KEEP:
            self._cache.popitem(last=False)
        self.ready.emit(path)

    def stop(self):
        self._pool.clear()
        self._pool.waitForDone(3000)


# --------------------------------------------------------------------------
# Model, delegate and view

ITEM = Qt.ItemDataRole.UserRole


class SheetModel(QAbstractListModel):
    """Saved files, followed by one frame for the file being downloaded."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items = []
        self.rows = {}
        self.developing = None      # 0.0 to 1.0 while a file is coming in

    def rowCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return len(self.items) + (self.developing is not None)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        row = index.row()
        if not index.isValid() or row >= self.rowCount():
            return None
        item = self.items[row] if row < len(self.items) else None
        if role == ITEM:
            return item
        if item and role in (Qt.ItemDataRole.ToolTipRole,
                             Qt.ItemDataRole.AccessibleTextRole):
            return os.path.basename(item.path)
        return None

    def add(self, items):
        items = [i for i in items if i.path not in self.rows]
        if not items:
            return
        self.set_developing(None)
        first = len(self.items)
        self.beginInsertRows(QModelIndex(), first, first + len(items) - 1)
        for offset, item in enumerate(items):
            self.rows[item.path] = first + offset
        self.items += items
        self.endInsertRows()

    def set_developing(self, share):
        row = len(self.items)
        if share is None and self.developing is not None:
            self.beginRemoveRows(QModelIndex(), row, row)
            self.developing = None
            self.endRemoveRows()
        elif share is not None and self.developing is None:
            self.beginInsertRows(QModelIndex(), row, row)
            self.developing = share
            self.endInsertRows()
        elif share is not None:
            self.developing = share
            self.dataChanged.emit(self.index(row), self.index(row))

    def refresh(self, path):
        row = self.rows.get(path)
        if row is not None:
            self.dataChanged.emit(self.index(row), self.index(row))


class _Frames(QStyledItemDelegate):
    def __init__(self, view, thumbs):
        super().__init__(view)
        self.view, self.thumbs = view, thumbs

    def sizeHint(self, _option, _index):
        return self.view.gridSize()

    def paint(self, painter, option, index):
        rect = option.rect.adjusted(0, 0, -GAP, -GAP)
        item = index.data(ITEM)
        painter.save()
        if item is None:
            self._develop(painter, rect, index.model().developing or 0.0)
        else:
            self._photo(painter, rect, item)
            if option.state & QStyle.StateFlag.State_Selected:
                self._pencil(painter, rect, index.row())
        painter.restore()

    def _photo(self, painter, rect, item):
        pixmap = self.thumbs.get(item)
        if pixmap is None or pixmap.isNull():
            painter.fillRect(rect, theme.color("frame"))
            if pixmap is not None:
                painter.setPen(theme.color("slate"))
                kind = os.path.splitext(item.path)[1].lstrip(".") or "file"
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, kind)
        else:
            painter.setRenderHint(
                QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(rect, pixmap)
        if item.video:
            self._video_mark(painter, rect, item.seconds)

    @staticmethod
    def _video_mark(painter, rect, seconds):
        text = ""
        if seconds:
            whole = max(1, round(seconds))
            text = f"{whole // 60}:{whole % 60:02}"
        font = QFont(painter.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        width = 22 + (painter.fontMetrics().horizontalAdvance(text) + 5
                      if text else 0)
        tag = QRect(rect.right() - width + 1, rect.top(), width, 22)
        painter.fillRect(tag, QColor(12, 22, 27, 205))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("white"))
        x, y = tag.left() + 8, tag.center().y() + 0.5
        painter.drawPolygon(QPolygonF(
            [QPointF(x, y - 4.5), QPointF(x + 8, y), QPointF(x, y + 4.5)]))
        painter.setPen(QColor("white"))
        painter.drawText(tag.adjusted(20, 0, -6, 0),
                         Qt.AlignmentFlag.AlignVCenter
                         | Qt.AlignmentFlag.AlignRight, text)

    @staticmethod
    def _develop(painter, rect, share):
        """The incoming file: a blank frame that fills up from the bottom."""
        painter.fillRect(rect, theme.color("frame"))
        height = round(rect.height() * min(1.0, max(0.0, share)))
        painter.fillRect(QRect(rect.left(), rect.bottom() - height + 1,
                               rect.width(), height), theme.color("pencil"))

    @staticmethod
    def _pencil(painter, rect, row):
        """Circle the selected frame the way editors mark a contact sheet."""
        wobble = random.Random(row * 7919 + 13)
        inner = QRectF(rect).adjusted(7, 7, -7, -7)
        centre = inner.center()
        points = []
        for step in range(0, 27):
            angle = math.radians(-115 + step * 15.4)
            # A rounded square, drawn a little past where it began.
            c, s = math.cos(angle), math.sin(angle)
            reach = 1.0 / max(abs(c), abs(s)) ** 0.72
            drift = 1.0 - step * 0.0022 + wobble.uniform(-0.014, 0.014)
            points.append(QPointF(
                centre.x() + c * reach * drift * inner.width() / 2,
                centre.y() + s * reach * drift * inner.height() / 2))
        path = QPainterPath(points[0])
        for a, b in zip(points[1:], points[2:]):
            path.quadTo(a, (a + b) / 2)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(theme.color("pencil"), 5.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


class SheetView(QListView):
    def __init__(self, thumbs, parent=None):
        super().__init__(parent)
        self.setObjectName("sheet")
        self.setAccessibleName("Saved files")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        self.setSelectionMode(QListView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        bar = self.verticalScrollBar()
        bar.setSingleStep(30)
        bar.rangeChanged.connect(self._range_changed)
        self._range_changed(0, 0)
        self.setItemDelegate(_Frames(self, thumbs))
        self._thumbs = thumbs
        thumbs.ready.connect(self._thumb_ready)
        self._fit()

    def _range_changed(self, _low, high):
        """Hide the handle while there is nothing to scroll.

        The bar itself stays, so the grid never changes width midway.
        """
        bar = self.verticalScrollBar()
        if bar.property("idle") != (high == 0):
            bar.setProperty("idle", high == 0)
            bar.style().unpolish(bar)
            bar.style().polish(bar)

    def _thumb_ready(self, path):
        model = self.model()
        if model is not None:
            model.refresh(path)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        width = max(CELL, self.viewport().width())
        columns = max(2, round(width / CELL))
        size = QSize(*([(width - 1) // columns] * 2))
        if size != self.gridSize():
            self.setGridSize(size)

    def at_end(self):
        bar = self.verticalScrollBar()
        return bar.value() >= bar.maximum() - self.gridSize().height()
