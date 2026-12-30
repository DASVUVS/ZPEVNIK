"""Import / Export sidebar page (JSON backup + encrypted 6-digit internet transfer code)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from zpevnik.config import AppConfig
from zpevnik.core.songbook_db import SongBookDB
from zpevnik.core.songbook_sync import (
    SyncImportStats,
    download_songbook_by_code,
    export_songbook_json_file,
    format_sync_code,
    import_songbook_dict,
    import_songbook_json_file,
    upload_songbook_by_code,
)
from zpevnik.ui.widgets import Card, SimpleWorkerThread
from zpevnik.utils.file_utils import get_asset_path

PWA_URL = "https://dasvuvs.github.io/ZPEVNIK/"


class TransferPage(QWidget):
    """Sidebar page for transferring the songbook between PC, Android, and iOS via 6-digit code or JSON file."""

    library_changed = Signal()

    def __init__(self, db: SongBookDB, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.config = config
        self._worker: SimpleWorkerThread | None = None
        self._last_code: str = ""
        self._setup_ui()

    def _setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        title = QLabel("Import / Export")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            f"Přeneste celý zpěvník (písničky, složky i transpozice) mezi PC, mobilem a tabletem.\n"
            f"Mobilní webová aplikace (Android / iOS): {PWA_URL}"
        )
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        subtitle.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(title)
        root.addWidget(subtitle)

        # --- Import merge mode card ---
        mode_card = Card()
        ml = QHBoxLayout(mode_card)
        ml.setContentsMargins(16, 12, 16, 12)
        ml.setSpacing(12)
        mode_lbl = QLabel("Režim při příjmu / importu:")
        mode_lbl.setStyleSheet("font-weight: 600; color: #E2E8F0; background: transparent;")
        self.import_mode_combo = QComboBox()
        self.import_mode_combo.addItem("Sloučit (přidat nové, zachovat stávající)", "merge")
        self.import_mode_combo.addItem("Nahradit celý zpěvník", "replace")
        ml.addWidget(mode_lbl)
        ml.addWidget(self.import_mode_combo, 1)
        root.addWidget(mode_card)

        # =====================================================================
        # CARD 1: 6-digit temporary internet code
        # =====================================================================
        code_card = Card()
        cl = QVBoxLayout(code_card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(12)

        lbl_code = QLabel("📡 Dočasný 6místný kód přes internet (funguje i mimo stejnou Wi-Fi)")
        lbl_code.setObjectName("SectionLabel")
        cl.addWidget(lbl_code)

        send_row = QHBoxLayout()
        send_row.setSpacing(10)
        self.btn_gen_code = QPushButton("📤 Odeslat zpěvník a vytvořit kód")
        self.btn_gen_code.setObjectName("PrimaryButton")
        self.btn_gen_code.clicked.connect(self._upload_with_code)

        self.btn_copy_code = QPushButton("Kopírovat kód")
        self.btn_copy_code.setIcon(QIcon(str(get_asset_path("icons/copy.png"))))
        self.btn_copy_code.setIconSize(QSize(16, 16))
        self.btn_copy_code.setVisible(False)
        self.btn_copy_code.clicked.connect(self._copy_generated_code)

        send_row.addWidget(self.btn_gen_code)
        send_row.addWidget(self.btn_copy_code)
        send_row.addStretch()
        cl.addLayout(send_row)

        # Fixed minimum height so all 6 digits are ALWAYS fully visible without clipping!
        self.generated_code_lbl = QLabel("")
        self.generated_code_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.generated_code_lbl.setMinimumHeight(76)
        self.generated_code_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.generated_code_lbl.setVisible(False)
        self.generated_code_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.generated_code_lbl.setStyleSheet(
            "background-color: #0B1220; border: 1px solid #38BDF8; border-radius: 10px; "
            "padding: 12px 18px; font-family: 'Cascadia Mono', 'Consolas', monospace; "
            "font-size: 32px; font-weight: 800; letter-spacing: 6px; color: #38BDF8;"
        )
        cl.addWidget(self.generated_code_lbl)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFixedHeight(1)
        sep.setStyleSheet("background-color: #242B3D; border: none; margin: 4px 0;")
        cl.addWidget(sep)

        recv_row = QHBoxLayout()
        recv_row.setSpacing(10)
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("Zadejte 6místný kód z jiného zařízení (např. 482 915)")
        self.code_input.setMaxLength(9)
        self.code_input.returnPressed.connect(self._download_with_code)

        self.btn_recv_code = QPushButton("📥 Přijmout z kódu")
        self.btn_recv_code.clicked.connect(self._download_with_code)

        recv_row.addWidget(self.code_input, 1)
        recv_row.addWidget(self.btn_recv_code)
        cl.addLayout(recv_row)

        self.code_status_lbl = QLabel("")
        self.code_status_lbl.setObjectName("MutedLabel")
        self.code_status_lbl.setWordWrap(True)
        cl.addWidget(self.code_status_lbl)

        root.addWidget(code_card)

        # =====================================================================
        # CARD 2: JSON File Export / Import
        # =====================================================================
        json_card = Card()
        jl = QVBoxLayout(json_card)
        jl.setContentsMargins(18, 16, 18, 16)
        jl.setSpacing(12)

        lbl_json = QLabel("💾 Soubor JSON (offline záloha a přenos kabelem / diskem / zprávou)")
        lbl_json.setObjectName("SectionLabel")
        jl.addWidget(lbl_json)

        json_row = QHBoxLayout()
        json_row.setSpacing(10)
        self.btn_export_json = QPushButton("Exportovat celý zpěvník (.json)")
        self.btn_export_json.setIcon(QIcon(str(get_asset_path("icons/export.png"))))
        self.btn_export_json.setIconSize(QSize(16, 16))
        self.btn_export_json.clicked.connect(self._export_json)

        self.btn_import_json = QPushButton("📂 Importovat ze souboru (.json)")
        self.btn_import_json.clicked.connect(self._import_json)

        json_row.addWidget(self.btn_export_json)
        json_row.addWidget(self.btn_import_json)
        json_row.addStretch()
        jl.addLayout(json_row)

        root.addWidget(json_card)
        root.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _set_busy(self, busy: bool, status_text: str = "") -> None:
        self.btn_gen_code.setEnabled(not busy)
        self.btn_recv_code.setEnabled(not busy)
        self.btn_export_json.setEnabled(not busy)
        self.btn_import_json.setEnabled(not busy)
        if status_text:
            self.code_status_lbl.setText(status_text)

    def _upload_with_code(self) -> None:
        self._set_busy(True, "🔒 Šifruji a odesílám zpěvník…")
        self.generated_code_lbl.setVisible(False)
        self.btn_copy_code.setVisible(False)

        self._worker = SimpleWorkerThread(upload_songbook_by_code, self.db, parent=self)
        self._worker.finished_ok.connect(self._on_upload_done)
        self._worker.failed.connect(self._on_sync_error)
        self._worker.start()

    def _on_upload_done(self, result: tuple[str, int, int]) -> None:
        code, song_count, folder_count = result
        self._last_code = code
        formatted = format_sync_code(code)
        self.generated_code_lbl.setText(formatted)
        self.generated_code_lbl.setVisible(True)
        self.generated_code_lbl.updateGeometry()
        self.btn_copy_code.setVisible(True)
        self._set_busy(
            False,
            f"✅ Odesláno {song_count} písniček a {folder_count} složek. "
            "Zadejte tento 6místný kód na druhém zařízení (platí 1 hodinu).",
        )

    def _copy_generated_code(self) -> None:
        if self._last_code:
            QGuiApplication.clipboard().setText(format_sync_code(self._last_code))
            self.code_status_lbl.setText("📋 Kód zkopírován do schránky.")

    def _download_with_code(self) -> None:
        raw_code = self.code_input.text().strip()
        if not raw_code:
            QMessageBox.information(self, "Zadejte kód", "Zadejte prosím 6místný přenosový kód.")
            return

        mode = str(self.import_mode_combo.currentData() or "merge")
        if mode == "replace":
            confirm = QMessageBox.question(
                self,
                "Nahradit celý zpěvník?",
                "Režim „Nahradit celý zpěvník“ smaže stávající písničky a složky a nahradí je staženými. Pokračovat?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return

        self._set_busy(True, "📥 Stahuji a dešifruji zpěvník z kódu…")
        self._worker = SimpleWorkerThread(download_songbook_by_code, raw_code, parent=self)
        self._worker.finished_ok.connect(lambda payload: self._on_download_done(payload, mode))
        self._worker.failed.connect(self._on_sync_error)
        self._worker.start()

    def _on_download_done(self, payload: dict, mode: str) -> None:
        try:
            stats = import_songbook_dict(self.db, payload, mode=mode)
        except Exception as exc:
            self._on_sync_error(str(exc))
            return

        self._set_busy(False, self._format_stats("Přenos z kódu dokončen!", stats))
        self.code_input.clear()
        self.library_changed.emit()

    def _on_sync_error(self, err: str) -> None:
        self._set_busy(False, f"❌ {err}")
        QMessageBox.warning(self, "Chyba přenosu", err)

    def _export_json(self) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d")
        default_file = str(self.config.output_path / f"zpevnik_zaloha_{stamp}.json")
        target, _ = QFileDialog.getSaveFileName(
            self,
            "Exportovat zpěvník do JSON",
            default_file,
            "Záloha Zpěvníku (*.json)",
        )
        if not target:
            return
        try:
            out_path = export_songbook_json_file(self.db, target)
            QMessageBox.information(
                self,
                "Export dokončen",
                f"Celý zpěvník byl úspěšně uložen do:\n{out_path}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Chyba exportu", str(exc))

    def _import_json(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Vybrat zálohu Zpěvníku (.json)",
            str(self.config.output_path),
            "Záloha Zpěvníku (*.json);;Vše (*.*)",
        )
        if not file_path:
            return

        mode = str(self.import_mode_combo.currentData() or "merge")
        if mode == "replace":
            confirm = QMessageBox.question(
                self,
                "Nahradit celý zpěvník?",
                "Opravdu chcete smazat stávající zpěvník a nahradit ho obsahem ze souboru JSON?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return

        try:
            stats = import_songbook_json_file(self.db, Path(file_path), mode=mode)
        except Exception as exc:
            QMessageBox.warning(self, "Chyba importu", str(exc))
            return

        msg = self._format_stats("Import ze souboru JSON dokončen!", stats)
        self.code_status_lbl.setText(msg)
        self.library_changed.emit()
        QMessageBox.information(self, "Import dokončen", msg)

    @staticmethod
    def _format_stats(header: str, stats: SyncImportStats) -> str:
        return (
            f"✅ {header}\n"
            f"Přidáno písniček: {stats.added_songs} • Aktualizováno: {stats.updated_songs} • "
            f"Beze změny: {stats.skipped_songs} • Nových složek: {stats.added_folders}"
        )
