"""Unit tests for Library, file utilities, and standalone .exe updater logic."""

from __future__ import annotations

import os
import time
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from zpevnik.core import updater
from zpevnik.core.updater import (
    _is_commit_newer,
    build_windows_exe_updater_script,
    compare_versions,
)
from zpevnik.ui.pages.library_page import filter_and_sort_entries, scan_library_folder
from zpevnik.utils import file_utils
from zpevnik.utils.file_utils import format_size, sanitize_filename


def test_file_helpers() -> None:
    assert sanitize_filename('song: "test"/<1>*?.pdf') == "song_ _test___1___.pdf"
    assert format_size(1536) == "1.5 KB"


def test_open_folder_on_windows_uses_explorer_not_startfile(tmp_path: Path) -> None:
    target = tmp_path / "Zpevnik"
    assert not target.exists()

    with (
        patch.object(file_utils.sys, "platform", "win32"),
        patch.object(file_utils.subprocess, "Popen") as mock_popen,
    ):
        file_utils.open_folder(target)

    assert target.is_dir()
    mock_popen.assert_called_once_with(["explorer.exe", os.path.abspath(str(target))])

    sample_file = target / "Kabat - Pohoda.pdf"
    sample_file.write_bytes(b"%PDF-1.4")
    with (
        patch.object(file_utils.sys, "platform", "win32"),
        patch.object(file_utils.subprocess, "Popen") as mock_popen2,
    ):
        file_utils.open_in_file_explorer(sample_file, fallback_dir=target)
    mock_popen2.assert_called_once_with(
        ["explorer.exe", "/select,", os.path.normpath(os.path.abspath(str(sample_file)))]
    )


def test_library_scan_filter_and_sort(tmp_path: Path) -> None:
    f_img = tmp_path / "b_photo.png"
    Image.new("RGB", (40, 40), (10, 200, 100)).save(f_img)
    f_txt = tmp_path / "a_song.txt"
    f_txt.write_bytes(b"a" * 5000)
    f_pdf = tmp_path / "c_songbook.pdf"
    f_pdf.write_bytes(b"p" * 1000)

    now = time.time()
    os.utime(f_img, (now - 300, now - 300))
    os.utime(f_txt, (now - 100, now - 100))
    os.utime(f_pdf, (now - 200, now - 200))

    entries = scan_library_folder(tmp_path)
    assert len(entries) == 3

    assert [e.name for e in filter_and_sort_entries(entries, "all", "newest")] == [
        "a_song.txt", "c_songbook.pdf", "b_photo.png",
    ]
    assert [e.name for e in filter_and_sort_entries(entries, "all", "oldest")] == [
        "b_photo.png", "c_songbook.pdf", "a_song.txt",
    ]
    assert filter_and_sort_entries(entries, "all", "largest")[0].name == "a_song.txt"
    assert filter_and_sort_entries(entries, "all", "smallest")[0].name == "b_photo.png"
    assert [e.name for e in filter_and_sort_entries(entries, "all", "name")] == [
        "a_song.txt", "b_photo.png", "c_songbook.pdf",
    ]
    assert [e.name for e in filter_and_sort_entries(entries, "document", "newest")] == [
        "a_song.txt", "c_songbook.pdf",
    ]
    assert [e.name for e in filter_and_sort_entries(entries, "image", "newest")] == ["b_photo.png"]
    assert [e.name for e in filter_and_sort_entries(entries, "all", "newest", "songbook")] == ["c_songbook.pdf"]


def test_updater_version_and_commit_comparison() -> None:
    assert compare_versions("1.0.0", "1.0.1") is True
    assert compare_versions("1.0.0", "v1.2.0") is True
    assert compare_versions("1.2.0", "1.2.0") is False
    assert compare_versions("2.0.0", "1.9.9") is False

    assert _is_commit_newer("abc1234", "abc1234567890") is False
    assert _is_commit_newer("abc1234567890", "abc1234") is False
    assert _is_commit_newer("abc1234", "def5678") is True
    assert _is_commit_newer("dev", "def5678") is True


def test_clean_pyinstaller_env_and_bat_script() -> None:
    dirty = {
        "_MEIPASS": r"C:\Users\Test\AppData\Local\Temp\_MEI123456",
        "_MEIPASS2": r"C:\Users\Test\AppData\Local\Temp\_MEI123456",
        "_PYI_ARCHIVE_FILE": r"C:\Users\Test\Downloads\Zpevnik.exe",
        "_PYI_APPLICATION_HOME_DIR": r"C:\Users\Test\AppData\Local\Temp\_MEI123456",
        "_PYI_PARENT_PROCESS_LEVEL": "1",
        "_PYI_SPLASH_IPC": "1234",
        "TCL_LIBRARY": r"C:\Temp\_MEI123456\tcl",
        "TK_LIBRARY": r"C:\Temp\_MEI123456\tk",
        "PATH": r"C:\Users\Test\AppData\Local\Temp\_MEI123456;C:\Windows\System32",
        "KEEP_ME": "yes",
    }
    cleaned = updater.clean_pyinstaller_env(dirty)
    for var in updater.PYINSTALLER_ENV_VARS:
        assert var not in cleaned
    assert "_MEI123456" not in cleaned["PATH"]
    assert cleaned["KEEP_ME"] == "yes"

    script = build_windows_exe_updater_script(
        current_exe=Path("C:/Apps/Zpevnik.exe"),
        downloaded_exe=Path("C:/Temp/Zpevnik_new.exe"),
        pid=12345,
        tmp_dir=Path("C:/Temp/update_1"),
    )
    assert "12345" in script
    assert 'set "_MEIPASS="' in script
    assert 'set "_PYI_ARCHIVE_FILE="' in script
    assert "timeout /t 2 /nobreak" in script
    assert 'move /Y "%NEWFILE%" "%TARGET%"' in script
    assert 'explorer.exe "%TARGET%"' in script
    assert 'del "%~f0"' in script


def test_hybrid_hot_patch_selection_and_atomic_install(tmp_path: Path) -> None:
    release_resp = MagicMock()
    release_resp.status_code = 200
    release_resp.json.return_value = {
        "tag_name": "latest",
        "body": "Patch release",
        "published_at": "2026-12-30T16:35:00Z",
        "assets": [
            {
                "name": "app_patch.zip",
                "size": 85_000,
                "browser_download_url": "https://example.com/app_patch.zip",
                "url": "https://api.github.com/assets/10",
            },
            {
                "name": "Zpevnik.exe",
                "size": 45_000_000,
                "browser_download_url": "https://example.com/Zpevnik.exe",
                "url": "https://api.github.com/assets/11",
            },
            {
                "name": "version.json",
                "size": 250,
                "browser_download_url": "https://example.com/version.json",
                "url": "https://api.github.com/assets/12",
            },
        ],
    }
    meta_resp = MagicMock()
    meta_resp.status_code = 200
    meta_resp.json.return_value = {
        "version": "1.0.1",
        "commit_sha": "aaaa1111bbbb2222",
        "short_sha": "aaaa111",
        "built_at": "2026-12-30 16:35 UTC",
        "commit_message": "fix: quick UI tweak",
        "min_exe_engine_version": 1,
    }

    with (
        patch.dict(os.environ, {"ZPEVNIK_EXE_ENGINE_VERSION": "1"}, clear=False),
        patch.object(updater, "is_frozen_exe", return_value=True),
        patch.object(updater, "BUILD_COMMIT", "000011112222"),
        patch("zpevnik.core.updater.requests.get", side_effect=[release_resp, meta_resp]),
    ):
        res_patch = updater.check_for_updates()
        assert res_patch.has_update is True
        assert res_patch.update_kind == "patch"
        assert res_patch.asset_name == "app_patch.zip"
        assert "Blesková aktualizace" in res_patch.summary

    with (
        patch.dict(os.environ, {"ZPEVNIK_EXE_ENGINE_VERSION": "0"}, clear=False),
        patch.object(updater, "is_frozen_exe", return_value=True),
        patch.object(updater, "BUILD_COMMIT", "000011112222"),
        patch("zpevnik.core.updater.requests.get", side_effect=[release_resp, meta_resp]),
    ):
        res_full = updater.check_for_updates()
        assert res_full.has_update is True
        assert res_full.update_kind == "full_exe"
        assert res_full.asset_name == "Zpevnik.exe"

    good_zip = tmp_path / "good_patch.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("version.py", 'APP_VERSION = "1.0.1"\n')
        zf.writestr("zpevnik/__init__.py", "# ok\n")
    patch_dir = tmp_path / "app_code"
    installed = updater.install_patch_zip(good_zip, patch_dir=patch_dir)
    assert (installed / "version.py").is_file()
    assert (installed / "zpevnik" / "__init__.py").is_file()

    bad_zip = tmp_path / "bad_patch.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("random.txt", "oops")
    with pytest.raises(RuntimeError, match="neúplný"):
        updater.install_patch_zip(bad_zip, patch_dir=patch_dir)
    assert (patch_dir / "version.py").is_file()

    r_script = updater.build_windows_exe_restart_script(Path("C:/Apps/Zpevnik.exe"), 999, tmp_path)
    assert 'set "_MEIPASS="' in r_script
    assert 'explorer.exe "%TARGET%"' in r_script
