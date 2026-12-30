"""Offscreen PySide6 GUI smoke tests for Zpěvník."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication

from zpevnik.config import AppConfig
from zpevnik.ui.main_window import MainWindow
from zpevnik.ui.theme import DARK_STYLESHEET
from zpevnik.ui.widgets import NoWheelChangeFilter


def test_main_window_and_pages_smoke(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_STYLESHEET)

    cfg = AppConfig(output_dir=str(tmp_path / "out"), auto_check_updates=False)
    win = MainWindow(config=cfg, check_updates_on_start=False)

    # Default page on startup is Zpěvník (index 0)
    assert win.stack.currentIndex() == 0

    # Switch across all 4 pages (Zpěvník, Import / Export, Knihovna, Nastavení)
    for idx in range(4):
        win.switch_page(idx)
        assert win.stack.currentIndex() == idx
    assert win.transfer_page.generated_code_lbl.minimumHeight() >= 70

    # Test NoWheelChangeFilter prevents wheel event from changing QComboBox selection
    wheel_filter = NoWheelChangeFilter(app)
    app.installEventFilter(wheel_filter)
    combo = win.library_page.sort_combo
    combo.setCurrentIndex(0)
    wheel_evt = QWheelEvent(
        QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False,
    )
    app.sendEvent(combo, wheel_evt)
    assert combo.currentIndex() == 0
    app.removeEventFilter(wheel_filter)

    # Test LibraryPage with real files in Grid & List views
    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), (0, 128, 255)).save(out_dir / "demo.png")
    (out_dir / "song.pdf").write_bytes(b"%PDF-1.4")
    win.library_page.refresh()
    assert len(win.library_page._visible_entries) == 2
    win.library_page._set_view_mode("list")
    assert win.library_page.table.rowCount() == 2
    win.library_page._set_view_mode("grid")
    win.library_page._stop_thumb_worker()

    # Window icon and sidebar logo loaded
    assert not win.windowIcon().isNull()
    assert win.brand_icon_lbl.pixmap() is not None and not win.brand_icon_lbl.pixmap().isNull()
    assert win.collapsed_icon_lbl.pixmap() is not None and not win.collapsed_icon_lbl.pixmap().isNull()

    # Output & Update buttons exist and sidebar collapses/expands cleanly
    assert "výstupy" in win.btn_output.text().lower()
    assert "Aktualizace" in win.btn_update.text()
    assert win.sidebar.width() == 248
    assert not win.header_expanded.isHidden()
    assert win.header_collapsed.isHidden()
    win.toggle_sidebar()
    assert win.sidebar.width() == 68
    assert win.header_expanded.isHidden()
    assert not win.header_collapsed.isHidden()
    assert not win.btn_update.icon().isNull()
    assert win.btn_update.text() == ""
    win.toggle_sidebar()
    assert win.sidebar.width() == 248

    win.close()
