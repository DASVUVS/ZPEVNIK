"""Zpěvník (SongBook) page inspired by Miraf SongBook in dark theme."""

from __future__ import annotations

import webbrowser
from pathlib import Path
from urllib.parse import quote_plus, unquote

from PySide6.QtCore import QElapsedTimer, QPoint, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication, QIcon, QWheelEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from zpevnik.config import AppConfig
from zpevnik.core.chord_diagrams import (
    extract_unique_chords,
    render_chord_diagram_pixmap,
)
from zpevnik.core.songbook_chords import (
    auto_convert_to_chordpro,
    estimate_key,
    render_chordpro_to_html,
    render_chordpro_to_plain,
    transpose_chord,
)
from zpevnik.core.songbook_db import FolderRecord, SongBookDB, SongRecord
from zpevnik.core.songbook_pdf import export_song_to_pdf
from zpevnik.core.songbook_scraper import (
    OnlineSongResult,
    download_song_chordpro,
    search_songs_online,
)
from zpevnik.ui.widgets import Card, SimpleWorkerThread
from zpevnik.utils.file_utils import get_asset_path, sanitize_filename


class ChordHoverPopup(QFrame):
    """Floating guitar chord diagram popup shown when hovering a chord in the lyrics."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.img_lbl = QLabel()
        self.img_lbl.setStyleSheet("background: transparent;")
        layout.addWidget(self.img_lbl)

    def show_chord(self, chord_name: str, notation: str, global_pos: QPoint) -> None:
        pix = render_chord_diagram_pixmap(chord_name, notation=notation, width=140, height=164)
        self.img_lbl.setPixmap(pix)
        self.adjustSize()
        # Position cleanly above-right of cursor so it never blocks the lyric line
        x = global_pos.x() - self.width() // 2
        y = global_pos.y() - self.height() - 16
        screen = self.screen()
        if screen:
            geo = screen.availableGeometry()
            x = max(geo.left() + 8, min(x, geo.right() - self.width() - 8))
            if y < geo.top() + 8:
                y = global_pos.y() + 20
        self.move(x, y)
        self.show()


class SongTextBrowser(QTextBrowser):
    """QTextBrowser with guaranteed smooth wheel scrolling and manual-scroll notification."""

    manual_scrolled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.verticalScrollBar().setSingleStep(28)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta != 0:
            bar = self.verticalScrollBar()
            step = int(-delta / 120 * 54)
            bar.setValue(bar.value() + step)
            self.manual_scrolled.emit()
            event.accept()
            return
        super().wheelEvent(event)


class SmoothTextEdit(QTextEdit):
    """QTextEdit with guaranteed smooth mouse-wheel scrolling and always-visible scrollbar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.verticalScrollBar().setSingleStep(28)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta != 0:
            bar = self.verticalScrollBar()
            step = int(-delta / 120 * 54)
            bar.setValue(bar.value() + step)
            event.accept()
            return
        super().wheelEvent(event)


class SongEditorDialog(QDialog):
    """Dialog for adding a new song manually / from clipboard or editing an existing one."""

    def __init__(self, song: SongRecord | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.song = song
        self.setWindowTitle("Upravit písničku" if song else "Přidat písničku do Zpěvníku")
        self.resize(680, 580)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)

        self.title_input = QLineEdit(self.song.title if self.song else "")
        self.title_input.setPlaceholderText("Název písničky (např. Pohoda)")

        self.artist_input = QLineEdit(self.song.artist if self.song else "")
        self.artist_input.setPlaceholderText("Interpret (např. Kabát)")

        self.key_input = QLineEdit(self.song.key if (self.song and self.song.key != "—") else "")
        self.key_input.setPlaceholderText("Tónina (auto)")
        self.key_input.setFixedWidth(110)

        meta_row.addWidget(self.title_input, 2)
        meta_row.addWidget(self.artist_input, 2)
        meta_row.addWidget(self.key_input, 0)
        layout.addLayout(meta_row)

        tools_row = QHBoxLayout()
        tools_row.setSpacing(8)
        btn_paste = QPushButton("📋 Vložit ze schránky")
        btn_paste.clicked.connect(self._paste_clipboard)

        btn_detect = QPushButton("✨ Automaticky rozpoznat akordy")
        btn_detect.setObjectName("PrimaryButton")
        btn_detect.setToolTip("Převede akordy nad textem do jednotného ChordPro formátu [Akord]")
        btn_detect.clicked.connect(self._auto_detect)

        tools_row.addWidget(btn_paste)
        tools_row.addWidget(btn_detect)
        tools_row.addStretch()
        layout.addLayout(tools_row)

        hint = QLabel(
            "Vložte text s akordy (akordy mohou být na řádcích nad textem nebo už v hranatých závorkách [Ami]Text…):"
        )
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.content_edit = SmoothTextEdit()
        self.content_edit.setStyleSheet(
            'font-family: "Cascadia Mono", "Consolas", "Courier New", monospace; font-size: 13px;'
        )
        self.content_edit.setPlainText(self.song.content if self.song else "")
        layout.addWidget(self.content_edit, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Zrušit")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("💾 Uložit písničku")
        btn_save.setObjectName("PrimaryButton")
        btn_save.clicked.connect(self._on_save)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

    def _paste_clipboard(self) -> None:
        clip = QGuiApplication.clipboard()
        if clip and clip.text():
            self.content_edit.setPlainText(clip.text())

    def _auto_detect(self) -> None:
        raw = self.content_edit.toPlainText()
        if not raw.strip():
            return
        converted = auto_convert_to_chordpro(raw)
        self.content_edit.setPlainText(converted)
        if not self.key_input.text().strip():
            est = estimate_key(converted)
            if est and est != "—":
                self.key_input.setText(est)

    def _on_save(self) -> None:
        if not self.title_input.text().strip():
            QMessageBox.warning(self, "Chybí název", "Zadejte prosím název písničky.")
            return
        if not self.content_edit.toPlainText().strip():
            QMessageBox.warning(self, "Chybí text", "Vložte prosím text písničky.")
            return
        self.accept()

    def get_values(self) -> tuple[str, str, str, str]:
        content = auto_convert_to_chordpro(self.content_edit.toPlainText())
        key = self.key_input.text().strip() or estimate_key(content)
        return (
            self.title_input.text().strip(),
            self.artist_input.text().strip(),
            key,
            content,
        )


class SongFoldersDialog(QDialog):
    """Dialog for assigning a song to one or more custom folders (with inline folder creation)."""

    def __init__(self, db: SongBookDB, song: SongRecord, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.song = song
        self.setWindowTitle(f"Složky — {song.title}")
        self.resize(400, 380)
        self._checkboxes: dict[int, QCheckBox] = {}
        self._selected_ids: set[int] = db.get_song_folder_ids(song.id) if song.id is not None else set()
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        hdr = QLabel(f"Zařadit písničku „{self.song.title}“ do složek:")
        hdr.setWordWrap(True)
        hdr.setStyleSheet("font-size: 13.5px; font-weight: 600; color: #F8FAFC;")
        layout.addWidget(hdr)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(
            "QScrollArea { background-color: #131722; border: 1px solid #262E42; border-radius: 8px; }"
        )
        self.list_container = QWidget()
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(12, 10, 12, 10)
        self.list_layout.setSpacing(8)
        self.scroll.setWidget(self.list_container)
        layout.addWidget(self.scroll, 1)

        # Inline create new folder
        new_row = QHBoxLayout()
        new_row.setSpacing(8)
        self.new_folder_input = QLineEdit()
        self.new_folder_input.setPlaceholderText("Název nové složky (např. Táborák)…")
        self.new_folder_input.returnPressed.connect(self._create_inline_folder)
        btn_create = QPushButton("＋ Přidat")
        btn_create.clicked.connect(self._create_inline_folder)
        new_row.addWidget(self.new_folder_input, 1)
        new_row.addWidget(btn_create)
        layout.addLayout(new_row)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Zrušit")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("💾 Uložit")
        btn_save.setObjectName("PrimaryButton")
        btn_save.clicked.connect(self.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

        self._rebuild_list()

    def _rebuild_list(self) -> None:
        # Preserve current checkbox states before rebuilding
        for fid, chk in self._checkboxes.items():
            if chk.isChecked():
                self._selected_ids.add(fid)
            else:
                self._selected_ids.discard(fid)
        self._checkboxes.clear()

        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        folders = self.db.list_folders()
        if not folders:
            empty = QLabel("Zatím nemáte žádné vlastní složky.\nVytvořte si první složku níže.")
            empty.setObjectName("MutedLabel")
            empty.setWordWrap(True)
            self.list_layout.addWidget(empty)
        else:
            for folder in folders:
                chk = QCheckBox(f"📁  {folder.name}  ({folder.song_count})")
                chk.setChecked(folder.id in self._selected_ids)
                self._checkboxes[folder.id] = chk
                self.list_layout.addWidget(chk)
        self.list_layout.addStretch()

    def _create_inline_folder(self) -> None:
        name = self.new_folder_input.text().strip()
        if not name:
            return
        try:
            created = self.db.create_folder(name)
        except ValueError as exc:
            QMessageBox.warning(self, "Nelze vytvořit složku", str(exc))
            return
        self._selected_ids.add(created.id)
        self.new_folder_input.clear()
        self._rebuild_list()

    def get_selected_folder_ids(self) -> list[int]:
        return [fid for fid, chk in self._checkboxes.items() if chk.isChecked()]


class SongBookPage(QWidget):
    """Miraf SongBook-inspired offline library + verified multi-site online search + chord transposer."""

    def __init__(
        self,
        config: AppConfig,
        db: SongBookDB | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.db = db or SongBookDB()
        self._songs: list[SongRecord] = []
        self._folders: list[FolderRecord] = []
        self._song_folder_map: dict[int, list[int]] = {}
        self._active_folder_id: int | None = None  # None = "Všechny"
        self._current_song: SongRecord | None = None
        self._font_size: int = 15
        self._notation: str = "cz"  # "cz" (H / Ami) or "intl" (B / Am)
        self._show_chord_strip: bool = True
        self._search_worker: SimpleWorkerThread | None = None
        self._download_worker: SimpleWorkerThread | None = None

        # Silky-smooth 60+ FPS time-delta Autoposun state
        self._autoscroll_active: bool = False
        self._autoscroll_pos: float = 0.0
        self._autoscroll_last_bar_val: int = 0
        self._autoscroll_ramp_elapsed: float = 0.0
        self._autoscroll_elapsed = QElapsedTimer()
        self._countdown_remaining: int = 0
        self._autoscroll_timer = QTimer(self)
        self._autoscroll_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._autoscroll_timer.setInterval(12)  # ~83 Hz high-precision timer for jitter-free 1px steps
        self._autoscroll_timer.timeout.connect(self._on_autoscroll_tick)
        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._on_countdown_tick)

        self._chord_popup = ChordHoverPopup(self)

        self._setup_ui()
        self.refresh_library()

    def _setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.main_stack = QStackedWidget()
        outer.addWidget(self.main_stack)

        # =====================================================================
        # VIEW 0: Library + Online Search
        # =====================================================================
        browse_page = QWidget()
        root = QVBoxLayout(browse_page)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(14)

        # Header row
        header_row = QHBoxLayout()
        header_row.setSpacing(10)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Zpěvník")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Offline knihovna písniček s akordy, chytrým online vyhledáváním a transpozicí.")
        subtitle.setWordWrap(True)
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)

        self.btn_add_manual = QPushButton("＋ Přidat ručně")
        self.btn_add_manual.setObjectName("PrimaryButton")
        self.btn_add_manual.clicked.connect(self._add_song_manual)

        self.btn_import = QPushButton("📂 Import (.txt / .cho)")
        self.btn_import.clicked.connect(self._import_song_file)

        header_row.addLayout(title_col, 1)
        header_row.addWidget(self.btn_import)
        header_row.addWidget(self.btn_add_manual)
        root.addLayout(header_row)

        # Mode switch bar: My Library vs Online Search
        tab_row = QHBoxLayout()
        tab_row.setSpacing(8)
        self.btn_tab_lib = QPushButton("📚 Moje knihovna")
        self.btn_tab_lib.setObjectName("SegmentButton")
        self.btn_tab_lib.clicked.connect(lambda: self._switch_subtab(0))

        self.btn_tab_online = QPushButton("🌐 Hledat online")
        self.btn_tab_online.setObjectName("SegmentButton")
        self.btn_tab_online.clicked.connect(lambda: self._switch_subtab(1))

        tab_row.addWidget(self.btn_tab_lib)
        tab_row.addWidget(self.btn_tab_online)
        tab_row.addStretch()
        root.addLayout(tab_row)

        self.sub_stack = QStackedWidget()
        root.addWidget(self.sub_stack, 1)

        # --- Subtab 0: Offline Library (Miraf SongBook table + Custom Folders) ---
        lib_widget = QWidget()
        lib_layout = QVBoxLayout(lib_widget)
        lib_layout.setContentsMargins(0, 0, 0, 0)
        lib_layout.setSpacing(10)

        # Custom Folders bar (Všechny + user folders + New/Rename/Delete)
        folder_bar_row = QHBoxLayout()
        folder_bar_row.setSpacing(6)

        self.folder_scroll = QScrollArea()
        self.folder_scroll.setWidgetResizable(True)
        self.folder_scroll.setFixedHeight(42)
        self.folder_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.folder_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.folder_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.folder_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.folder_pills_container = QWidget()
        self.folder_pills_container.setStyleSheet("background: transparent;")
        self.folder_pills_layout = QHBoxLayout(self.folder_pills_container)
        self.folder_pills_layout.setContentsMargins(0, 2, 0, 2)
        self.folder_pills_layout.setSpacing(6)
        self.folder_pills_layout.addStretch()
        self.folder_scroll.setWidget(self.folder_pills_container)

        self.btn_new_folder = QPushButton("＋ Nová složka")
        self.btn_new_folder.setToolTip("Vytvořit vlastní složku pro písničky")
        self.btn_new_folder.clicked.connect(self._create_folder_prompt)

        self.btn_rename_folder = QPushButton("✏️")
        self.btn_rename_folder.setFixedWidth(36)
        self.btn_rename_folder.setStyleSheet("padding: 6px 0px;")
        self.btn_rename_folder.setToolTip("Přejmenovat vybranou složku")
        self.btn_rename_folder.clicked.connect(self._rename_active_folder)
        self.btn_rename_folder.setVisible(False)

        self.btn_delete_folder = QPushButton("🗑️")
        self.btn_delete_folder.setObjectName("DangerButton")
        self.btn_delete_folder.setFixedWidth(36)
        self.btn_delete_folder.setStyleSheet("padding: 6px 0px;")
        self.btn_delete_folder.setToolTip("Smazat vybranou složku (písničky zůstanou v knihovně)")
        self.btn_delete_folder.clicked.connect(self._delete_active_folder)
        self.btn_delete_folder.setVisible(False)

        folder_bar_row.addWidget(self.folder_scroll, 1)
        folder_bar_row.addWidget(self.btn_new_folder)
        folder_bar_row.addWidget(self.btn_rename_folder)
        folder_bar_row.addWidget(self.btn_delete_folder)
        lib_layout.addLayout(folder_bar_row)

        filter_card = Card()
        f_layout = QHBoxLayout(filter_card)
        f_layout.setContentsMargins(12, 10, 12, 10)
        f_layout.setSpacing(10)

        self.lib_search = QLineEdit()
        self.lib_search.setPlaceholderText("🔍 Filtrovat podle názvu, interpreta nebo textu…")
        self.lib_search.setClearButtonEnabled(True)
        self.lib_search.textChanged.connect(self._render_library_table)

        self.key_filter = QComboBox()
        self.key_filter.addItem("Všechny tóniny", "all")
        self.key_filter.currentIndexChanged.connect(self._render_library_table)

        self.source_filter = QComboBox()
        self.source_filter.addItem("Všechny zdroje", "all")
        self.source_filter.currentIndexChanged.connect(self._render_library_table)

        self._select_mode: bool = False
        self._selected_song_ids: set[int] = set()

        self.btn_select_mode = QPushButton("☑️ Vybrat")
        self.btn_select_mode.setToolTip("Vybrat více písniček najednou pro hromadné přidání do složky nebo smazání")
        self.btn_select_mode.clicked.connect(self._toggle_select_mode)

        f_layout.addWidget(self.lib_search, 1)
        f_layout.addWidget(self.key_filter)
        f_layout.addWidget(self.source_filter)
        f_layout.addWidget(self.btn_select_mode)
        lib_layout.addWidget(filter_card)

        # Multi-select bulk actions bar (hidden until "Vybrat" is active)
        self.bulk_bar = Card()
        bulk_row = QHBoxLayout(self.bulk_bar)
        bulk_row.setContentsMargins(12, 8, 12, 8)
        bulk_row.setSpacing(8)
        self.bulk_count_lbl = QLabel("Vybráno: 0 písniček")
        self.bulk_count_lbl.setStyleSheet("font-weight: 700; color: #38BDF8; background: transparent;")

        self.btn_bulk_folder = QPushButton("📁 Přidat vybrané do složky…")
        self.btn_bulk_folder.setObjectName("PrimaryButton")
        self.btn_bulk_folder.clicked.connect(self._bulk_add_to_folder)

        self.btn_bulk_delete = QPushButton("🗑️ Smazat vybrané")
        self.btn_bulk_delete.setObjectName("DangerButton")
        self.btn_bulk_delete.clicked.connect(self._bulk_delete_songs)

        self.btn_bulk_cancel = QPushButton("Zrušit výběr")
        self.btn_bulk_cancel.clicked.connect(self._toggle_select_mode)

        bulk_row.addWidget(self.bulk_count_lbl)
        bulk_row.addStretch()
        bulk_row.addWidget(self.btn_bulk_folder)
        bulk_row.addWidget(self.btn_bulk_delete)
        bulk_row.addWidget(self.btn_bulk_cancel)
        self.bulk_bar.setVisible(False)
        lib_layout.addWidget(self.bulk_bar)

        self.table = QTableWidget(0, 6)
        self.table.setObjectName("LibraryTable")
        self.table.setHorizontalHeaderLabels(["Název", "Interpret", "Složky", "Tónina", "Zdroj", "Přidáno"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(True)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_table_context_menu)
        self.table.cellClicked.connect(self._on_table_clicked)
        self.table.cellDoubleClicked.connect(self._on_table_double_clicked)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        lib_layout.addWidget(self.table, 1)

        self.lib_footer = QLabel("0 uložených písniček")
        self.lib_footer.setObjectName("MutedLabel")
        lib_layout.addWidget(self.lib_footer)

        self.sub_stack.addWidget(lib_widget)

        # --- Subtab 1: Online Search ---
        online_widget = QWidget()
        on_layout = QVBoxLayout(online_widget)
        on_layout.setContentsMargins(0, 0, 0, 0)
        on_layout.setSpacing(12)

        search_card = Card()
        sc_layout = QVBoxLayout(search_card)
        sc_layout.setContentsMargins(14, 12, 14, 12)
        sc_layout.setSpacing(8)

        s_row = QHBoxLayout()
        s_row.setSpacing(8)
        self.online_input = QLineEdit()
        self.online_input.setPlaceholderText("Zadejte název nebo interpreta (např. Kabát Pohoda, Oasis Wonderwall)…")
        self.online_input.returnPressed.connect(self._run_online_search)

        self.btn_online_search = QPushButton("🔍 Hledat")
        self.btn_online_search.setObjectName("PrimaryButton")
        self.btn_online_search.clicked.connect(self._run_online_search)

        self.btn_ug_browser = QPushButton("🎸 Hledat na Ultimate Guitar v prohlížeči")
        self.btn_ug_browser.clicked.connect(self._open_ug_browser)

        s_row.addWidget(self.online_input, 1)
        s_row.addWidget(self.btn_online_search)
        sc_layout.addLayout(s_row)

        info_row = QHBoxLayout()
        self.online_status = QLabel(
            "Prohledává ověřené weby: Akordy Kytary.cz, Velký zpěvník, Ultimate Guitar a GuitarTabs.cc."
        )
        self.online_status.setObjectName("MutedLabel")
        self.online_status.setWordWrap(True)
        info_row.addWidget(self.online_status, 1)
        info_row.addWidget(self.btn_ug_browser)
        sc_layout.addLayout(info_row)
        on_layout.addWidget(search_card)

        self.online_scroll = QScrollArea()
        self.online_scroll.setWidgetResizable(True)
        self.online_results_container = QWidget()
        self.online_results_layout = QVBoxLayout(self.online_results_container)
        self.online_results_layout.setContentsMargins(0, 2, 0, 12)
        self.online_results_layout.setSpacing(8)
        self.online_results_layout.addStretch()
        self.online_scroll.setWidget(self.online_results_container)
        on_layout.addWidget(self.online_scroll, 1)

        self.sub_stack.addWidget(online_widget)
        self.main_stack.addWidget(browse_page)

        # =====================================================================
        # VIEW 1: Song Detail & Transposition Viewer (Linear Minimal 2-Zone UI)
        # =====================================================================
        detail_page = QWidget()
        det_layout = QVBoxLayout(detail_page)
        det_layout.setContentsMargins(24, 14, 24, 16)
        det_layout.setSpacing(10)

        def _make_ghost_icon_btn(icon_file: str, fallback_emoji: str, tooltip: str) -> QPushButton:
            b = QPushButton()
            b.setObjectName("GhostIconButton")
            b.setFixedSize(36, 36)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(tooltip)
            p = get_asset_path(f"icons/{icon_file}")
            if p.is_file():
                b.setIcon(QIcon(str(p)))
                b.setIconSize(QSize(20, 20))
            else:
                b.setText(fallback_emoji)
            return b

        # --- ZONE 1: Clean Ghost Navigation Bar (Back + Title/Artist + Icon-only Actions + More ...) ---
        nav_row = QHBoxLayout()
        nav_row.setContentsMargins(0, 0, 0, 4)
        nav_row.setSpacing(10)

        self.btn_back = QPushButton("← Zpět")
        self.btn_back.setObjectName("GhostButton")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.clicked.connect(self._back_to_library)

        self.detail_title_lbl = QLabel("")
        self.detail_title_lbl.setObjectName("PageTitle")
        self.detail_title_lbl.setStyleSheet("font-size: 19px; font-weight: 700; color: #FFFFFF; background: transparent;")

        self.btn_song_folders = _make_ghost_icon_btn("folders.png", "📁", "Zařadit do složek")
        self.btn_song_folders.clicked.connect(self._edit_current_song_folders)

        self.btn_edit = _make_ghost_icon_btn("edit.png", "✏️", "Upravit písničku")
        self.btn_edit.clicked.connect(self._edit_current_song)

        self.btn_print_pdf = _make_ghost_icon_btn("print.png", "🖨️", "Tisk / A4 PDF (1 stránka)")
        self.btn_print_pdf.clicked.connect(self._print_current_song)

        self.btn_more_song = QPushButton("⋯")
        self.btn_more_song.setObjectName("GhostIconButton")
        self.btn_more_song.setFixedSize(36, 36)
        self.btn_more_song.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_more_song.setToolTip("Další možnosti (YouTube, kopírovat, export, smazat)")
        self.btn_more_song.clicked.connect(self._open_song_more_menu)

        nav_row.addWidget(self.btn_back)
        nav_row.addWidget(self.detail_title_lbl, 1)
        nav_row.addWidget(self.btn_song_folders)
        nav_row.addWidget(self.btn_edit)
        nav_row.addWidget(self.btn_print_pdf)
        nav_row.addWidget(self.btn_more_song)
        det_layout.addLayout(nav_row)

        # --- ZONE 2: Playing Controls Bar (Compact 34px inline segmented pills, zero visual clutter) ---
        play_bar = QFrame()
        play_bar.setStyleSheet(
            "QFrame { background-color: #111318; border-top: 1px solid #1C2029; border-bottom: 1px solid #1C2029; }"
        )
        play_vbox = QVBoxLayout(play_bar)
        play_vbox.setContentsMargins(10, 8, 10, 8)
        play_vbox.setSpacing(8)

        row_play = QHBoxLayout()
        row_play.setSpacing(8)

        # 1) Key / Transposition inline segmented stepper: [ − | Ami | + ] + smart hidden Reset ↺
        key_pill = QFrame()
        key_pill.setObjectName("SegmentedPill")
        key_pill.setFixedHeight(34)
        kp_layout = QHBoxLayout(key_pill)
        kp_layout.setContentsMargins(2, 0, 2, 0)
        kp_layout.setSpacing(0)

        self.btn_tr_down = QPushButton("−")
        self.btn_tr_down.setObjectName("SegBtn")
        self.btn_tr_down.setFixedSize(32, 34)
        self.btn_tr_down.setToolTip("Posunout tóninu o půltón dolů (−1)")
        self.btn_tr_down.clicked.connect(lambda: self._change_transpose(-1))

        self.lbl_tr_val = QLabel("C")
        self.lbl_tr_val.setObjectName("SegKeyLabel")
        self.lbl_tr_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_tr_val.setMinimumWidth(46)

        self.btn_tr_up = QPushButton("+")
        self.btn_tr_up.setObjectName("SegBtn")
        self.btn_tr_up.setFixedSize(32, 34)
        self.btn_tr_up.setToolTip("Posunout tóninu o půltón nahoru (+1)")
        self.btn_tr_up.clicked.connect(lambda: self._change_transpose(1))

        kp_layout.addWidget(self.btn_tr_down)
        kp_layout.addWidget(self.lbl_tr_val)
        kp_layout.addWidget(self.btn_tr_up)

        self.btn_tr_reset = QPushButton("↺")
        self.btn_tr_reset.setObjectName("GhostIconButton")
        self.btn_tr_reset.setFixedSize(32, 34)
        self.btn_tr_reset.setToolTip("Vrátit původní tóninu (Reset)")
        self.btn_tr_reset.setVisible(False)
        self.btn_tr_reset.clicked.connect(lambda: self._set_transpose(0))

        # 2) Font size inline segmented stepper: [ A− | 15 | A+ ]
        font_pill = QFrame()
        font_pill.setObjectName("SegmentedPill")
        font_pill.setFixedHeight(34)
        fp_layout = QHBoxLayout(font_pill)
        fp_layout.setContentsMargins(2, 0, 2, 0)
        fp_layout.setSpacing(0)

        self.btn_font_minus = QPushButton("A−")
        self.btn_font_minus.setObjectName("SegBtn")
        self.btn_font_minus.setFixedHeight(34)
        self.btn_font_minus.setToolTip("Zmenšit písmo")
        self.btn_font_minus.clicked.connect(lambda: self._change_font(-2))

        self.lbl_font_val = QLabel(str(self._font_size))
        self.lbl_font_val.setObjectName("SegValLabel")
        self.lbl_font_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_font_val.setMinimumWidth(30)

        self.btn_font_plus = QPushButton("A+")
        self.btn_font_plus.setObjectName("SegBtn")
        self.btn_font_plus.setFixedHeight(34)
        self.btn_font_plus.setToolTip("Zvětšit písmo")
        self.btn_font_plus.clicked.connect(lambda: self._change_font(2))

        fp_layout.addWidget(self.btn_font_minus)
        fp_layout.addWidget(self.lbl_font_val)
        fp_layout.addWidget(self.btn_font_plus)

        # 3) Compact H / B Notation toggle
        self.btn_notation_toggle = QPushButton("H")
        self.btn_notation_toggle.setObjectName("TogglePill")
        self.btn_notation_toggle.setFixedHeight(34)
        self.btn_notation_toggle.setProperty("active", "true")
        self.btn_notation_toggle.setToolTip("Značení akordů: H (České: H / Ami) ↔ B (Mezinárodní: B / Am)")
        self.btn_notation_toggle.clicked.connect(self._toggle_notation)

        # 4) Chord diagrams strip toggle (lights up cyan when active)
        self.btn_toggle_chords = QPushButton("Akordy")
        self.btn_toggle_chords.setObjectName("TogglePill")
        self.btn_toggle_chords.setFixedHeight(34)
        self.btn_toggle_chords.setProperty("active", "true")
        self.btn_toggle_chords.setToolTip("Zobrazit / skrýt horní pruh s diagramy akordů")
        self.btn_toggle_chords.clicked.connect(self._toggle_chord_strip)

        # 5) Auto-scroll toggle + compact inline speed slider
        self.btn_autoscroll = QPushButton("▶ Posuv")
        self.btn_autoscroll.setObjectName("TogglePill")
        self.btn_autoscroll.setFixedHeight(34)
        self.btn_autoscroll.setProperty("active", "false")
        self.btn_autoscroll.clicked.connect(self._toggle_autoscroll)

        self.btn_scroll_top = QPushButton("⏮")
        self.btn_scroll_top.setObjectName("GhostIconButton")
        self.btn_scroll_top.setFixedSize(30, 34)
        self.btn_scroll_top.setToolTip("Skočit na začátek písničky")
        self.btn_scroll_top.clicked.connect(self._scroll_to_top)

        self.btn_spd_down = QPushButton("−")
        self.btn_spd_down.setObjectName("GhostIconButton")
        self.btn_spd_down.setFixedSize(26, 34)
        self.btn_spd_down.clicked.connect(lambda: self.speed_slider.setValue(max(1, self.speed_slider.value() - 1)))

        self.speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.speed_slider.setRange(1, 20)
        self.speed_slider.setValue(5)
        self.speed_slider.setFixedWidth(100)
        self.speed_slider.valueChanged.connect(self._on_speed_changed)

        self.btn_spd_up = QPushButton("+")
        self.btn_spd_up.setObjectName("GhostIconButton")
        self.btn_spd_up.setFixedSize(26, 34)
        self.btn_spd_up.clicked.connect(lambda: self.speed_slider.setValue(min(20, self.speed_slider.value() + 1)))

        self.lbl_speed_val = QLabel("5")
        self.lbl_speed_val.setObjectName("MutedLabel")
        self.lbl_speed_val.setFixedWidth(22)
        self.lbl_speed_val.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_auto_settings = QPushButton("⚙️")
        self.btn_auto_settings.setObjectName("GhostIconButton")
        self.btn_auto_settings.setFixedSize(32, 34)
        self.btn_auto_settings.setToolTip("Nastavení autoposunu")
        self.btn_auto_settings.clicked.connect(self._toggle_autoscroll_settings)

        row_play.addWidget(key_pill)
        row_play.addWidget(self.btn_tr_reset)
        row_play.addWidget(font_pill)
        row_play.addWidget(self.btn_notation_toggle)
        row_play.addWidget(self.btn_toggle_chords)
        row_play.addStretch()
        row_play.addWidget(self.btn_autoscroll)
        row_play.addWidget(self.btn_scroll_top)
        row_play.addWidget(self.btn_spd_down)
        row_play.addWidget(self.speed_slider)
        row_play.addWidget(self.btn_spd_up)
        row_play.addWidget(self.lbl_speed_val)
        row_play.addWidget(self.btn_auto_settings)
        play_vbox.addLayout(row_play)

        # Collapsible Autoposun Settings panel
        self.autoscroll_settings_box = QFrame()
        self.autoscroll_settings_box.setStyleSheet(
            "QFrame { background-color: #0E1015; border: 1px solid #1E222B; border-radius: 7px; }"
        )
        self.autoscroll_settings_box.setVisible(False)
        as_row = QHBoxLayout(self.autoscroll_settings_box)
        as_row.setContentsMargins(12, 8, 12, 8)
        as_row.setSpacing(14)

        lbl_delay = QLabel("Zpoždění startu:")
        lbl_delay.setObjectName("MutedLabel")
        self.delay_combo = QComboBox()
        self.delay_combo.addItem("Okamžitě (0 s)", 0)
        self.delay_combo.addItem("3 sekundy", 3)
        self.delay_combo.addItem("5 sekund", 5)
        self.delay_combo.addItem("10 sekund", 10)
        self.delay_combo.setCurrentIndex(1)  # 3s default

        self.chk_pause_on_wheel = QCheckBox("Pauza při ručním posunu")
        self.chk_pause_on_wheel.setChecked(True)

        self.chk_stop_at_end = QCheckBox("Zastavit na konci")
        self.chk_stop_at_end.setChecked(True)

        as_row.addWidget(lbl_delay)
        as_row.addWidget(self.delay_combo)
        as_row.addWidget(self.chk_pause_on_wheel)
        as_row.addWidget(self.chk_stop_at_end)
        as_row.addStretch()
        play_vbox.addWidget(self.autoscroll_settings_box)

        det_layout.addWidget(play_bar)

        # Top horizontal Guitar Chord Diagrams strip
        self.chord_strip_scroll = QScrollArea()
        self.chord_strip_scroll.setWidgetResizable(True)
        self.chord_strip_scroll.setFixedHeight(148)
        self.chord_strip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chord_strip_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.chord_strip_container = QWidget()
        self.chord_strip_container.setStyleSheet("background: transparent;")
        self.chord_strip_layout = QHBoxLayout(self.chord_strip_container)
        self.chord_strip_layout.setContentsMargins(0, 2, 0, 4)
        self.chord_strip_layout.setSpacing(10)
        self.chord_strip_layout.addStretch()
        self.chord_strip_scroll.setWidget(self.chord_strip_container)
        det_layout.addWidget(self.chord_strip_scroll)

        # Main scrollable song lyrics viewer with chord hover popups
        self.song_viewer = SongTextBrowser()
        self.song_viewer.setMinimumHeight(200)
        self.song_viewer.setStyleSheet(
            "QTextBrowser { background-color: #131722; border: 1px solid #242B3D; border-radius: 12px; padding: 16px; }"
        )
        self.song_viewer.highlighted.connect(self._on_chord_hovered)
        self.song_viewer.manual_scrolled.connect(self._on_manual_scroll)
        det_layout.addWidget(self.song_viewer, 1)

        self.main_stack.addWidget(detail_page)
        self._switch_subtab(0)

    # ------------------------------------------------------------------
    # Subtab switching & Offline Library
    # ------------------------------------------------------------------
    def _switch_subtab(self, idx: int) -> None:
        self.sub_stack.setCurrentIndex(idx)
        for btn, selected in ((self.btn_tab_lib, idx == 0), (self.btn_tab_online, idx == 1)):
            btn.setProperty("selected", "true" if selected else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def refresh_library(self) -> None:
        self._songs = self.db.list_songs()
        self._folders = self.db.list_folders()
        self._song_folder_map = self.db.get_all_song_folder_map()
        valid_folder_ids = {f.id for f in self._folders}
        if self._active_folder_id is not None and self._active_folder_id not in valid_folder_ids:
            self._active_folder_id = None
        self._rebuild_folder_pills()
        self._rebuild_filter_combos()
        self._render_library_table()

    def _rebuild_folder_pills(self) -> None:
        while self.folder_pills_layout.count() > 1:
            item = self.folder_pills_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        def _make_pill(label: str, folder_id: int | None) -> QPushButton:
            btn = QPushButton(label)
            btn.setObjectName("SegmentButton")
            is_sel = self._active_folder_id == folder_id
            btn.setProperty("selected", "true" if is_sel else "false")
            btn.clicked.connect(lambda _c=False, fid=folder_id: self._select_folder(fid))
            return btn

        all_btn = _make_pill(f"📚 Všechny ({len(self._songs)})", None)
        self.folder_pills_layout.insertWidget(self.folder_pills_layout.count() - 1, all_btn)

        for folder in self._folders:
            pill = _make_pill(f"📁 {folder.name} ({folder.song_count})", folder.id)
            self.folder_pills_layout.insertWidget(self.folder_pills_layout.count() - 1, pill)

        has_custom = self._active_folder_id is not None
        self.btn_rename_folder.setVisible(has_custom)
        self.btn_delete_folder.setVisible(has_custom)

    def _select_folder(self, folder_id: int | None) -> None:
        self._active_folder_id = folder_id
        self._rebuild_folder_pills()
        self._render_library_table()

    def _create_folder_prompt(self) -> None:
        name, ok = QInputDialog.getText(
            self,
            "Nová složka",
            "Zadejte název nové složky (např. Táborák, Rock, Oblíbené):",
        )
        if not ok or not name.strip():
            return
        try:
            created = self.db.create_folder(name)
        except ValueError as exc:
            QMessageBox.warning(self, "Nelze vytvořit složku", str(exc))
            return
        self._active_folder_id = created.id
        self.refresh_library()

    def _rename_active_folder(self) -> None:
        if self._active_folder_id is None:
            return
        cur_folder = next((f for f in self._folders if f.id == self._active_folder_id), None)
        if not cur_folder:
            return
        new_name, ok = QInputDialog.getText(
            self,
            "Přejmenovat složku",
            "Nový název složky:",
            text=cur_folder.name,
        )
        if not ok or not new_name.strip():
            return
        try:
            self.db.rename_folder(cur_folder.id, new_name)
        except ValueError as exc:
            QMessageBox.warning(self, "Nelze přejmenovat složku", str(exc))
            return
        self.refresh_library()

    def _delete_active_folder(self) -> None:
        if self._active_folder_id is None:
            return
        cur_folder = next((f for f in self._folders if f.id == self._active_folder_id), None)
        if not cur_folder:
            return
        confirm = QMessageBox.question(
            self,
            "Smazat složku",
            f"Opravdu chcete smazat složku „{cur_folder.name}“?\n\n"
            "Písničky uvnitř zůstanou bezpečně uložené v knihovně (Všechny).",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.db.delete_folder(cur_folder.id)
            self._active_folder_id = None
            self.refresh_library()

    def _open_song_folders_dialog(self, song: SongRecord) -> None:
        if song.id is None:
            return
        dlg = SongFoldersDialog(self.db, song, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.db.set_song_folders(song.id, dlg.get_selected_folder_ids())
            self.refresh_library()
            if self._current_song and self._current_song.id == song.id:
                self._update_detail_folders_button()

    def _rebuild_filter_combos(self) -> None:
        cur_key = str(self.key_filter.currentData() or "all")
        cur_src = str(self.source_filter.currentData() or "all")

        keys = sorted({s.key for s in self._songs if s.key and s.key != "—"})
        sources = sorted({s.source for s in self._songs if s.source})

        self.key_filter.blockSignals(True)
        self.key_filter.clear()
        self.key_filter.addItem("Všechny tóniny", "all")
        for k in keys:
            self.key_filter.addItem(f"Tónina: {k}", k)
        idx_k = self.key_filter.findData(cur_key)
        self.key_filter.setCurrentIndex(max(0, idx_k))
        self.key_filter.blockSignals(False)

        self.source_filter.blockSignals(True)
        self.source_filter.clear()
        self.source_filter.addItem("Všechny zdroje", "all")
        for src in sources:
            self.source_filter.addItem(src, src)
        idx_s = self.source_filter.findData(cur_src)
        self.source_filter.setCurrentIndex(max(0, idx_s))
        self.source_filter.blockSignals(False)

    def _render_library_table(self) -> None:
        q = self.lib_search.text().strip().lower()
        kf = str(self.key_filter.currentData() or "all")
        sf = str(self.source_filter.currentData() or "all")
        folder_names_by_id = {f.id: f.name for f in self._folders}

        filtered = []
        for s in self._songs:
            s_folders = self._song_folder_map.get(s.id or -1, [])
            if self._active_folder_id is not None and self._active_folder_id not in s_folders:
                continue
            if kf != "all" and s.key != kf:
                continue
            if sf != "all" and s.source != sf:
                continue
            if q and (q not in s.title.lower() and q not in s.artist.lower() and q not in s.content.lower()):
                continue
            filtered.append(s)

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(filtered))
        for row, song in enumerate(filtered):
            if self._select_mode:
                checked_mark = "☑️" if (song.id in self._selected_song_ids) else "☐"
                it_title = QTableWidgetItem(f"{checked_mark}  {song.title}")
            else:
                it_title = QTableWidgetItem(f"🎵  {song.title}")
            it_title.setData(Qt.ItemDataRole.UserRole, song.id)
            it_artist = QTableWidgetItem(song.artist or "—")

            f_ids = self._song_folder_map.get(song.id or -1, [])
            f_names = [folder_names_by_id[fid] for fid in f_ids if fid in folder_names_by_id]
            it_folders = QTableWidgetItem("📁 " + ", ".join(f_names) if f_names else "＋ Zařadit")
            it_folders.setToolTip("Kliknutím zařadíte písničku do složek")

            it_key = QTableWidgetItem(song.key or "—")
            it_key.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_source = QTableWidgetItem(song.source)
            it_date = QTableWidgetItem(song.created_at)

            self.table.setItem(row, 0, it_title)
            self.table.setItem(row, 1, it_artist)
            self.table.setItem(row, 2, it_folders)
            self.table.setItem(row, 3, it_key)
            self.table.setItem(row, 4, it_source)
            self.table.setItem(row, 5, it_date)
            self.table.setRowHeight(row, 36)

        self.table.setSortingEnabled(True)
        self._update_bulk_bar()
        if self._active_folder_id is not None:
            fname = folder_names_by_id.get(self._active_folder_id, "")
            self.lib_footer.setText(
                f"Složka „{fname}“: zobrazeno {len(filtered)} písniček (celkem v knihovně {len(self._songs)})"
            )
        else:
            self.lib_footer.setText(f"Zobrazeno {len(filtered)} z {len(self._songs)} uložených písniček")

    def _toggle_select_mode(self) -> None:
        self._select_mode = not self._select_mode
        if not self._select_mode:
            self._selected_song_ids.clear()
        self.btn_select_mode.setText("✕ Hotovo" if self._select_mode else "☑️ Vybrat")
        self.bulk_bar.setVisible(self._select_mode)
        self._render_library_table()

    def _update_bulk_bar(self) -> None:
        cnt = len(self._selected_song_ids)
        self.bulk_count_lbl.setText(f"Vybráno: {cnt} písniček")
        self.btn_bulk_folder.setEnabled(cnt > 0)
        self.btn_bulk_delete.setEnabled(cnt > 0)

    def _bulk_add_to_folder(self) -> None:
        if not self._selected_song_ids:
            return
        folders = self.db.list_folders()
        if not folders:
            name, ok = QInputDialog.getText(self, "Nová složka", "Zatím nemáte žádnou složku. Zadejte název nové složky:")
            if not ok or not name.strip():
                return
            try:
                created = self.db.create_folder(name.strip())
                folders = [created]
            except ValueError as exc:
                QMessageBox.warning(self, "Složka", str(exc))
                return

        items = [f.name for f in folders]
        chosen_name, ok = QInputDialog.getItem(
            self,
            "Přidat vybrané do složky",
            f"Vyberte složku pro {len(self._selected_song_ids)} vybraných písniček:",
            items,
            0,
            False,
        )
        if not ok or not chosen_name:
            return
        target_folder = next((f for f in folders if f.name == chosen_name), None)
        if not target_folder:
            return
        for sid in list(self._selected_song_ids):
            self.db.add_song_to_folder(sid, target_folder.id)
        cnt = len(self._selected_song_ids)
        self._toggle_select_mode()
        self.refresh_library()
        QMessageBox.information(self, "Hotovo", f"Do složky „{target_folder.name}“ bylo přidáno {cnt} písniček.")

    def _bulk_delete_songs(self) -> None:
        if not self._selected_song_ids:
            return
        cnt = len(self._selected_song_ids)
        confirm = QMessageBox.question(
            self,
            "Smazat vybrané písničky",
            f"Opravdu chcete trvale smazat {cnt} vybraných písniček ze Zpěvníku?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        for sid in list(self._selected_song_ids):
            self.db.delete_song(sid)
        self._toggle_select_mode()
        self.refresh_library()

    def _get_song_at_row(self, row: int) -> SongRecord | None:
        item = self.table.item(row, 0)
        if not item:
            return None
        song_id = item.data(Qt.ItemDataRole.UserRole)
        if song_id is None:
            return None
        return self.db.get_song(int(song_id))

    def _on_table_clicked(self, row: int, col: int) -> None:
        song = self._get_song_at_row(row)
        if not song or song.id is None:
            return
        if self._select_mode:
            if song.id in self._selected_song_ids:
                self._selected_song_ids.remove(song.id)
            else:
                self._selected_song_ids.add(song.id)
            item = self.table.item(row, 0)
            if item is not None:
                mark = "☑️" if song.id in self._selected_song_ids else "☐"
                item.setText(f"{mark}  {song.title}")
            self._update_bulk_bar()
            return
        if col == 2:
            self._open_song_folders_dialog(song)
            return
        self.open_song(song)

    def _on_table_double_clicked(self, row: int, col: int) -> None:
        if self._select_mode or col == 2:
            return
        song = self._get_song_at_row(row)
        if song:
            self.open_song(song)

    def _on_table_context_menu(self, pos: QPoint) -> None:
        row = self.table.rowAt(pos.y())
        if row < 0:
            return
        song = self._get_song_at_row(row)
        if not song or song.id is None:
            return

        menu = QMenu(self)
        act_open = menu.addAction("📖 Otevřít písničku")
        act_folders = menu.addAction("📁 Zařadit do složek…")
        act_remove_from_folder = None
        if self._active_folder_id is not None:
            cur_f = next((f for f in self._folders if f.id == self._active_folder_id), None)
            fname = cur_f.name if cur_f else "této složky"
            act_remove_from_folder = menu.addAction(f"➖ Odebrat ze složky „{fname}“")
        menu.addSeparator()
        act_delete = menu.addAction("🗑️ Smazat písničku")

        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen == act_open:
            self.open_song(song)
        elif chosen == act_folders:
            self._open_song_folders_dialog(song)
        elif act_remove_from_folder is not None and chosen == act_remove_from_folder:
            self.db.remove_song_from_folder(song.id, self._active_folder_id)
            self.refresh_library()
        elif chosen == act_delete:
            confirm = QMessageBox.question(
                self,
                "Smazat písničku",
                f"Opravdu chcete smazat písničku „{song.title}“ ze Zpěvníku?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if confirm == QMessageBox.StandardButton.Yes:
                self.db.delete_song(song.id)
                self.refresh_library()

    # ------------------------------------------------------------------
    # Manual Add & Import
    # ------------------------------------------------------------------
    def _add_song_manual(self) -> None:
        dlg = SongEditorDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            title, artist, key, content = dlg.get_values()
            saved = self.db.add_song(title=title, artist=artist, content=content, key=key, source="Ruční")
            if self._active_folder_id is not None and saved.id is not None:
                self.db.add_song_to_folder(saved.id, self._active_folder_id)
            self.refresh_library()
            self.open_song(saved)

    def _import_song_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Importovat písničku (.txt / .cho)",
            "",
            "Zpěvník (*.txt *.cho *.chopro *.crd);;Všechny soubory (*.*)",
        )
        if not file_path:
            return
        try:
            saved = self.db.import_text_file(file_path)
            if self._active_folder_id is not None and saved.id is not None:
                self.db.add_song_to_folder(saved.id, self._active_folder_id)
            self.refresh_library()
            self.open_song(saved)
        except Exception as exc:
            QMessageBox.critical(self, "Chyba importu", str(exc))

    # ------------------------------------------------------------------
    # Online Search & Download
    # ------------------------------------------------------------------
    def _open_ug_browser(self) -> None:
        q = self.online_input.text().strip()
        url = (
            f"https://www.ultimate-guitar.com/search.php?search_type=title&value={quote_plus(q)}"
            if q
            else "https://www.ultimate-guitar.com/"
        )
        webbrowser.open(url)

    def _run_online_search(self) -> None:
        q = self.online_input.text().strip()
        if not q:
            QMessageBox.information(self, "Zadejte hledaný výraz", "Napište název písničky nebo interpreta.")
            return

        self.btn_online_search.setEnabled(False)
        self.online_status.setText(f"🔍 Hledám „{q}“ na českých i zahraničních webech…")
        self._clear_online_results()

        self._search_worker = SimpleWorkerThread(search_songs_online, q, parent=self)
        self._search_worker.finished_ok.connect(self._on_online_results)
        self._search_worker.failed.connect(self._on_online_error)
        self._search_worker.start()

    def _clear_online_results(self) -> None:
        while self.online_results_layout.count() > 1:
            item = self.online_results_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _on_online_results(self, results: list[OnlineSongResult]) -> None:
        self.btn_online_search.setEnabled(True)
        self._clear_online_results()

        if not results:
            self.online_status.setText("Nebyly nalezeny žádné výsledky. Zkuste jiný dotaz nebo tlačítko Ultimate Guitar v prohlížeči.")
            return

        self.online_status.setText(f"✅ Nalezeno {len(results)} výsledků (seřazeno od nejlepší shody).")
        for hit in results:
            card = self._build_online_result_card(hit)
            self.online_results_layout.insertWidget(self.online_results_layout.count() - 1, card)

    def _on_online_error(self, err: str) -> None:
        self.btn_online_search.setEnabled(True)
        self.online_status.setText(f"❌ Chyba vyhledávání: {err}")

    def _is_online_hit_downloaded(self, hit: OnlineSongResult) -> bool:
        hit_url = (hit.url or "").strip().lower()
        hit_key = (
            (hit.title or "").strip().lower(),
            (hit.artist or "").strip().lower(),
            (hit.source or "").strip().lower(),
        )
        for s in self._songs:
            if hit_url and (s.source_url or "").strip().lower() == hit_url:
                return True
            if (
                (s.title or "").strip().lower(),
                (s.artist or "").strip().lower(),
                (s.source or "").strip().lower(),
            ) == hit_key:
                return True
        return False

    def _build_online_result_card(self, hit: OnlineSongResult) -> QFrame:
        card = Card()
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(10)

        already_downloaded = self._is_online_hit_downloaded(hit)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)

        top_line = QHBoxLayout()
        top_line.setSpacing(8)
        title_lbl = QLabel(f"{hit.title}" + (f" — {hit.artist}" if hit.artist else ""))
        title_lbl.setStyleSheet("font-size: 13.5px; font-weight: 600; color: #F8FAFC; background: transparent;")
        top_line.addWidget(title_lbl)

        if hit.is_recommended:
            rec = QLabel("★ Nejlepší verze")
            rec.setObjectName("GifHintBadge")
            top_line.addWidget(rec)

        downloaded_badge = QLabel("✅ Tuto píseň už máte staženou")
        downloaded_badge.setStyleSheet(
            "background-color: rgba(34, 197, 94, 0.16); color: #86EFAC; border: 1px solid rgba(34, 197, 94, 0.4); "
            "border-radius: 6px; padding: 2px 8px; font-size: 11px; font-weight: 700;"
        )
        downloaded_badge.setVisible(already_downloaded)
        top_line.addWidget(downloaded_badge)
        top_line.addStretch()

        meta_parts = [hit.source]
        if hit.rating > 0:
            meta_parts.append(f"Hodnocení {hit.rating:.1f}/5 ({hit.votes}×)")
        meta_lbl = QLabel("  •  ".join(meta_parts))
        meta_lbl.setObjectName("MutedLabel")

        info_col.addLayout(top_line)
        info_col.addWidget(meta_lbl)

        btn_dl = QPushButton("✅ Staženo (stáhnout znovu)" if already_downloaded else "⬇️ Stáhnout do knihovny")
        btn_dl.setObjectName("PrimaryButton" if not already_downloaded else "")
        btn_dl.clicked.connect(
            lambda _c=False, h=hit, b=btn_dl, badge=downloaded_badge: self._download_online_song(
                h, b, copy_only=False, downloaded_badge=badge
            )
        )

        btn_copy = QPushButton("📋 Zkopírovat")
        btn_copy.clicked.connect(lambda _c=False, h=hit, b=btn_copy: self._download_online_song(h, b, copy_only=True))

        btn_open = QPushButton("🔗 Otevřít")
        btn_open.clicked.connect(lambda _c=False, u=hit.url: webbrowser.open(u))

        yt_query = f"{hit.artist} {hit.title}".strip()
        btn_yt = QPushButton("▶️ YouTube")
        btn_yt.setToolTip("Vyhledat a pustit písničku na YouTube")
        btn_yt.clicked.connect(
            lambda _c=False, q=yt_query: webbrowser.open(
                f"https://www.youtube.com/results?search_query={quote_plus(q)}"
            )
        )

        row.addLayout(info_col, 1)
        row.addWidget(btn_dl)
        row.addWidget(btn_copy)
        row.addWidget(btn_open)
        row.addWidget(btn_yt)
        return card

    def _download_online_song(
        self,
        hit: OnlineSongResult,
        btn: QPushButton,
        copy_only: bool,
        downloaded_badge: QLabel | None = None,
    ) -> None:
        if not copy_only and self._is_online_hit_downloaded(hit):
            confirm = QMessageBox.question(
                self,
                "Písnička už je v knihovně",
                f"Tuto píseň („{hit.title}“ — {hit.source}) už máte staženou v knihovně.\n\n"
                "Chcete ji přesto stáhnout znovu?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return

        orig_text = btn.text()
        btn.setEnabled(False)
        btn.setText("⏳ Stahuji…")
        self.online_status.setText(f"Stahuji „{hit.title}“ z {hit.source}…")

        worker = SimpleWorkerThread(download_song_chordpro, hit, parent=self)

        def _ok(payload: tuple[str, str]) -> None:
            chordpro, key = payload
            btn.setEnabled(True)
            if copy_only:
                btn.setText(orig_text)
                plain = render_chordpro_to_plain(chordpro, 0, self._notation)
                clip = QGuiApplication.clipboard()
                if clip:
                    clip.setText(plain)
                self.online_status.setText(f"📋 Text písničky „{hit.title}“ zkopírován do schránky!")
            else:
                saved = self.db.add_song(
                    title=hit.title,
                    artist=hit.artist,
                    content=chordpro,
                    key=key,
                    source=hit.source,
                    source_url=hit.url,
                )
                if self._active_folder_id is not None and saved.id is not None:
                    self.db.add_song_to_folder(saved.id, self._active_folder_id)
                self.refresh_library()
                if downloaded_badge is not None:
                    downloaded_badge.setVisible(True)
                btn.setText("✅ Staženo (stáhnout znovu)")
                btn.setObjectName("")
                btn.style().unpolish(btn)
                btn.style().polish(btn)
                self.online_status.setText(f"✅ Uloženo do knihovny: {saved.title} (tónina {saved.key})")
                if self.config.open_song_after_download:
                    self.open_song(saved)

        def _err(msg: str) -> None:
            btn.setEnabled(True)
            btn.setText(orig_text)
            self.online_status.setText(f"❌ Stažení selhalo: {msg}")
            QMessageBox.warning(self, "Chyba stahování písničky", msg)

        worker.finished_ok.connect(_ok)
        worker.failed.connect(_err)
        self._download_worker = worker
        worker.start()

    # ------------------------------------------------------------------
    # Song Viewer, Chord Diagrams, Autoscroller & Transposition
    # ------------------------------------------------------------------
    def open_song(self, song: SongRecord) -> None:
        self._stop_autoscroll()
        self._chord_popup.hide()
        self._current_song = song
        self.main_stack.setCurrentIndex(1)
        self._render_current_song()
        self._scroll_to_top()

    def _back_to_library(self) -> None:
        self._stop_autoscroll()
        self._chord_popup.hide()
        self.main_stack.setCurrentIndex(0)
        self._switch_subtab(0)
        self.refresh_library()

    def _edit_current_song_folders(self) -> None:
        if self._current_song:
            self._open_song_folders_dialog(self._current_song)

    @staticmethod
    def _set_toggle_active(btn: QPushButton, active: bool) -> None:
        btn.setProperty("active", "true" if active else "false")
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def _open_song_more_menu(self) -> None:
        if not self._current_song:
            return
        menu = QMenu(self)
        act_yt = menu.addAction("▶️ Otevřít na YouTube")
        act_src = None
        if self._current_song.source_url and self._current_song.source_url.startswith(("http://", "https://")):
            act_src = menu.addAction(f"🌐 Otevřít zdroj ({self._current_song.source or 'web'})")
        menu.addSeparator()
        act_copy = menu.addAction("📋 Kopírovat text s akordy")
        act_export = menu.addAction("💾 Exportovat do TXT")
        menu.addSeparator()
        act_delete = menu.addAction("🗑️ Smazat písničku")

        pos = self.btn_more_song.mapToGlobal(QPoint(0, self.btn_more_song.height() + 4))
        chosen = menu.exec(pos)
        if chosen == act_yt:
            self._open_song_youtube()
        elif act_src is not None and chosen == act_src:
            self._open_song_source()
        elif chosen == act_copy:
            self._copy_current_song()
        elif chosen == act_export:
            self._export_current_song()
        elif chosen == act_delete:
            self._delete_current_song()

    def _update_detail_folders_button(self) -> None:
        if not self._current_song or self._current_song.id is None:
            self.btn_song_folders.setToolTip("Zařadit do složek")
            return
        f_ids = self.db.get_song_folder_ids(self._current_song.id)
        if f_ids:
            self.btn_song_folders.setToolTip(f"Zařadit do složek ({len(f_ids)})")
        else:
            self.btn_song_folders.setToolTip("Zařadit do složek")

    def _render_chord_strip(self, song: SongRecord) -> None:
        while self.chord_strip_layout.count() > 1:
            item = self.chord_strip_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        unique_chords = extract_unique_chords(song.content, song.transpose_offset, self._notation)
        if not unique_chords:
            self.chord_strip_scroll.setVisible(False)
            return

        for chord in unique_chords:
            lbl = QLabel()
            lbl.setPixmap(render_chord_diagram_pixmap(chord, notation=self._notation, width=106, height=126))
            lbl.setToolTip(f"Akord {chord}")
            lbl.setStyleSheet("background: transparent;")
            self.chord_strip_layout.insertWidget(self.chord_strip_layout.count() - 1, lbl)

        self.chord_strip_scroll.setVisible(self._show_chord_strip)

    def _toggle_chord_strip(self) -> None:
        self._show_chord_strip = not self._show_chord_strip
        self._set_toggle_active(self.btn_toggle_chords, self._show_chord_strip)
        if self._current_song:
            has_chords = self.chord_strip_layout.count() > 1
            self.chord_strip_scroll.setVisible(self._show_chord_strip and has_chords)

    def _on_chord_hovered(self, url: QUrl) -> None:
        if url.isEmpty() or url.scheme() != "chord":
            self._chord_popup.hide()
            return
        # Use raw path + unquote so URL-encoded '#' (%23) in G#, G#mi, F#m7 is preserved!
        chord_name = unquote(url.path(QUrl.ComponentFormattingOption.FullyEncoded)).strip()
        if chord_name:
            self._chord_popup.show_chord(chord_name, self._notation, QCursor.pos())

    def _open_song_youtube(self) -> None:
        if not self._current_song:
            return
        q = f"{self._current_song.artist} {self._current_song.title}".strip()
        webbrowser.open(f"https://www.youtube.com/results?search_query={quote_plus(q)}")

    def _open_song_source(self) -> None:
        if self._current_song and self._current_song.source_url:
            webbrowser.open(self._current_song.source_url)

    def _toggle_autoscroll_settings(self) -> None:
        self.autoscroll_settings_box.setVisible(not self.autoscroll_settings_box.isVisible())

    def _on_speed_changed(self, value: int) -> None:
        self.lbl_speed_val.setText(str(value))

    def _scroll_to_top(self) -> None:
        self.song_viewer.verticalScrollBar().setValue(0)
        self._autoscroll_pos = 0.0
        self._autoscroll_last_bar_val = 0

    def _toggle_autoscroll(self) -> None:
        if self._autoscroll_active or self._countdown_timer.isActive():
            self._stop_autoscroll()
            return

        delay = int(self.delay_combo.currentData() or 0)
        if delay > 0:
            self._countdown_remaining = delay
            self.btn_autoscroll.setText(f"⏳ {delay} s…")
            self._set_toggle_active(self.btn_autoscroll, True)
            self._countdown_timer.start()
        else:
            self._start_autoscroll_now()

    def _on_countdown_tick(self) -> None:
        self._countdown_remaining -= 1
        if self._countdown_remaining <= 0:
            self._countdown_timer.stop()
            self._start_autoscroll_now()
        else:
            self.btn_autoscroll.setText(f"⏳ {self._countdown_remaining} s…")

    def _start_autoscroll_now(self) -> None:
        bar = self.song_viewer.verticalScrollBar()
        self._autoscroll_active = True
        self._autoscroll_pos = float(bar.value())
        self._autoscroll_last_bar_val = bar.value()
        self._autoscroll_ramp_elapsed = 0.0
        self._autoscroll_elapsed.restart()
        self.btn_autoscroll.setText("⏸ Pauza")
        self._set_toggle_active(self.btn_autoscroll, True)
        self._autoscroll_timer.start()

    def _stop_autoscroll(self) -> None:
        self._countdown_timer.stop()
        self._autoscroll_timer.stop()
        self._autoscroll_active = False
        self._countdown_remaining = 0
        self.btn_autoscroll.setText("▶ Posuv")
        self._set_toggle_active(self.btn_autoscroll, False)

    def _on_manual_scroll(self) -> None:
        self._chord_popup.hide()
        bar = self.song_viewer.verticalScrollBar()
        self._autoscroll_pos = float(bar.value())
        self._autoscroll_last_bar_val = bar.value()
        if self._autoscroll_active and self.chk_pause_on_wheel.isChecked():
            self._stop_autoscroll()

    @staticmethod
    def autoscroll_px_per_sec(speed: int) -> float:
        """Smooth perceptual speed curve: 8 px/s (speed 1) up to ~121 px/s (speed 20)."""
        s = max(1, min(20, int(speed)))
        return 8.0 + (s - 1) * 3.5 + ((s - 1) ** 2) * 0.13

    def _on_autoscroll_tick(self) -> None:
        bar = self.song_viewer.verticalScrollBar()
        cur_val = bar.value()
        if cur_val >= bar.maximum():
            if self.chk_stop_at_end.isChecked():
                self._stop_autoscroll()
            return

        # Re-sync if user manually dragged the scrollbar thumb
        if abs(cur_val - self._autoscroll_last_bar_val) > 2:
            self._autoscroll_pos = float(cur_val)
            self._autoscroll_last_bar_val = cur_val

        dt = self._autoscroll_elapsed.nsecsElapsed() / 1_000_000_000.0
        self._autoscroll_elapsed.restart()
        # Clamp dt to prevent sudden jumps after window minimize/stall
        dt = min(max(dt, 0.001), 0.05)

        # Gentle 0.45s ease-in ramp so starting autoposun glides instead of snapping
        self._autoscroll_ramp_elapsed += dt
        ramp = min(1.0, self._autoscroll_ramp_elapsed / 0.45)
        ease = ramp * (2.0 - ramp)  # quadratic ease-out ramp

        px_per_sec = self.autoscroll_px_per_sec(self.speed_slider.value())
        self._autoscroll_pos += px_per_sec * dt * ease
        target_val = min(bar.maximum(), int(round(self._autoscroll_pos)))
        if target_val != cur_val:
            bar.setValue(target_val)
            self._autoscroll_last_bar_val = target_val

    def hideEvent(self, event) -> None:  # noqa: N802
        self._stop_autoscroll()
        self._chord_popup.hide()
        super().hideEvent(event)

    def _render_current_song(self) -> None:
        song = self._current_song
        if not song:
            return
        # Preserve vertical scroll position when transposing or resizing font
        saved_scroll = self.song_viewer.verticalScrollBar().value()

        self._update_detail_folders_button()

        offset = song.transpose_offset
        sign = f"+{offset}" if offset > 0 else str(offset)

        # Show actual resulting key directly inside inline segmented stepper (e.g. "Ami" or "Hmi (+2)")
        if song.key and song.key != "—":
            transposed_key = transpose_chord(song.key, offset, self._notation)
            self.lbl_tr_val.setText(f"{transposed_key} ({sign})" if offset != 0 else transposed_key)
        else:
            self.lbl_tr_val.setText(sign)
        self.btn_tr_reset.setVisible(offset != 0)

        self.lbl_font_val.setText(str(self._font_size))
        self.btn_notation_toggle.setText("H" if self._notation == "cz" else "B")
        self._set_toggle_active(self.btn_notation_toggle, self._notation == "cz")
        self._set_toggle_active(self.btn_toggle_chords, self._show_chord_strip)

        header_txt = song.title + (f"  —  {song.artist}" if song.artist else "")
        self.detail_title_lbl.setText(header_txt)

        self._render_chord_strip(song)

        html_doc = render_chordpro_to_html(
            song.content,
            transpose_offset=offset,
            notation=self._notation,
            font_size=self._font_size,
        )
        self.song_viewer.setHtml(html_doc)
        self.song_viewer.verticalScrollBar().setValue(saved_scroll)

    def _change_transpose(self, delta: int) -> None:
        if not self._current_song:
            return
        new_off = self._current_song.transpose_offset + delta
        if new_off > 11:
            new_off -= 12
        elif new_off < -11:
            new_off += 12
        self._set_transpose(new_off)

    def _set_transpose(self, offset: int) -> None:
        if not self._current_song:
            return
        self._current_song.transpose_offset = offset
        if self._current_song.id is not None:
            self.db.update_transpose(self._current_song.id, offset)
        self._render_current_song()

    def _toggle_notation(self) -> None:
        self._notation = "intl" if self._notation == "cz" else "cz"
        self._render_current_song()

    def _change_font(self, delta: int) -> None:
        self._font_size = max(10, min(28, self._font_size + delta))
        self._render_current_song()

    def _edit_current_song(self) -> None:
        if not self._current_song or self._current_song.id is None:
            return
        dlg = SongEditorDialog(song=self._current_song, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            title, artist, key, content = dlg.get_values()
            updated = self.db.update_song(
                self._current_song.id,
                title=title,
                artist=artist,
                content=content,
                key=key,
                transpose_offset=self._current_song.transpose_offset,
            )
            if updated:
                self._current_song = updated
                self._render_current_song()

    def _copy_current_song(self) -> None:
        if not self._current_song:
            return
        plain = render_chordpro_to_plain(
            self._current_song.content,
            self._current_song.transpose_offset,
            self._notation,
        )
        header = f"{self._current_song.title}" + (f" - {self._current_song.artist}" if self._current_song.artist else "")
        clip = QGuiApplication.clipboard()
        if clip:
            clip.setText(f"{header}\n\n{plain}")
        QMessageBox.information(self, "Zkopírováno", "Text písničky s aktuálně transponovanými akordy byl zkopírován do schránky.")

    def _export_current_song(self) -> None:
        if not self._current_song:
            return
        default_name = sanitize_filename(
            f"{self._current_song.artist} - {self._current_song.title}"
            if self._current_song.artist
            else self._current_song.title
        )
        target, _ = QFileDialog.getSaveFileName(
            self,
            "Exportovat písničku (.txt)",
            str(self.config.output_path / f"{default_name}.txt"),
            "Textový soubor (*.txt)",
        )
        if not target:
            return
        plain = render_chordpro_to_plain(
            self._current_song.content,
            self._current_song.transpose_offset,
            self._notation,
        )
        header = f"{self._current_song.title}" + (f" - {self._current_song.artist}" if self._current_song.artist else "")
        Path(target).write_text(f"{header}\n\n{plain}\n", encoding="utf-8")
        QMessageBox.information(self, "Export hotov", f"Písnička byla uložena do:\n{target}")

    def _print_current_song(self) -> None:
        if not self._current_song:
            return
        song = self._current_song
        base_name = sanitize_filename(
            f"{song.artist} - {song.title}" if song.artist else song.title
        )
        pdf_path = self.config.output_path / f"{base_name}.pdf"
        try:
            export_song_to_pdf(song, pdf_path, notation=self._notation)
        except Exception as exc:
            QMessageBox.critical(self, "Chyba přípravy tisku", f"Nepodařilo se vytvořit tiskové PDF:\n{exc}")
            return

        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(pdf_path.resolve())))
        if not opened:
            QMessageBox.information(
                self,
                "PDF připraveno k tisku",
                f"Tiskové PDF bylo uloženo do:\n{pdf_path}",
            )

    def _delete_current_song(self) -> None:
        if not self._current_song or self._current_song.id is None:
            return
        confirm = QMessageBox.question(
            self,
            "Smazat písničku",
            f"Opravdu chcete smazat písničku „{self._current_song.title}“ ze Zpěvníku?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.db.delete_song(self._current_song.id)
            self._current_song = None
            self._back_to_library()

    def _open_sync_dialog(self) -> None:
        from zpevnik.ui.sync_dialog import SyncTransferDialog

        dlg = SyncTransferDialog(self.db, self.config, parent=self)
        dlg.library_changed.connect(self.refresh_library)
        dlg.exec()

