"""Knihovna (Library) page: modern Windows-style dark file explorer for output files."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QCursor, QImage, QMovie, QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from zpevnik.config import AppConfig, get_app_data_dir
from zpevnik.utils.file_utils import (
    format_size,
    open_file_default_app,
    open_folder,
    open_in_file_explorer,
)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".tiff", ".tif", ".gif"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".flv", ".wmv", ".m4v"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus", ".wma"}
PDF_EXTENSIONS = {".pdf"}
OFFICE_EXTENSIONS = {".pptx", ".ppt", ".docx", ".doc", ".xlsx", ".xls"}
DOCUMENT_EXTENSIONS = PDF_EXTENSIONS | OFFICE_EXTENSIONS | {".txt", ".md", ".csv", ".cho", ".pro", ".chordpro"}

KIND_LABELS: dict[str, str] = {
    "document": "Dokument / PDF",
    "image": "Obrázek / GIF",
    "audio": "Audio",
    "video": "Video",
    "other": "Soubor",
}

KIND_ICONS: dict[str, str] = {
    "document": "📄",
    "image": "🖼️",
    "audio": "🎵",
    "video": "🎬",
    "other": "📦",
}


@dataclass
class LibraryEntry:
    """Metadata for a single file in the user's output folder."""

    path: Path
    name: str
    ext: str
    kind: str       # "document", "image", "audio", "video", "other"
    size: int
    mtime: float


def classify_library_kind(path: Path) -> str:
    """Classify a file into a library group."""
    ext = path.suffix.lower()
    if ext in DOCUMENT_EXTENSIONS:
        return "document"
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in AUDIO_EXTENSIONS:
        return "audio"
    if ext in VIDEO_EXTENSIONS:
        return "video"
    return "other"


def scan_library_folder(folder: Path) -> list[LibraryEntry]:
    """Scan the output directory and return all visible files."""
    if not folder.exists():
        return []
    entries: list[LibraryEntry] = []
    try:
        for item in folder.iterdir():
            if not item.is_file() or item.name.startswith("."):
                continue
            try:
                st = item.stat()
            except OSError:
                continue
            entries.append(
                LibraryEntry(
                    path=item,
                    name=item.name,
                    ext=item.suffix.lstrip(".").upper() or "FILE",
                    kind=classify_library_kind(item),
                    size=st.st_size,
                    mtime=st.st_mtime,
                )
            )
    except OSError:
        return []
    return entries


def filter_and_sort_entries(
    entries: list[LibraryEntry],
    kind_filter: str = "all",
    sort_key: str = "newest",
    search_text: str = "",
) -> list[LibraryEntry]:
    """Filter and sort library entries according to user controls."""
    filtered = entries
    if kind_filter and kind_filter != "all":
        filtered = [e for e in filtered if e.kind == kind_filter]

    q = search_text.strip().lower()
    if q:
        filtered = [e for e in filtered if q in e.name.lower()]

    if sort_key == "newest":
        return sorted(filtered, key=lambda e: e.mtime, reverse=True)
    if sort_key == "oldest":
        return sorted(filtered, key=lambda e: e.mtime)
    if sort_key == "largest":
        return sorted(filtered, key=lambda e: e.size, reverse=True)
    if sort_key == "smallest":
        return sorted(filtered, key=lambda e: e.size)
    if sort_key == "name":
        return sorted(filtered, key=lambda e: e.name.lower())
    return list(filtered)


def _thumb_cache_dir() -> Path:
    cache = get_app_data_dir() / "thumb_cache"
    cache.mkdir(parents=True, exist_ok=True)
    return cache


def _thumb_cache_file(entry: LibraryEntry) -> Path:
    key = hashlib.md5(f"{entry.path}|{entry.mtime}|{entry.size}".encode("utf-8")).hexdigest()
    return _thumb_cache_dir() / f"{key}.jpg"


class ThumbnailWorker(QThread):
    """Generates and caches image thumbnails off the main UI thread."""

    thumb_ready = Signal(str, QImage)  # (str(path), QImage)

    def __init__(
        self,
        entries: list[LibraryEntry],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._entries = [e for e in entries if e.kind == "image"]
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        for entry in self._entries:
            if self._stop:
                return
            img = self._load_or_create_thumb(entry)
            if img is not None and not img.isNull() and not self._stop:
                self.thumb_ready.emit(str(entry.path), img)

    def _load_or_create_thumb(self, entry: LibraryEntry) -> QImage | None:
        cache_file = _thumb_cache_file(entry)
        if cache_file.is_file():
            cached = QImage(str(cache_file))
            if not cached.isNull():
                return cached

        if entry.kind == "image":
            img = QImage(str(entry.path))
            if img.isNull():
                return None
            scaled = img.scaled(
                320,
                200,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            try:
                scaled.save(str(cache_file), "JPEG", 85)
            except Exception:
                pass
            return scaled

        return None


class HoverPreviewPopup(QFrame):
    """Lightweight floating preview shown smoothly when hovering a Library thumbnail card."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet(
            "QFrame { background-color: #161B28; border: 1px solid #6366F1; border-radius: 12px; }"
            "QLabel { background: transparent; color: #E2E8F0; }"
        )
        self._movie: QMovie | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        self.media_lbl = QLabel()
        self.media_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.media_lbl.setStyleSheet("background-color: #0F1117; border-radius: 8px;")
        self.media_lbl.setFixedSize(280, 175)

        self.title_lbl = QLabel()
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setMaximumWidth(280)
        self.title_lbl.setStyleSheet("font-weight: 600; font-size: 12.5px; color: #F8FAFC;")

        self.meta_lbl = QLabel()
        self.meta_lbl.setWordWrap(True)
        self.meta_lbl.setMaximumWidth(280)
        self.meta_lbl.setStyleSheet("font-size: 11.5px; color: #94A3B8;")

        layout.addWidget(self.media_lbl)
        layout.addWidget(self.title_lbl)
        layout.addWidget(self.meta_lbl)

    def show_preview(
        self,
        entry: LibraryEntry,
        thumb_pixmap: QPixmap | None,
        extra_meta: str,
        global_pos: QPoint,
    ) -> None:
        self._stop_movie()
        self.title_lbl.setText(entry.name)

        date_str = datetime.fromtimestamp(entry.mtime).strftime("%d.%m.%Y %H:%M")
        meta_parts = [f"{KIND_LABELS.get(entry.kind, 'Soubor')} ({entry.ext})", format_size(entry.size), date_str]
        if extra_meta:
            meta_parts.insert(1, extra_meta)
        self.meta_lbl.setText(" • ".join(meta_parts))

        if entry.ext == "GIF" and entry.path.is_file():
            movie = QMovie(str(entry.path))
            if movie.isValid():
                movie.setScaledSize(QSize(280, 175))
                self._movie = movie
                self.media_lbl.setVisible(True)
                self.media_lbl.setMovie(movie)
                movie.start()
            else:
                self._set_static_preview(entry, thumb_pixmap)
        elif entry.kind == "image":
            self._set_static_preview(entry, thumb_pixmap)
        else:
            self.media_lbl.setVisible(False)

        self.adjustSize()
        x = global_pos.x() + 18
        y = global_pos.y() + 18
        screen = self.screen()
        if screen:
            geo = screen.availableGeometry()
            if x + self.width() > geo.right():
                x = max(geo.left(), global_pos.x() - self.width() - 16)
            if y + self.height() > geo.bottom():
                y = max(geo.top(), global_pos.y() - self.height() - 16)
        self.move(x, y)
        self.show()

    def _set_static_preview(self, entry: LibraryEntry, thumb_pixmap: QPixmap | None) -> None:
        pix: QPixmap | None = None
        if entry.kind == "image" and entry.path.is_file():
            full = QPixmap(str(entry.path))
            if not full.isNull():
                pix = full
        if pix is None:
            pix = thumb_pixmap
        if pix and not pix.isNull():
            self.media_lbl.setVisible(True)
            self.media_lbl.setPixmap(
                pix.scaled(
                    self.media_lbl.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            self.media_lbl.setVisible(False)

    def _stop_movie(self) -> None:
        if self._movie is not None:
            self._movie.stop()
            self.media_lbl.setMovie(None)
            self._movie = None

    def hide_preview(self) -> None:
        self._stop_movie()
        self.hide()


class LibraryCard(QFrame):
    """Rounded thumbnail card representing one output file in Grid view."""

    clicked = Signal(object)            # LibraryEntry
    delete_requested = Signal(object)   # LibraryEntry
    context_requested = Signal(object, QPoint)
    hover_entered = Signal(object, object)  # (LibraryEntry, LibraryCard)
    hover_left = Signal()

    def __init__(self, entry: LibraryEntry, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.entry = entry
        self._pixmap: QPixmap | None = None
        self.setObjectName("LibraryCard")
        self.setFixedSize(192, 178)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 9, 9, 9)
        layout.setSpacing(6)

        # Thumbnail / Icon area
        self.thumb_lbl = QLabel(KIND_ICONS.get(entry.kind, "📦"))
        self.thumb_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_lbl.setFixedSize(174, 108)
        self.thumb_lbl.setStyleSheet(
            "background-color: #10141F; border-radius: 8px; font-size: 36px;"
        )

        # Format + size badge row
        info_row = QHBoxLayout()
        info_row.setContentsMargins(0, 0, 0, 0)
        info_row.setSpacing(6)

        badge = QLabel(entry.ext)
        badge.setStyleSheet(
            "background-color: #232C44; color: #A5B4FC; border-radius: 5px; "
            "padding: 1px 6px; font-size: 10px; font-weight: 700;"
        )
        size_lbl = QLabel(format_size(entry.size))
        size_lbl.setStyleSheet("font-size: 11px; color: #94A3B8; background: transparent;")
        info_row.addWidget(badge)
        info_row.addStretch()
        info_row.addWidget(size_lbl)

        # Elided file name
        display_name = entry.name if len(entry.name) <= 24 else entry.name[:21] + "…"
        self.name_lbl = QLabel(display_name)
        self.name_lbl.setToolTip(entry.name)
        self.name_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #F1F5F9; background: transparent;")

        layout.addWidget(self.thumb_lbl)
        layout.addWidget(self.name_lbl)
        layout.addLayout(info_row)

        # Floating red trash-can icon in top-right corner (shown only on hover)
        self.btn_delete = QPushButton("🗑️", self)
        self.btn_delete.setFixedSize(28, 28)
        self.btn_delete.move(self.width() - 36, 10)
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.setToolTip("Smazat soubor")
        self.btn_delete.setStyleSheet(
            "QPushButton { background-color: rgba(220, 38, 38, 225); color: #FFFFFF; "
            "border: 1px solid #F87171; border-radius: 7px; padding: 0px; font-size: 13px; }"
            "QPushButton:hover { background-color: #EF4444; }"
        )
        self.btn_delete.setVisible(False)
        self.btn_delete.raise_()
        self.btn_delete.clicked.connect(self._on_delete_clicked)

    def _on_delete_clicked(self) -> None:
        self.hover_left.emit()
        self.delete_requested.emit(self.entry)

    def set_thumbnail(self, img: QImage) -> None:
        pix = QPixmap.fromImage(img)
        if pix.isNull():
            return
        self._pixmap = pix
        scaled = pix.scaled(
            self.thumb_lbl.size(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = max(0, (scaled.width() - self.thumb_lbl.width()) // 2)
        y = max(0, (scaled.height() - self.thumb_lbl.height()) // 2)
        cropped = scaled.copy(x, y, self.thumb_lbl.width(), self.thumb_lbl.height())
        self.thumb_lbl.setText("")
        self.thumb_lbl.setPixmap(cropped)

    @property
    def cached_pixmap(self) -> QPixmap | None:
        return self._pixmap

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        self.btn_delete.setVisible(True)
        self.btn_delete.raise_()
        self.hover_entered.emit(self.entry, self)
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self.btn_delete.setVisible(False)
        self.hover_left.emit()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.hover_left.emit()
            self.clicked.emit(self.entry)
        elif event.button() == Qt.MouseButton.RightButton:
            self.hover_left.emit()
            self.context_requested.emit(self.entry, event.globalPosition().toPoint())
        super().mousePressEvent(event)


class LibraryPage(QWidget):
    """Modern dark-mode Library / File Explorer for the output directory."""

    output_dir_changed = Signal(str)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._all_entries: list[LibraryEntry] = []
        self._visible_entries: list[LibraryEntry] = []
        self._view_mode = "grid"  # "grid" or "list"
        self._cards_by_path: dict[str, LibraryCard] = {}
        self._thumb_worker: ThumbnailWorker | None = None

        self._hover_entry: LibraryEntry | None = None
        self._hover_card: LibraryCard | None = None
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(320)
        self._hover_timer.timeout.connect(self._show_hover_preview)
        self._preview_popup = HoverPreviewPopup(self)

        self._setup_ui()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.setSpacing(14)

        # Header row
        header_row = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Knihovna")
        title.setObjectName("PageTitle")
        self.subtitle_lbl = QLabel(f"Složka výstupů: {self.config.output_dir}")
        self.subtitle_lbl.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(self.subtitle_lbl)

        self.btn_refresh = QPushButton("🔄 Obnovit")
        self.btn_refresh.clicked.connect(self.refresh)

        self.btn_change_folder = QPushButton("📂 Změnit složku")
        self.btn_change_folder.setToolTip("Vybrat vlastní složku, kam se ukládají všechny výstupy z aplikace")
        self.btn_change_folder.clicked.connect(self._change_output_folder)

        self.btn_open_folder = QPushButton("📁 Otevřít ve Windows")
        self.btn_open_folder.clicked.connect(lambda: open_folder(self.config.output_path))

        header_row.addLayout(title_col, 1)
        header_row.addWidget(self.btn_refresh)
        header_row.addWidget(self.btn_change_folder)
        header_row.addWidget(self.btn_open_folder)
        root.addLayout(header_row)

        # Toolbar card: View toggle, Type filter, Sort, Search
        bar_card = QFrame()
        bar_card.setObjectName("Card")
        bar_layout = QHBoxLayout(bar_card)
        bar_layout.setContentsMargins(12, 10, 12, 10)
        bar_layout.setSpacing(10)

        self.btn_grid = QPushButton("⊞ Miniatury")
        self.btn_grid.setObjectName("SegmentButton")
        self.btn_grid.clicked.connect(lambda: self._set_view_mode("grid"))

        self.btn_list = QPushButton("☰ Seznam")
        self.btn_list.setObjectName("SegmentButton")
        self.btn_list.clicked.connect(lambda: self._set_view_mode("list"))

        self.filter_combo = QComboBox()
        self.filter_combo.addItem("Všechny typy", "all")
        self.filter_combo.addItem("📄 Dokumenty / PDF", "document")
        self.filter_combo.addItem("🖼️ Obrázky & GIF", "image")
        self.filter_combo.addItem("🎵 Audio", "audio")
        self.filter_combo.addItem("🎬 Videa", "video")
        self.filter_combo.currentIndexChanged.connect(self._apply_filters_and_render)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Od nejnovějšího", "newest")
        self.sort_combo.addItem("Od nejstaršího", "oldest")
        self.sort_combo.addItem("Od největší velikosti", "largest")
        self.sort_combo.addItem("Od nejmenší velikosti", "smallest")
        self.sort_combo.addItem("Podle názvu (A–Z)", "name")
        self.sort_combo.currentIndexChanged.connect(self._apply_filters_and_render)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Hledat soubor…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._apply_filters_and_render)

        bar_layout.addWidget(self.btn_grid)
        bar_layout.addWidget(self.btn_list)
        bar_layout.addWidget(self.filter_combo)
        bar_layout.addWidget(self.sort_combo)
        bar_layout.addWidget(self.search_input, 1)
        root.addWidget(bar_card)

        # Content stack: 0 = Grid, 1 = List, 2 = Empty state
        self.content_stack = QStackedWidget()

        # --- View 0: Grid ---
        self.grid_scroll = QScrollArea()
        self.grid_scroll.setWidgetResizable(True)
        self.grid_scroll.verticalScrollBar().valueChanged.connect(self._cancel_hover_preview)
        self.grid_container = QWidget()
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(2, 4, 2, 12)
        self.grid_layout.setSpacing(12)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.grid_scroll.setWidget(self.grid_container)
        self.content_stack.addWidget(self.grid_scroll)

        # --- View 1: List ---
        self.table = QTableWidget(0, 4)
        self.table.setObjectName("LibraryTable")
        self.table.setHorizontalHeaderLabels(["Název", "Typ", "Velikost", "Datum změny"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_table_context_menu)
        self.table.cellClicked.connect(self._on_table_row_activated)
        self.table.cellDoubleClicked.connect(self._on_table_row_activated)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.content_stack.addWidget(self.table)

        # --- View 2: Empty ---
        empty_box = QFrame()
        empty_box.setObjectName("Card")
        empty_layout = QVBoxLayout(empty_box)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.setSpacing(8)
        empty_icon = QLabel("🗂️")
        empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_icon.setStyleSheet("font-size: 40px; background: transparent;")
        self.empty_lbl = QLabel("Ve složce výstupů zatím nejsou žádné soubory.")
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setStyleSheet("font-size: 14px; font-weight: 600; color: #CBD5E1; background: transparent;")
        empty_hint = QLabel("Jakmile ze Zpěvníku exportujete písničku do PDF nebo TXT, objeví se automaticky tady.")
        empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_hint.setObjectName("MutedLabel")
        empty_layout.addWidget(empty_icon)
        empty_layout.addWidget(self.empty_lbl)
        empty_layout.addWidget(empty_hint)
        self.content_stack.addWidget(empty_box)

        root.addWidget(self.content_stack, 1)

        # Status footer
        self.footer_lbl = QLabel("0 souborů")
        self.footer_lbl.setObjectName("MutedLabel")
        root.addWidget(self.footer_lbl)

        self._set_view_mode("grid", render=False)

    def _set_view_mode(self, mode: str, render: bool = True) -> None:
        self._view_mode = mode
        for btn, selected in ((self.btn_grid, mode == "grid"), (self.btn_list, mode == "list")):
            btn.setProperty("selected", "true" if selected else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if render:
            self._render_entries()

    def _change_output_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Vybrat složku výstupů",
            str(self.config.output_path),
        )
        if chosen:
            self.config.output_dir = chosen
            self.config.save()
            self.output_dir_changed.emit(chosen)
            self.refresh()

    def refresh(self) -> None:
        """Rescan output folder and refresh displayed items."""
        self._cancel_hover_preview()
        out_dir = self.config.output_path
        self.subtitle_lbl.setText(f"Složka výstupů: {out_dir}")
        self._all_entries = scan_library_folder(out_dir)
        self._apply_filters_and_render()

    def _apply_filters_and_render(self) -> None:
        kind = str(self.filter_combo.currentData() or "all")
        sort_key = str(self.sort_combo.currentData() or "newest")
        query = self.search_input.text()
        self._visible_entries = filter_and_sort_entries(self._all_entries, kind, sort_key, query)
        self._render_entries()

    def _stop_thumb_worker(self) -> None:
        if self._thumb_worker is not None and self._thumb_worker.isRunning():
            self._thumb_worker.stop()
            self._thumb_worker.wait(500)
        self._thumb_worker = None

    def _clear_grid(self) -> None:
        self._cards_by_path.clear()
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _calc_grid_columns(self) -> int:
        avail = max(400, self.grid_scroll.viewport().width() - 24)
        return max(2, avail // 206)

    def _render_entries(self) -> None:
        self._cancel_hover_preview()
        self._stop_thumb_worker()

        total_size = sum(e.size for e in self._visible_entries)
        self.footer_lbl.setText(
            f"Zobrazeno {len(self._visible_entries)} z {len(self._all_entries)} souborů  •  Celkem {format_size(total_size)}"
        )

        if not self._visible_entries:
            self._clear_grid()
            self.table.setRowCount(0)
            self.empty_lbl.setText(
                "Žádný soubor neodpovídá zvolenému filtru."
                if self._all_entries
                else "Ve složce výstupů zatím nejsou žádné soubory."
            )
            self.content_stack.setCurrentIndex(2)
            return

        if self._view_mode == "grid":
            self.content_stack.setCurrentIndex(0)
            self._clear_grid()
            cols = self._calc_grid_columns()
            for idx, entry in enumerate(self._visible_entries):
                card = LibraryCard(entry)
                card.clicked.connect(self._open_entry)
                card.delete_requested.connect(self._confirm_delete_entry)
                card.context_requested.connect(self._show_context_menu)
                card.hover_entered.connect(self._on_card_hover_enter)
                card.hover_left.connect(self._cancel_hover_preview)
                self._cards_by_path[str(entry.path)] = card
                self.grid_layout.addWidget(card, idx // cols, idx % cols)

            self._thumb_worker = ThumbnailWorker(
                self._visible_entries,
                parent=self,
            )
            self._thumb_worker.thumb_ready.connect(self._on_thumb_ready)
            self._thumb_worker.start()
        else:
            self.content_stack.setCurrentIndex(1)
            self.table.setRowCount(len(self._visible_entries))
            for row, entry in enumerate(self._visible_entries):
                icon = KIND_ICONS.get(entry.kind, "📦")
                name_item = QTableWidgetItem(f"{icon}  {entry.name}")
                name_item.setToolTip(str(entry.path))
                type_item = QTableWidgetItem(f"{KIND_LABELS.get(entry.kind, 'Soubor')} ({entry.ext})")
                size_item = QTableWidgetItem(format_size(entry.size))
                size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                date_item = QTableWidgetItem(datetime.fromtimestamp(entry.mtime).strftime("%d.%m.%Y %H:%M"))

                self.table.setItem(row, 0, name_item)
                self.table.setItem(row, 1, type_item)
                self.table.setItem(row, 2, size_item)
                self.table.setItem(row, 3, date_item)
                self.table.setRowHeight(row, 36)

    def _on_thumb_ready(self, path_str: str, img: QImage) -> None:
        card = self._cards_by_path.get(path_str)
        if card is not None:
            card.set_thumbnail(img)

    def _on_card_hover_enter(self, entry: LibraryEntry, card: LibraryCard) -> None:
        self._hover_entry = entry
        self._hover_card = card
        self._hover_timer.start()

    def _cancel_hover_preview(self) -> None:
        self._hover_timer.stop()
        self._hover_entry = None
        self._hover_card = None
        self._preview_popup.hide_preview()

    def _show_hover_preview(self) -> None:
        entry = self._hover_entry
        card = self._hover_card
        if entry is None or card is None or not self.isVisible():
            return
        self._preview_popup.show_preview(entry, card.cached_pixmap, "", QCursor.pos())

    def _open_entry(self, entry: LibraryEntry) -> None:
        try:
            open_file_default_app(entry.path)
        except Exception as exc:
            QMessageBox.warning(self, "Nelze otevřít soubor", str(exc))

    def _on_table_row_activated(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._visible_entries):
            self._open_entry(self._visible_entries[row])

    def _on_table_context_menu(self, pos: QPoint) -> None:
        row = self.table.rowAt(pos.y())
        if 0 <= row < len(self._visible_entries):
            self._show_context_menu(self._visible_entries[row], self.table.viewport().mapToGlobal(pos))

    def _show_context_menu(self, entry: LibraryEntry, global_pos: QPoint) -> None:
        menu = QMenu(self)
        act_open = menu.addAction("▶️ Otevřít ve výchozí aplikaci")
        act_reveal = menu.addAction("📁 Ukázat v Průzkumníku")
        menu.addSeparator()
        act_delete = menu.addAction("🗑️ Smazat soubor")

        chosen = menu.exec(global_pos)
        if chosen == act_open:
            self._open_entry(entry)
        elif chosen == act_reveal:
            open_in_file_explorer(entry.path)
        elif chosen == act_delete:
            self._confirm_delete_entry(entry)

    def _confirm_delete_entry(self, entry: LibraryEntry) -> None:
        self._cancel_hover_preview()
        confirm = QMessageBox.question(
            self,
            "Smazat soubor",
            f"Opravdu chcete trvale smazat soubor:\n{entry.name}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            try:
                entry.path.unlink(missing_ok=True)
                self.refresh()
            except OSError as exc:
                QMessageBox.warning(self, "Chyba mazání", str(exc))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._view_mode == "grid" and self._visible_entries:
            cols = self._calc_grid_columns()
            cards = list(self._cards_by_path.values())
            for idx, card in enumerate(cards):
                self.grid_layout.addWidget(card, idx // cols, idx % cols)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._cancel_hover_preview()
        super().hideEvent(event)
