"""Main application window with sidebar navigation and 1-click Update workflow."""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from version import APP_NAME, APP_VERSION
from zpevnik.config import AppConfig
from zpevnik.core.updater import (
    UpdateApplyResult,
    UpdateCheckResult,
    apply_update,
    check_for_updates,
    relaunch_application,
)
from zpevnik.ui.pages.library_page import LibraryPage
from zpevnik.ui.pages.settings_page import SettingsPage
from zpevnik.ui.pages.songbook_page import SongBookPage
from zpevnik.ui.pages.transfer_page import TransferPage
from zpevnik.ui.widgets import SimpleWorkerThread
from zpevnik.utils.file_utils import get_asset_path, open_folder


class UpdateDialog(QDialog):
    """Interactive one-click Update modal showing changelog and live update progress."""

    def __init__(
        self,
        config: AppConfig,
        preloaded_check: UpdateCheckResult | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self._check_result: UpdateCheckResult | None = preloaded_check
        self._worker: SimpleWorkerThread | None = None
        self.setWindowTitle(f"{APP_NAME} — Aktualizace")
        self.setMinimumWidth(480)
        self._setup_ui()

        if preloaded_check is not None:
            self._render_check_result(preloaded_check)
        else:
            self._run_check()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        self.header_lbl = QLabel("🔄 Kontroluji aktualizace…")
        self.header_lbl.setStyleSheet("font-size: 16px; font-weight: 700; color: #F8FAFC;")

        self.detail_lbl = QLabel("Připojuji se k GitHubu…")
        self.detail_lbl.setObjectName("MutedLabel")
        self.detail_lbl.setWordWrap(True)

        self.changelog_box = QTextEdit()
        self.changelog_box.setReadOnly(True)
        self.changelog_box.setMaximumHeight(160)
        self.changelog_box.setVisible(False)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)  # indeterminate while working
        self.progress.setVisible(False)

        btn_row = QHBoxLayout()
        self.btn_recheck = QPushButton("Zkontrolovat znovu")
        self.btn_recheck.clicked.connect(self._run_check)

        self.btn_apply = QPushButton("⬇️ Aktualizovat a restartovat")
        self.btn_apply.setObjectName("PrimaryButton")
        self.btn_apply.setVisible(False)
        self.btn_apply.clicked.connect(self._run_apply)

        self.btn_close = QPushButton("Zavřít")
        self.btn_close.clicked.connect(self.reject)

        btn_row.addWidget(self.btn_recheck)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_apply)
        btn_row.addWidget(self.btn_close)

        layout.addWidget(self.header_lbl)
        layout.addWidget(self.detail_lbl)
        layout.addWidget(self.changelog_box)
        layout.addWidget(self.progress)
        layout.addLayout(btn_row)

    def _run_check(self) -> None:
        self.header_lbl.setText("🔄 Kontroluji aktualizace…")
        self.detail_lbl.setText("Hledám nové verze na GitHubu…")
        self.changelog_box.setVisible(False)
        self.btn_apply.setVisible(False)
        self.btn_recheck.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress.setVisible(True)

        self._worker = SimpleWorkerThread(check_for_updates, self.config.github_token, parent=self)
        self._worker.finished_ok.connect(self._render_check_result)
        self._worker.failed.connect(self._on_error)
        self._worker.start()

    def _render_check_result(self, result: UpdateCheckResult) -> None:
        self._check_result = result
        self.progress.setVisible(False)
        self.btn_recheck.setEnabled(True)

        if result.error:
            self.header_lbl.setText("⚠️ Kontrola aktualizací selhala")
            self.detail_lbl.setText(f"{result.summary}\n\nDetail: {result.error}")
            self.btn_apply.setVisible(False)
            return

        if result.auth_required:
            self.header_lbl.setText("🔒 Vyžadováno přihlášení k soukromému repozitáři")
            self.detail_lbl.setText(result.summary)
            self.btn_apply.setVisible(False)
            return

        if result.has_update:
            self.header_lbl.setText("🚀 Je dostupná nová aktualizace!")
            self.detail_lbl.setText(
                f"Aktuální verze: {result.current_version}  →  Nová verze: {result.latest_version}\n"
                f"{result.summary}"
            )
            if result.changelog:
                self.changelog_box.setPlainText(result.changelog)
                self.changelog_box.setVisible(True)
            self.btn_apply.setVisible(True)
        else:
            self.header_lbl.setText("✅ Aplikace je aktuální")
            self.detail_lbl.setText(f"Verze: {result.current_version}\n{result.summary}")
            self.btn_apply.setVisible(False)

    def _run_apply(self) -> None:
        if not self._check_result:
            return
        self.btn_apply.setEnabled(False)
        self.btn_recheck.setEnabled(False)
        self.btn_close.setEnabled(False)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.header_lbl.setText("⬇️ Probíhá aktualizace…")
        self.detail_lbl.setText("Stahuji a instaluji nejnovější verzi…")

        from zpevnik.ui.widgets import WorkerThread

        def _apply_wrapper(progress_cb=None, cancel_event=None):
            return apply_update(
                self._check_result,
                github_token=self.config.github_token,
                progress_cb=progress_cb,
            )

        self._worker = WorkerThread(_apply_wrapper, parent=self)
        self._worker.progress.connect(self._on_apply_progress)
        self._worker.finished_ok.connect(self._on_apply_finished)
        self._worker.failed.connect(self._on_error)
        self._worker.start()

    def _on_apply_progress(self, pct: float, msg: str) -> None:
        self.progress.setValue(int(max(0, min(100, pct))))
        self.detail_lbl.setText(msg)

    def _on_apply_finished(self, result: UpdateApplyResult) -> None:
        self.progress.setVisible(False)
        self.btn_close.setEnabled(True)

        if not result.success:
            self.header_lbl.setText("❌ Aktualizace selhala")
            self.detail_lbl.setText(result.message)
            self.btn_apply.setEnabled(True)
            self.btn_recheck.setEnabled(True)
            return

        self.header_lbl.setText("✅ Aktualizace dokončena!")
        self.detail_lbl.setText(result.message)
        if result.needs_restart:
            if not result.launched_external_updater:
                QMessageBox.information(self, "Aktualizace hotova", result.message)
                relaunch_application()
            QApplication.quit()

    def _on_error(self, err: str) -> None:
        self.progress.setVisible(False)
        self.btn_recheck.setEnabled(True)
        self.btn_apply.setEnabled(True)
        self.btn_close.setEnabled(True)
        self.header_lbl.setText("❌ Chyba")
        self.detail_lbl.setText(err)


# Top section: Zpěvník
TOOL_MENU_ITEMS: list[tuple[str, str, str, int]] = [
    ("songbook", "🎸", "Zpěvník", 0),
]

# Bottom section: always pinned at the bottom above Output & Updates
BOTTOM_MENU_ITEMS: list[tuple[str, str, str, int]] = [
    ("transfer", "🔄", "Import / Export", 1),
    ("library", "🗂️", "Knihovna", 2),
    ("settings", "⚙️", "Nastavení", 3),
]

SIDEBAR_EXPANDED_WIDTH = 248
SIDEBAR_COLLAPSED_WIDTH = 68


def load_menu_icon(key: str) -> QIcon | None:
    """Load an optional custom PNG icon from assets/icons/<key>.png if present."""
    png_path = get_asset_path(f"icons/{key}.png")
    if png_path.is_file():
        icon = QIcon(str(png_path))
        if not icon.isNull():
            return icon
    return None


def _make_logo_pixmap(size: int) -> QPixmap | None:
    png_path = get_asset_path("icon.png")
    if png_path.is_file():
        pix = QPixmap(str(png_path))
        if not pix.isNull():
            return pix.scaled(
                size,
                size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
    return None


class MainWindow(QMainWindow):
    """Primary Zpěvník window with collapsible sidebar navigation and 1-click Update button."""

    def __init__(self, config: AppConfig | None = None, check_updates_on_start: bool = True) -> None:
        super().__init__()
        self.config = config or AppConfig.load()
        self._nav_buttons: list[QPushButton] = []
        self._bg_update_worker: SimpleWorkerThread | None = None
        self._cached_update_check: UpdateCheckResult | None = None
        self._sidebar_collapsed: bool = bool(self.config.sidebar_collapsed)
        self._update_available: bool = False
        self._win32_hicons: list[int] = []

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self._apply_window_icon()
        self.resize(1080, 740)
        self.setMinimumSize(520, 560)
        self._setup_ui()

        if sys.platform == "win32":
            QTimer.singleShot(200, self._apply_win32_taskbar_icon)

        if check_updates_on_start and self.config.auto_check_updates:
            QTimer.singleShot(1200, self._background_update_check)

    def _apply_window_icon(self) -> None:
        ico = get_asset_path("icon.ico")
        png = get_asset_path("icon.png")
        icon = QIcon()
        if ico.is_file():
            icon = QIcon(str(ico))
        if png.is_file():
            icon.addFile(str(png))
        if not icon.isNull():
            self.setWindowIcon(icon)

    def _apply_win32_taskbar_icon(self) -> None:
        """Explicitly set WM_SETICON (ICON_SMALL & ICON_BIG) on the native Win32 HWND for Windows Taskbar."""
        if sys.platform != "win32":
            return
        ico = get_asset_path("icon.ico")
        if not ico.is_file():
            return
        try:
            user32 = ctypes.windll.user32
            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x00000010
            LR_DEFAULTSIZE = 0x00000040
            WM_SETICON = 0x0080
            ICON_SMALL = 0
            ICON_BIG = 1

            hwnd = int(self.winId())
            if not hwnd:
                return

            ico_str = str(ico.resolve())
            hicon_big = user32.LoadImageW(None, ico_str, IMAGE_ICON, 256, 256, LR_LOADFROMFILE)
            if not hicon_big:
                hicon_big = user32.LoadImageW(None, ico_str, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            hicon_small = user32.LoadImageW(None, ico_str, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
            if not hicon_small:
                hicon_small = hicon_big

            if hicon_big:
                self._win32_hicons.append(hicon_big)
                user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)
            if hicon_small:
                self._win32_hicons.append(hicon_small)
                user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
        except Exception:
            pass

    def _setup_ui(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- Sidebar ---
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sb_layout = QVBoxLayout(self.sidebar)
        self.sb_layout.setContentsMargins(12, 16, 12, 14)
        self.sb_layout.setSpacing(6)

        # --- Expanded Header: [Logo 32x32] [Zpěvník / v1.0.0] [Stretch] [◀] ---
        self.header_expanded = QWidget()
        self.header_expanded.setStyleSheet("background: transparent;")
        exp_row = QHBoxLayout(self.header_expanded)
        exp_row.setContentsMargins(2, 0, 0, 10)
        exp_row.setSpacing(10)

        self.brand_icon_lbl = QLabel()
        self.brand_icon_lbl.setFixedSize(32, 32)
        self.brand_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.brand_icon_lbl.setStyleSheet("background: transparent;")
        pix32 = _make_logo_pixmap(32)
        if pix32 is not None:
            self.brand_icon_lbl.setPixmap(pix32)

        brand_text_col = QVBoxLayout()
        brand_text_col.setContentsMargins(0, 0, 0, 0)
        brand_text_col.setSpacing(2)

        self.brand_lbl = QLabel(APP_NAME)
        self.brand_lbl.setObjectName("BrandTitle")

        self.version_badge = QLabel(f"v{APP_VERSION}")
        self.version_badge.setObjectName("VersionBadge")
        self.version_badge.setFixedHeight(20)
        ver_row = QHBoxLayout()
        ver_row.setContentsMargins(0, 0, 0, 0)
        ver_row.addWidget(self.version_badge)
        ver_row.addStretch()

        brand_text_col.addWidget(self.brand_lbl)
        brand_text_col.addLayout(ver_row)

        self.btn_collapse = QPushButton("◀")
        self.btn_collapse.setObjectName("SidebarToggle")
        self.btn_collapse.setFixedSize(30, 30)
        self.btn_collapse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_collapse.setToolTip("Sbalit menu na ikonky")
        self.btn_collapse.clicked.connect(self.toggle_sidebar)

        exp_row.addWidget(self.brand_icon_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        exp_row.addLayout(brand_text_col, 1)
        exp_row.addWidget(self.btn_collapse, 0, Qt.AlignmentFlag.AlignTop)

        # --- Collapsed Header: [Logo 32x32 centered] -> [☰ centered below] ---
        self.header_collapsed = QWidget()
        self.header_collapsed.setStyleSheet("background: transparent;")
        col_layout = QVBoxLayout(self.header_collapsed)
        col_layout.setContentsMargins(0, 0, 0, 8)
        col_layout.setSpacing(8)
        col_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self.collapsed_icon_lbl = QLabel()
        self.collapsed_icon_lbl.setFixedSize(32, 32)
        self.collapsed_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.collapsed_icon_lbl.setStyleSheet("background: transparent;")
        if pix32 is not None:
            self.collapsed_icon_lbl.setPixmap(pix32)

        self.btn_expand = QPushButton("☰")
        self.btn_expand.setObjectName("SidebarToggle")
        self.btn_expand.setFixedSize(44, 34)
        self.btn_expand.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_expand.setToolTip("Rozbalit menu")
        self.btn_expand.clicked.connect(self.toggle_sidebar)

        col_layout.addWidget(self.collapsed_icon_lbl, 0, Qt.AlignmentFlag.AlignHCenter)
        col_layout.addWidget(self.btn_expand, 0, Qt.AlignmentFlag.AlignHCenter)

        self.sb_layout.addWidget(self.header_expanded)
        self.sb_layout.addWidget(self.header_collapsed)

        # Top navigation buttons
        for icon_key, emoji, label, idx in TOOL_MENU_ITEMS:
            btn = QPushButton()
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(label)
            btn.setProperty("icon_key", icon_key)
            btn.setProperty("emoji", emoji)
            btn.setProperty("label_text", label)
            btn.setProperty("page_index", idx)
            btn.clicked.connect(lambda _checked=False, i=idx: self.switch_page(i))
            self._nav_buttons.append(btn)
            self.sb_layout.addWidget(btn)

        self.sb_layout.addStretch()

        # Subtle divider separating Zpěvník from bottom-pinned Knihovna & Nastavení
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: #242B3D; border: none; margin: 4px 2px;")
        self.sb_layout.addWidget(divider)

        # Bottom-pinned navigation buttons (Knihovna & Nastavení always stay at the bottom)
        for icon_key, emoji, label, idx in BOTTOM_MENU_ITEMS:
            btn = QPushButton()
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(label)
            btn.setProperty("icon_key", icon_key)
            btn.setProperty("emoji", emoji)
            btn.setProperty("label_text", label)
            btn.setProperty("page_index", idx)
            btn.clicked.connect(lambda _checked=False, i=idx: self.switch_page(i))
            self._nav_buttons.append(btn)
            self.sb_layout.addWidget(btn)

        # Quick open output folder button (strictly opens folder in Explorer, never relaunches .exe)
        self.btn_output = QPushButton()
        self.btn_output.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_output.setToolTip("Otevřít složku výstupů ve Windows")
        self.btn_output.clicked.connect(lambda: open_folder(self.config.output_path))
        self.sb_layout.addWidget(self.btn_output)

        # Prominent 1-Click Update Button
        self.btn_update = QPushButton()
        self.btn_update.setObjectName("UpdateButton")
        self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update.setToolTip("Zkontrolovat a jedním kliknutím aktualizovat aplikaci z GitHubu")
        self.btn_update.clicked.connect(self.open_update_dialog)
        self.sb_layout.addWidget(self.btn_update)

        # --- Pages stack (indices match TOOL_MENU_ITEMS + BOTTOM_MENU_ITEMS) ---
        self.stack = QStackedWidget()
        self.songbook_page = SongBookPage(self.config)
        self.transfer_page = TransferPage(self.songbook_page.db, self.config)
        self.library_page = LibraryPage(self.config)
        self.settings_page = SettingsPage(self.config)
        self.transfer_page.library_changed.connect(self.songbook_page.refresh_library)
        self.settings_page.request_update_check.connect(self.open_update_dialog)
        self.library_page.output_dir_changed.connect(self.settings_page.sync_output_dir)
        self.settings_page.output_dir_changed.connect(lambda _p: self.library_page.refresh())

        self.stack.addWidget(self.songbook_page)    # 0
        self.stack.addWidget(self.transfer_page)    # 1
        self.stack.addWidget(self.library_page)     # 2
        self.stack.addWidget(self.settings_page)    # 3

        root.addWidget(self.sidebar)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self._apply_sidebar_state()
        self.switch_page(0)

    def _style_icon_button(self, btn: QPushButton, icon_key: str, emoji: str, label: str, collapsed: bool) -> None:
        custom_icon = load_menu_icon(icon_key)
        if custom_icon is not None:
            btn.setIcon(custom_icon)
            ico_px = 24 if collapsed else 22
            btn.setIconSize(QSize(ico_px, ico_px))
            btn.setText("" if collapsed else f"  {label}")
        else:
            btn.setIcon(QIcon())
            btn.setText(emoji if collapsed else f"{emoji}  {label}")

    def toggle_sidebar(self) -> None:
        self._sidebar_collapsed = not self._sidebar_collapsed
        self.config.sidebar_collapsed = self._sidebar_collapsed
        self.config.save()
        self._apply_sidebar_state()

    def _apply_sidebar_state(self) -> None:
        collapsed = self._sidebar_collapsed
        self.sidebar.setFixedWidth(SIDEBAR_COLLAPSED_WIDTH if collapsed else SIDEBAR_EXPANDED_WIDTH)
        self.sb_layout.setContentsMargins(10 if collapsed else 12, 16, 10 if collapsed else 12, 14)

        self.header_expanded.setVisible(not collapsed)
        self.header_collapsed.setVisible(collapsed)

        for btn in self._nav_buttons:
            icon_key = str(btn.property("icon_key") or "")
            emoji = str(btn.property("emoji") or "")
            label = str(btn.property("label_text") or "")
            self._style_icon_button(btn, icon_key, emoji, label, collapsed)
            btn.setProperty("collapsed", "true" if collapsed else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        self._style_icon_button(self.btn_output, "output", "📁", "Otevřít výstupy", collapsed)
        self._refresh_update_button_text()

    def _refresh_update_button_text(self) -> None:
        collapsed = self._sidebar_collapsed
        if self._update_available:
            self._style_icon_button(self.btn_update, "update", "🚀", "Nová aktualizace!", collapsed)
            self.btn_update.setToolTip("Nová aktualizace je k dispozici — klikněte pro instalaci")
        else:
            self._style_icon_button(self.btn_update, "update", "🔄", "Aktualizace", collapsed)
            self.btn_update.setToolTip("Zkontrolovat a jedním kliknutím aktualizovat aplikaci z GitHubu")

    def switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for btn in self._nav_buttons:
            is_active = btn.property("page_index") == index
            btn.setProperty("active", "true" if is_active else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 0:
            self.songbook_page.refresh_library()
        elif index == 2:
            self.library_page.refresh()

    def _background_update_check(self) -> None:
        self._bg_update_worker = SimpleWorkerThread(check_for_updates, self.config.github_token, parent=self)
        self._bg_update_worker.finished_ok.connect(self._on_bg_update_checked)
        self._bg_update_worker.start()

    def _on_bg_update_checked(self, result: UpdateCheckResult) -> None:
        self._cached_update_check = result
        if result.has_update:
            self._update_available = True
            self._refresh_update_button_text()
            self.btn_update.setProperty("available", "true")
            self.btn_update.style().unpolish(self.btn_update)
            self.btn_update.style().polish(self.btn_update)

    def open_update_dialog(self) -> None:
        preloaded = self._cached_update_check if (self._cached_update_check and self._cached_update_check.has_update) else None
        dialog = UpdateDialog(self.config, preloaded_check=preloaded, parent=self)
        dialog.exec()
        self._cached_update_check = None
