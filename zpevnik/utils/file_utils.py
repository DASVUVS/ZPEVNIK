"""Filesystem, path, subprocess, and formatting helper functions."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def get_subprocess_flags() -> int:
    """Prevent flashing console windows on Windows."""
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def get_asset_path(filename: str) -> Path:
    """Resolve a bundled asset path across hot-patch dir, PyInstaller (.exe), and source modes."""
    patch_dir = os.environ.get("ZPEVNIK_ACTIVE_PATCH_DIR")
    if patch_dir:
        candidate = Path(patch_dir) / "assets" / filename
        if candidate.exists():
            return candidate
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "assets" / filename
        if candidate.exists():
            return candidate
    if getattr(sys, "frozen", False):
        candidate = Path(sys.executable).resolve().parent / "assets" / filename
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parents[2] / "assets" / filename


def sanitize_filename(name: str, fallback: str = "output") -> str:
    """Make a filename safe for Windows, macOS, and Linux filesystems."""
    cleaned = _INVALID_FILENAME_RE.sub("_", name).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return fallback
    return cleaned[:160]


def unique_output_path(directory: str | Path, stem: str, ext: str) -> Path:
    """Generate a non-colliding output file path inside directory."""
    out_dir = Path(directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = sanitize_filename(stem)
    clean_ext = ext.lstrip(".").lower()
    candidate = out_dir / f"{safe_stem}.{clean_ext}"
    counter = 1
    while candidate.exists():
        candidate = out_dir / f"{safe_stem} ({counter}).{clean_ext}"
        counter += 1
    return candidate


def format_size(num_bytes: int | float | None) -> str:
    """Format bytes as a human-readable size string."""
    if num_bytes is None or num_bytes < 0:
        return "—"
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{value:.1f} TB"


def open_folder(folder_path: str | Path) -> None:
    """Ensure a folder exists and open it directly in the system file manager.

    On Windows, explicitly invokes explorer.exe with the absolute folder path
    so Windows ShellExecute can never accidentally launch a sibling .exe file
    sharing the same name (e.g. Downloads/Zpevnik vs Downloads/Zpevnik.exe).
    """
    abs_dir = os.path.abspath(str(folder_path))
    os.makedirs(abs_dir, exist_ok=True)
    if sys.platform == "win32":
        subprocess.Popen(["explorer.exe", abs_dir])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", abs_dir])
    else:
        subprocess.Popen(["xdg-open", abs_dir])


def open_file_default_app(file_path: str | Path) -> None:
    """Open a file directly in the operating system's default application."""
    abs_file = os.path.abspath(str(file_path))
    if not os.path.exists(abs_file):
        raise FileNotFoundError(f"Soubor neexistuje: {abs_file}")
    if sys.platform == "win32":
        os.startfile(abs_file)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", abs_file])
    else:
        subprocess.Popen(["xdg-open", abs_file])


def open_in_file_explorer(path: str | Path, fallback_dir: str | Path | None = None) -> None:
    """Open a folder or highlight a specific file in the system file explorer."""
    norm_path = os.path.normpath(os.path.abspath(str(path)))
    if os.path.isfile(norm_path):
        if sys.platform == "win32":
            # Separate "/select," and norm_path so Windows quotes only the path, not "/select,"
            subprocess.Popen(["explorer.exe", "/select,", norm_path])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", norm_path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(norm_path)])
        return

    if os.path.isdir(norm_path):
        open_folder(norm_path)
        return

    if fallback_dir is not None:
        open_folder(fallback_dir)
        return

    open_folder(os.path.dirname(norm_path) or norm_path)
