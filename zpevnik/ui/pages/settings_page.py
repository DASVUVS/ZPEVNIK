"""Settings & Update management page."""

from __future__ import annotations

import sys

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from version import APP_VERSION, BUILD_DATE, BUILD_SHORT_SHA, GITHUB_REPO_URL
from zpevnik.config import AppConfig
from zpevnik.core.updater import is_git_installation
from zpevnik.ui.widgets import Card
from zpevnik.utils.file_utils import open_folder


class SettingsPage(QWidget):
    """Application settings and update controls."""

    request_update_check = Signal()
    output_dir_changed = Signal(str)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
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

        title = QLabel("Nastavení")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Konfigurace výstupní složky a automatických aktualizací.")
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # --- Output folder card ---
        out_card = Card()
        out_layout = QVBoxLayout(out_card)
        out_layout.setContentsMargins(16, 14, 16, 14)
        out_layout.setSpacing(10)

        lbl_out = QLabel("📁 Výstupní složka pro exportované písničky (PDF / TXT)")
        lbl_out.setObjectName("SectionLabel")
        out_layout.addWidget(lbl_out)

        out_row = QHBoxLayout()
        self.output_dir_input = QLineEdit(self.config.output_dir)
        btn_browse_out = QPushButton("Změnit složku…")
        btn_browse_out.clicked.connect(self._browse_output_dir)
        btn_open_out = QPushButton("Otevřít")
        btn_open_out.clicked.connect(lambda: open_folder(self.config.output_path))
        out_row.addWidget(self.output_dir_input, 1)
        out_row.addWidget(btn_browse_out)
        out_row.addWidget(btn_open_out)
        out_layout.addLayout(out_row)

        self.auto_open_check = QCheckBox("Po dokončení exportu automaticky otevřít složku se souborem")
        self.auto_open_check.setChecked(self.config.open_folder_after_done)
        out_layout.addWidget(self.auto_open_check)

        self.auto_open_song_check = QCheckBox("Po stažení písničky z online vyhledávání ji rovnou otevřít (jinak zůstat ve vyhledávání)")
        self.auto_open_song_check.setChecked(self.config.open_song_after_download)
        out_layout.addWidget(self.auto_open_song_check)
        root.addWidget(out_card)

        # --- Updates card ---
        upd_card = Card()
        upd_layout = QVBoxLayout(upd_card)
        upd_layout.setContentsMargins(16, 14, 16, 14)
        upd_layout.setSpacing(10)

        is_exe = getattr(sys, "frozen", False)
        install_mode = (
            "Samostatný Zpevnik.exe (GitHub Releases: latest)"
            if is_exe
            else ("Git repozitář (vývojový režim)" if is_git_installation() else "Přenosná složka")
        )

        ver_extra = f" ({BUILD_SHORT_SHA})" if BUILD_SHORT_SHA and BUILD_SHORT_SHA != "dev" else ""
        date_extra = f"  •  Sestaveno: {BUILD_DATE}" if BUILD_DATE else ""
        lbl_upd = QLabel(f"🔄 Aktualizace aplikace — v{APP_VERSION}{ver_extra}")
        lbl_upd.setObjectName("SectionLabel")
        lbl_mode = QLabel(f"Režim: {install_mode}{date_extra}\nRepozitář: {GITHUB_REPO_URL}")
        lbl_mode.setObjectName("MutedLabel")
        lbl_mode.setWordWrap(True)

        self.auto_update_check = QCheckBox("Automaticky kontrolovat aktualizace po spuštění aplikace")
        self.auto_update_check.setChecked(self.config.auto_check_updates)

        lbl_tok = QLabel("GitHub Token (volitelné — nutné pouze pokud je repozitář na GitHubu soukromý / Private):")
        lbl_tok.setObjectName("MutedLabel")
        self.token_input = QLineEdit(self.config.github_token)
        self.token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_input.setPlaceholderText("ghp_… (pro veřejný repozitář nechte prázdné)")

        upd_btn_row = QHBoxLayout()
        self.btn_check_update = QPushButton("🔄 Zkontrolovat a aktualizovat aplikaci")
        self.btn_check_update.setObjectName("PrimaryButton")
        self.btn_check_update.clicked.connect(self.request_update_check.emit)

        upd_btn_row.addWidget(self.btn_check_update)
        upd_btn_row.addStretch()

        upd_layout.addWidget(lbl_upd)
        upd_layout.addWidget(lbl_mode)
        upd_layout.addWidget(self.auto_update_check)
        upd_layout.addWidget(lbl_tok)
        upd_layout.addWidget(self.token_input)
        upd_layout.addLayout(upd_btn_row)
        root.addWidget(upd_card)

        # Save button
        save_row = QHBoxLayout()
        self.btn_save = QPushButton("💾 Uložit nastavení")
        self.btn_save.setObjectName("PrimaryButton")
        self.btn_save.clicked.connect(self._save_settings)
        self.save_status_lbl = QLabel("")
        self.save_status_lbl.setObjectName("StatusOk")
        save_row.addWidget(self.btn_save)
        save_row.addWidget(self.save_status_lbl)
        save_row.addStretch()
        root.addLayout(save_row)
        root.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def sync_output_dir(self, path: str | None = None) -> None:
        self.output_dir_input.setText(path or self.config.output_dir)

    def _browse_output_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Vybrat výstupní složku", self.output_dir_input.text())
        if chosen:
            self.output_dir_input.setText(chosen)
            self.config.output_dir = chosen
            self.config.save()
            self.output_dir_changed.emit(chosen)
            self.save_status_lbl.setText("✅ Výstupní složka změněna a uložena!")

    def _save_settings(self) -> None:
        out_dir = self.output_dir_input.text().strip()
        if out_dir:
            self.config.output_dir = out_dir
        self.config.open_folder_after_done = self.auto_open_check.isChecked()
        self.config.open_song_after_download = self.auto_open_song_check.isChecked()
        self.config.auto_check_updates = self.auto_update_check.isChecked()
        self.config.github_token = self.token_input.text().strip()
        self.config.save()
        if out_dir:
            self.output_dir_changed.emit(out_dir)
        self.save_status_lbl.setText("✅ Nastavení uloženo!")
