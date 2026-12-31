"""Reusable custom widgets and background worker thread helpers."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QEvent, QObject, Qt, QThread, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent, QMouseEvent
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QAbstractSlider,
    QAbstractSpinBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QLabel,
    QScrollBar,
    QVBoxLayout,
    QWidget,
)


class NoWheelChangeFilter(QObject):
    """Global Qt event filter that blocks MouseWheel from changing dropdown/spinbox/slider values.

    Instead of modifying the hovered control's value, forwards the scroll event to
    the nearest enclosing scrollable area so page scrolling stays smooth and predictable.
    """

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if (
            event.type() == QEvent.Type.Wheel
            and isinstance(watched, (QComboBox, QAbstractSpinBox, QAbstractSlider))
            and not isinstance(watched, QScrollBar)
        ):
            # Allow scrolling inside an open combo dropdown popup list
            if isinstance(watched, QComboBox) and watched.view() and watched.view().isVisible():
                return False

            # Forward wheel scroll to nearest parent QAbstractScrollArea (QScrollArea, QTableWidget, etc.)
            parent = watched.parentWidget()
            while parent is not None:
                if isinstance(parent, QAbstractScrollArea):
                    bar = parent.verticalScrollBar()
                    if bar is not None and bar.isVisible():
                        delta = event.angleDelta().y()  # type: ignore[attr-defined]
                        if delta:
                            step = int(-delta / 120 * 48)
                            bar.setValue(bar.value() + step)
                    break
                parent = parent.parentWidget()
            event.ignore()
            return True
        return super().eventFilter(watched, event)


class WorkerThread(QThread):
    """Background worker QThread with progress, result, error, and cancellation support."""

    progress = Signal(float, str)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[..., Any], *args: Any, parent: QWidget | None = None, **kwargs: Any) -> None:
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            result = self._fn(
                *self._args,
                progress_cb=self._emit_progress,
                cancel_event=self.cancel_event,
                **self._kwargs,
            )
            self.finished_ok.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))

    def _emit_progress(self, pct: float, message: str) -> None:
        self.progress.emit(float(pct), str(message))


class SimpleWorkerThread(QThread):
    """Lightweight background QThread for functions without progress_cb/cancel_event."""

    status = Signal(str)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[..., Any], *args: Any, pass_status_cb: bool = False, parent: QWidget | None = None, **kwargs: Any) -> None:
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self._pass_status_cb = pass_status_cb

    def run(self) -> None:
        try:
            if self._pass_status_cb:
                result = self._fn(*self._args, status_cb=self.status.emit, **self._kwargs)
            else:
                result = self._fn(*self._args, **self._kwargs)
            self.finished_ok.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class Card(QFrame):
    """Styled dark surface container card."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")


class DropZone(QFrame):
    """Interactive drag-and-drop and click-to-browse file selection widget."""

    files_selected = Signal(list)

    def __init__(
        self,
        title: str = "Přetáhněte soubory sem nebo klikněte pro výběr",
        subtitle: str = "Podporuje obrázky, videa, audio i PDF",
        file_filter: str = "Všechny soubory (*.*)",
        allow_multiple: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(118)
        self._file_filter = file_filter
        self._allow_multiple = allow_multiple

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(6)
        layout.setContentsMargins(20, 18, 20, 18)

        self._icon_label = QLabel("📂")
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_label.setStyleSheet("font-size: 28px; background: transparent;")

        self._title_label = QLabel(title)
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_label.setStyleSheet("font-size: 14px; font-weight: 600; color: #F1F5F9; background: transparent;")

        self._subtitle_label = QLabel(subtitle)
        self._subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle_label.setStyleSheet("font-size: 12px; color: #94A3B8; background: transparent;")

        layout.addWidget(self._icon_label)
        layout.addWidget(self._title_label)
        layout.addWidget(self._subtitle_label)

    def set_labels(self, title: str, subtitle: str) -> None:
        self._title_label.setText(title)
        self._subtitle_label.setText(subtitle)

    def _set_dragging(self, active: bool) -> None:
        self.setProperty("dragging", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._set_dragging(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802
        self._set_dragging(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self._set_dragging(False)
        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile() and Path(url.toLocalFile()).is_file()
        ]
        if paths:
            if not self._allow_multiple:
                paths = [paths[0]]
            self.files_selected.emit(paths)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.browse_files()
        super().mousePressEvent(event)

    def browse_files(self) -> None:
        if self._allow_multiple:
            files, _ = QFileDialog.getOpenFileNames(self, "Vybrat soubory", "", self._file_filter)
        else:
            file_path, _ = QFileDialog.getOpenFileName(self, "Vybrat soubor", "", self._file_filter)
            files = [file_path] if file_path else []
        if files:
            self.files_selected.emit(files)
