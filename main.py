"""Zpěvník desktop application entry point with self-healing hot-patch bootstrapper."""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import sys
from pathlib import Path

# Unique AppUserModelID so Windows Taskbar binds directly to Zpěvník's custom icon
APP_USER_MODEL_ID = "DASVUVS.Zpevnik.App.1"

# Engine version baked into this Zpevnik.exe binary.
# Stamped during Windows .exe builds in GitHub Actions:
EXE_ENGINE_VERSION = 1
EXE_BUILT_AT = ""


def _get_patch_dir() -> Path:
    """Return %APPDATA%/Zpevnik/app_code (Windows) or ~/.config/zpevnik/app_code."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "Zpevnik" / "app_code"
    return Path.home() / ".config" / "zpevnik" / "app_code"


def _activate_hot_patch() -> Path | None:
    """Prepend %APPDATA%/Zpevnik/app_code to sys.path when a valid, compatible patch exists."""
    os.environ["ZPEVNIK_EXE_ENGINE_VERSION"] = str(EXE_ENGINE_VERSION)
    if not getattr(sys, "frozen", False):
        return None

    patch_dir = _get_patch_dir()
    meta_file = patch_dir / "patch_meta.json"
    if not (patch_dir / "zpevnik" / "__init__.py").is_file() or not (patch_dir / "version.py").is_file():
        return None

    try:
        if meta_file.is_file():
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            req_engine = int(meta.get("min_exe_engine_version", 1))
            patch_built_at = str(meta.get("built_at", ""))
            # Ignore patch if it requires a newer .exe engine or is older than this freshly installed .exe
            if req_engine > EXE_ENGINE_VERSION:
                return None
            if EXE_BUILT_AT and patch_built_at and patch_built_at < EXE_BUILT_AT:
                shutil.rmtree(patch_dir, ignore_errors=True)
                return None
    except Exception:
        return None

    patch_str = str(patch_dir)
    if patch_str not in sys.path:
        sys.path.insert(0, patch_str)
    os.environ["ZPEVNIK_ACTIVE_PATCH_DIR"] = patch_str
    return patch_dir


def _rollback_hot_patch(patch_dir: Path) -> None:
    """Remove a broken hot-patch and clear partially imported modules so built-in code runs safely."""
    patch_str = str(patch_dir)
    sys.path[:] = [p for p in sys.path if p != patch_str]
    os.environ.pop("ZPEVNIK_ACTIVE_PATCH_DIR", None)
    for mod_name in list(sys.modules):
        if mod_name == "zpevnik" or mod_name.startswith("zpevnik.") or mod_name == "version":
            sys.modules.pop(mod_name, None)
    shutil.rmtree(patch_dir, ignore_errors=True)


def _set_windows_app_id() -> None:
    """Ensure Windows taskbar uses Zpěvník's own icon instead of a generic Python/host icon."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass


def main() -> int:
    _set_windows_app_id()
    active_patch = _activate_hot_patch()

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    try:
        from version import APP_NAME, APP_VERSION
        from zpevnik.ui.main_window import MainWindow
        from zpevnik.ui.theme import DARK_STYLESHEET
        from zpevnik.ui.widgets import NoWheelChangeFilter
        from zpevnik.utils.file_utils import get_asset_path
    except Exception:
        if active_patch is not None:
            _rollback_hot_patch(active_patch)
            from version import APP_NAME, APP_VERSION
            from zpevnik.ui.main_window import MainWindow
            from zpevnik.ui.theme import DARK_STYLESHEET
            from zpevnik.ui.widgets import NoWheelChangeFilter
            from zpevnik.utils.file_utils import get_asset_path
        else:
            raise

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyleSheet(DARK_STYLESHEET)

    # Globally block MouseWheel from accidentally changing any dropdown/spinbox/slider
    wheel_filter = NoWheelChangeFilter(app)
    app.installEventFilter(wheel_filter)

    ico_path = get_asset_path("icon.ico")
    png_path = get_asset_path("icon.png")
    app_icon = QIcon()
    if ico_path.is_file():
        app_icon = QIcon(str(ico_path))
    if png_path.is_file():
        app_icon.addFile(str(png_path))
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    window = MainWindow()
    if not app_icon.isNull():
        window.setWindowIcon(app_icon)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
