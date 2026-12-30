"""One-click self-updater for standalone Zpevnik.exe (GitHub Releases 'latest') and dev installs."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from version import (
    APP_VERSION,
    BUILD_COMMIT,
    BUILD_DATE,
    BUILD_SHORT_SHA,
    GITHUB_BRANCH,
    GITHUB_OWNER,
    GITHUB_RELEASE_TAG,
    GITHUB_REPO,
)
from zpevnik.config import get_app_data_dir
from zpevnik.utils.file_utils import format_size, get_subprocess_flags

StatusCallback = Callable[[str], None]
ProgressCallback = Callable[[float, str], None]

_COMMIT_MARKER_RE = re.compile(r"Commit:\s*`?([0-9a-fA-F]{7,40})`?")


@dataclass
class UpdateCheckResult:
    """Result of checking for application updates."""

    mode: str                          # "release", "git", "zip"
    has_update: bool
    current_version: str
    latest_version: str
    summary: str
    changelog: str = ""
    commits_behind: int = 0
    download_url: str = ""
    asset_name: str = ""
    asset_size: int = 0
    update_kind: str = "full_exe"      # "patch" (~100 KB) or "full_exe" or "git"
    remote_commit: str = ""
    remote_date: str = ""
    auth_required: bool = False
    error: str = ""


@dataclass
class UpdateApplyResult:
    """Result of applying an update."""

    success: bool
    message: str
    needs_restart: bool = False
    launched_external_updater: bool = False


def is_frozen_exe() -> bool:
    """Return True when running from a PyInstaller-packaged executable (.exe)."""
    return bool(getattr(sys, "frozen", False))


def get_app_root() -> Path:
    """Return the root directory of the installed application."""
    if is_frozen_exe():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def is_git_installation() -> bool:
    """Return True only in non-frozen developer checkouts with git available."""
    if is_frozen_exe():
        return False
    root = get_app_root()
    return (root / ".git").exists() and shutil.which("git") is not None


def _resolve_github_token(explicit_token: str = "") -> str:
    """Find a GitHub token from settings, environment, or gh CLI if available."""
    if explicit_token.strip():
        return explicit_token.strip()
    env_tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if env_tok.strip():
        return env_tok.strip()
    if not is_frozen_exe():
        gh_bin = shutil.which("gh")
        if gh_bin:
            try:
                res = subprocess.run(
                    [gh_bin, "auth", "token"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=get_subprocess_flags(),
                )
                if res.returncode == 0 and res.stdout.strip():
                    return res.stdout.strip()
            except Exception:
                pass
    return ""


def _github_headers(token: str = "") -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"Zpevnik/{APP_VERSION}",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def compare_versions(current: str, latest: str) -> bool:
    """Return True if latest semantic version is strictly newer than current."""
    def _parse(v: str) -> tuple[int, ...]:
        cleaned = v.strip().lstrip("vV")
        parts = []
        for token in cleaned.split("."):
            digits = "".join(ch for ch in token if ch.isdigit())
            parts.append(int(digits) if digits else 0)
        return tuple(parts)

    c = _parse(current)
    l = _parse(latest)
    max_len = max(len(c), len(l))
    c += (0,) * (max_len - len(c))
    l += (0,) * (max_len - len(l))
    return l > c


def _is_commit_newer(local_commit: str, remote_commit: str, local_date: str = "", remote_date: str = "") -> bool:
    """Determine if a remote rolling 'latest' release differs from the running build."""
    local_c = (local_commit or "").strip().lower()
    remote_c = (remote_commit or "").strip().lower()

    if remote_c:
        if not local_c or local_c == "dev":
            return True
        if local_c == remote_c or remote_c.startswith(local_c) or local_c.startswith(remote_c):
            return False
        return True

    if remote_date and local_date:
        return remote_date.strip() > local_date.strip()
    return False


def _run_git(args: list[str], cwd: Path, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=get_subprocess_flags(),
    )


def _fetch_release_version_json(assets: list[dict], token: str) -> dict | None:
    """Download optional version.json asset from the GitHub Release for exact commit/date metadata."""
    for asset in assets:
        if str(asset.get("name") or "").lower() == "version.json":
            url = str(asset.get("url") if token else asset.get("browser_download_url"))
            if not url:
                continue
            headers = _github_headers(token)
            if "api.github.com" in url:
                headers["Accept"] = "application/octet-stream"
            try:
                resp = requests.get(url, headers=headers, timeout=15)
                if resp.status_code == 200:
                    return resp.json()
            except Exception:
                return None
    return None


def _check_github_release(github_token: str = "") -> UpdateCheckResult:
    """Check the fixed 'latest' GitHub Release (with fallback to /releases/latest)."""
    token = _resolve_github_token(github_token)
    headers = _github_headers(token)

    current_label = f"v{APP_VERSION}"
    if BUILD_SHORT_SHA and BUILD_SHORT_SHA != "dev":
        current_label = f"v{APP_VERSION} ({BUILD_SHORT_SHA})"

    candidate_urls = [
        f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/tags/{GITHUB_RELEASE_TAG}",
        f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest",
    ]

    last_status = 0
    last_text = ""
    release_data: dict | None = None

    try:
        for url in candidate_urls:
            resp = requests.get(url, headers=headers, timeout=15)
            last_status = resp.status_code
            last_text = resp.text[:300]
            if resp.status_code == 200:
                release_data = resp.json()
                break
    except Exception as exc:
        return UpdateCheckResult(
            mode="release",
            has_update=False,
            current_version=current_label,
            latest_version="?",
            summary="Chyba připojení k GitHubu. Zkontrolujte připojení k internetu.",
            error=str(exc),
        )

    if release_data is None:
        if last_status in (401, 403, 404):
            if not token:
                return UpdateCheckResult(
                    mode="release",
                    has_update=False,
                    current_version=current_label,
                    latest_version="?",
                    summary=(
                        f"Aktualizace nebyla nalezena. Pokud je repozitář {GITHUB_OWNER}/{GITHUB_REPO} soukromý, "
                        "buď ho na GitHubu přepněte na Public, nebo zadejte GitHub Token v Nastavení."
                    ),
                    auth_required=True,
                )
            return UpdateCheckResult(
                mode="release",
                has_update=False,
                current_version=current_label,
                latest_version=current_label,
                summary="V repozitáři zatím není vydaný žádný Release (tag 'latest').",
            )
        return UpdateCheckResult(
            mode="release",
            has_update=False,
            current_version=current_label,
            latest_version="?",
            summary=f"GitHub vrátil neočekávaný stav ({last_status}).",
            error=last_text,
        )

    assets = release_data.get("assets") or []
    body = str(release_data.get("body") or "").strip()
    tag = str(release_data.get("tag_name") or GITHUB_RELEASE_TAG).strip()
    published_at = str(release_data.get("published_at") or release_data.get("created_at") or "").strip()

    # Locate both app_patch.zip (~100 KB) and Zpevnik.exe assets
    exe_url = ""
    exe_name = ""
    exe_size = 0
    patch_url = ""
    patch_name = ""
    patch_size = 0
    for asset in assets:
        name = str(asset.get("name") or "")
        lower = name.lower()
        asset_url = str(asset.get("url") if token else asset.get("browser_download_url"))
        size = int(asset.get("size") or 0)
        if lower == "app_patch.zip":
            patch_url = asset_url
            patch_name = name
            patch_size = size
        elif lower.endswith(".exe") and not exe_url:
            exe_url = asset_url
            exe_name = name
            exe_size = size

    meta = _fetch_release_version_json(assets, token) or {}
    remote_commit = str(meta.get("commit_sha") or "").strip()
    remote_short = str(meta.get("short_sha") or (remote_commit[:7] if remote_commit else "")).strip()
    remote_ver = str(meta.get("version") or "").strip()
    remote_date = str(meta.get("built_at") or published_at).strip()
    commit_msg = str(meta.get("commit_message") or "").strip()
    required_engine = int(meta.get("min_exe_engine_version") or 1)

    if not remote_commit and body:
        m = _COMMIT_MARKER_RE.search(body)
        if m:
            remote_commit = m.group(1)
            remote_short = remote_commit[:7]

    if remote_commit:
        has_update = _is_commit_newer(BUILD_COMMIT, remote_commit, BUILD_DATE, remote_date)
    elif remote_ver:
        has_update = compare_versions(APP_VERSION, remote_ver)
    elif tag and tag.lower() != "latest":
        has_update = compare_versions(APP_VERSION, tag)
    else:
        has_update = bool(remote_date and BUILD_DATE and remote_date > BUILD_DATE)

    latest_label = f"v{remote_ver or APP_VERSION}"
    if remote_short:
        latest_label += f" ({remote_short})"
    elif tag and tag.lower() != "latest":
        latest_label = tag

    changelog_parts: list[str] = []
    if commit_msg:
        changelog_parts.append(f"Poslední změna: {commit_msg}")
    if remote_date:
        changelog_parts.append(f"Datum sestavení: {remote_date}")
    if body:
        changelog_parts.append(body)

    try:
        running_engine = int(os.environ.get("ZPEVNIK_EXE_ENGINE_VERSION", "0"))
    except ValueError:
        running_engine = 0

    use_patch = bool(patch_url and running_engine >= required_engine)
    chosen_kind = "patch" if use_patch else "full_exe"
    chosen_url = patch_url if use_patch else exe_url
    chosen_name = patch_name if use_patch else exe_name
    chosen_size = patch_size if use_patch else exe_size

    if not chosen_url:
        return UpdateCheckResult(
            mode="release",
            has_update=False,
            current_version=current_label,
            latest_version=latest_label,
            summary="Release byl nalezen, ale zatím neobsahuje aktualizační balíček (možná se právě sestavuje).",
            changelog="\n\n".join(changelog_parts),
            remote_commit=remote_commit,
            remote_date=remote_date,
        )

    size_hint = f" ({format_size(chosen_size)})" if chosen_size > 0 else ""
    if has_update:
        if use_patch:
            summary = f"⚡ Blesková aktualizace {latest_label}{size_hint} — stahují se jen změněné soubory!"
        else:
            summary = f"Je dostupná plná aktualizace {latest_label}{size_hint}."
    else:
        summary = "Používáte nejnovější verzi aplikace Zpěvník."

    return UpdateCheckResult(
        mode="release",
        has_update=has_update,
        current_version=current_label,
        latest_version=latest_label,
        summary=summary,
        changelog="\n\n".join(changelog_parts),
        download_url=chosen_url,
        asset_name=chosen_name,
        asset_size=chosen_size,
        update_kind=chosen_kind,
        remote_commit=remote_commit,
        remote_date=remote_date,
    )


def check_for_updates(github_token: str = "") -> UpdateCheckResult:
    """Check whether a newer version is available on GitHub.

    - In standalone Zpevnik.exe: ALWAYS checks GitHub Releases (never uses git).
    - In developer Git checkout: uses git fetch/rev-list.
    - In non-git Python folder: falls back to GitHub Releases / zipball.
    """
    if is_frozen_exe():
        return _check_github_release(github_token)

    if is_git_installation():
        root = get_app_root()
        try:
            fetch = _run_git(["fetch", "origin", GITHUB_BRANCH], root, timeout=25)
            if fetch.returncode != 0:
                err = (fetch.stderr or fetch.stdout).strip()
                return UpdateCheckResult(
                    mode="git",
                    has_update=False,
                    current_version=APP_VERSION,
                    latest_version=APP_VERSION,
                    summary="Nepodařilo se spojit s GitHubem přes Git.",
                    error=err,
                )

            local_sha = _run_git(["rev-parse", "--short", "HEAD"], root).stdout.strip()
            remote_sha = _run_git(["rev-parse", "--short", f"origin/{GITHUB_BRANCH}"], root).stdout.strip()
            behind_out = _run_git(["rev-list", "--count", f"HEAD..origin/{GITHUB_BRANCH}"], root).stdout.strip()
            commits_behind = int(behind_out) if behind_out.isdigit() else 0

            if commits_behind > 0:
                log_out = _run_git(
                    ["log", "--pretty=format:• %s (%h)", f"HEAD..origin/{GITHUB_BRANCH}", "-n", "15"],
                    root,
                ).stdout.strip()
                return UpdateCheckResult(
                    mode="git",
                    has_update=True,
                    current_version=f"v{APP_VERSION} ({local_sha})",
                    latest_version=f"origin/{GITHUB_BRANCH} ({remote_sha})",
                    summary=f"Dostupná aktualizace ({commits_behind} nových změn).",
                    changelog=log_out,
                    commits_behind=commits_behind,
                )

            return UpdateCheckResult(
                mode="git",
                has_update=False,
                current_version=f"v{APP_VERSION} ({local_sha})",
                latest_version=f"v{APP_VERSION} ({remote_sha})",
                summary="Používáte nejnovější verzi aplikace.",
                commits_behind=0,
            )
        except Exception as exc:
            return UpdateCheckResult(
                mode="git",
                has_update=False,
                current_version=APP_VERSION,
                latest_version=APP_VERSION,
                summary="Chyba při kontrole aktualizací.",
                error=str(exc),
            )

    return _check_github_release(github_token)


PYINSTALLER_ENV_VARS = (
    "_MEIPASS",
    "_MEIPASS2",
    "_PYI_ARCHIVE_FILE",
    "_PYI_APPLICATION_HOME_DIR",
    "_PYI_PARENT_PROCESS_LEVEL",
    "_PYI_SPLASH_IPC",
    "TCL_LIBRARY",
    "TK_LIBRARY",
    "LD_LIBRARY_PATH",
)


def clean_pyinstaller_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Return a copy of the environment with all PyInstaller runtime variables removed."""
    env = dict(os.environ if base_env is None else base_env)
    old_meipass = env.get("_MEIPASS") or env.get("_MEIPASS2") or ""
    for var in PYINSTALLER_ENV_VARS:
        env.pop(var, None)

    path_key = next((k for k in env if k.upper() == "PATH"), None)
    if path_key and env[path_key]:
        sep = os.pathsep
        parts = env[path_key].split(sep)
        cleaned_parts = [
            p for p in parts
            if (not old_meipass or os.path.normcase(p.rstrip("\\/")) != os.path.normcase(old_meipass.rstrip("\\/")))
            and "_MEI" not in Path(p).name.upper()
        ]
        env[path_key] = sep.join(cleaned_parts)
    return env


def build_windows_exe_updater_script(
    current_exe: Path,
    downloaded_exe: Path,
    pid: int,
    tmp_dir: Path,
) -> str:
    """Generate a resilient Windows .bat script that clears PyInstaller env, swaps Zpevnik.exe, and restarts cleanly."""
    target_dir = current_exe.parent
    clear_lines = "".join(f'set "{var}="\r\n' for var in PYINSTALLER_ENV_VARS)
    return (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "setlocal\r\n"
        + clear_lines
        + f'set "TARGET={current_exe}"\r\n'
        + f'set "TARGET_DIR={target_dir}"\r\n'
        + f'set "NEWFILE={downloaded_exe}"\r\n'
        + f'set "TMPDIR={tmp_dir}"\r\n'
        + f'set "OLDPID={pid}"\r\n'
        + "set /a TRIES=0\r\n"
        + ":wait_exit\r\n"
        + 'tasklist /FI "PID eq %OLDPID%" 2>NUL | find /I "%OLDPID%" >NUL\r\n'
        + "if not errorlevel 1 (\r\n"
        + "  timeout /t 1 /nobreak >NUL\r\n"
        + "  set /a TRIES+=1\r\n"
        + "  if %TRIES% LSS 30 goto wait_exit\r\n"
        + ")\r\n"
        + "timeout /t 2 /nobreak >NUL\r\n"
        + "set /a SWAP_TRIES=0\r\n"
        + ":swap_file\r\n"
        + 'move /Y "%NEWFILE%" "%TARGET%" >NUL 2>&1\r\n'
        + "if errorlevel 1 (\r\n"
        + "  timeout /t 1 /nobreak >NUL\r\n"
        + "  set /a SWAP_TRIES+=1\r\n"
        + "  if %SWAP_TRIES% LSS 20 goto swap_file\r\n"
        + '  copy /Y "%NEWFILE%" "%TARGET%" >NUL 2>&1\r\n'
        + ")\r\n"
        + 'explorer.exe "%TARGET%"\r\n'
        + "timeout /t 2 /nobreak >NUL\r\n"
        + 'rmdir /S /Q "%TMPDIR%" >NUL 2>&1\r\n'
        + 'del "%~f0" >NUL 2>&1\r\n'
    )


def build_windows_exe_restart_script(
    current_exe: Path,
    pid: int,
    tmp_dir: Path,
) -> str:
    """Generate a tiny Windows .bat script that waits for exit and restarts Zpevnik.exe cleanly via explorer.exe."""
    clear_lines = "".join(f'set "{var}="\r\n' for var in PYINSTALLER_ENV_VARS)
    return (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "setlocal\r\n"
        + clear_lines
        + f'set "TARGET={current_exe}"\r\n'
        + f'set "TMPDIR={tmp_dir}"\r\n'
        + f'set "OLDPID={pid}"\r\n'
        + "set /a TRIES=0\r\n"
        + ":wait_exit\r\n"
        + 'tasklist /FI "PID eq %OLDPID%" 2>NUL | find /I "%OLDPID%" >NUL\r\n'
        + "if not errorlevel 1 (\r\n"
        + "  timeout /t 1 /nobreak >NUL\r\n"
        + "  set /a TRIES+=1\r\n"
        + "  if %TRIES% LSS 30 goto wait_exit\r\n"
        + ")\r\n"
        + "timeout /t 1 /nobreak >NUL\r\n"
        + 'explorer.exe "%TARGET%"\r\n'
        + "timeout /t 2 /nobreak >NUL\r\n"
        + 'rmdir /S /Q "%TMPDIR%" >NUL 2>&1\r\n'
        + 'del "%~f0" >NUL 2>&1\r\n'
    )


def install_patch_zip(zip_path: Path, patch_dir: Path | None = None) -> Path:
    """Safely extract and atomically install an app_patch.zip into %APPDATA%/Zpevnik/app_code."""
    target_dir = patch_dir or (get_app_data_dir() / "app_code")
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_dir = target_dir.parent / "app_code_staging"
    backup_dir = target_dir.parent / "app_code_old"

    shutil.rmtree(staging_dir, ignore_errors=True)
    shutil.rmtree(backup_dir, ignore_errors=True)
    staging_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(staging_dir)

    if not (staging_dir / "zpevnik" / "__init__.py").is_file() or not (staging_dir / "version.py").is_file():
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise RuntimeError("Stažený patch balíček je neúplný (chybí zpevnik nebo version.py).")

    if target_dir.exists():
        target_dir.rename(backup_dir)
    staging_dir.rename(target_dir)
    shutil.rmtree(backup_dir, ignore_errors=True)
    return target_dir


def apply_update(
    check: UpdateCheckResult,
    github_token: str = "",
    status_cb: StatusCallback | None = None,
    progress_cb: ProgressCallback | None = None,
) -> UpdateApplyResult:
    """Apply an available update and prepare application restart."""
    root = get_app_root()

    def _emit(pct: float, msg: str) -> None:
        if status_cb:
            status_cb(msg)
        if progress_cb:
            progress_cb(pct, msg)

    # 1A. Fast ~100 KB hot-patch mode for standalone Zpevnik.exe
    if check.mode == "release" and check.update_kind == "patch" and is_frozen_exe():
        if not check.download_url:
            return UpdateApplyResult(success=False, message="Nebyl nalezen odkaz ke stažení patch balíčku.")

        token = _resolve_github_token(github_token)
        headers = _github_headers(token)
        if "api.github.com" in check.download_url:
            headers["Accept"] = "application/octet-stream"

        _emit(10.0, f"⚡ Stahuji bleskovou aktualizaci ({format_size(check.asset_size)})…")
        tmp_dir = Path(tempfile.mkdtemp(prefix="zpevnik_patch_"))
        zip_file = tmp_dir / "app_patch.zip"

        with requests.get(check.download_url, headers=headers, stream=True, timeout=60) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or check.asset_size or 0)
            downloaded = 0
            with zip_file.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            pct = min(75.0, 10.0 + (downloaded / total) * 65.0)
                            _emit(pct, f"⚡ Stahuji patch… {format_size(downloaded)} / {format_size(total)}")

        _emit(85.0, "Instaluji aktualizované soubory…")
        install_patch_zip(zip_file)

        if sys.platform == "win32":
            current_exe = Path(sys.executable).resolve()
            bat_path = tmp_dir / "restart_patched.bat"
            bat_path.write_text(
                build_windows_exe_restart_script(current_exe, os.getpid(), tmp_dir),
                encoding="utf-8",
            )
            _emit(100.0, "Hotovo! Restartuji aplikaci…")
            subprocess.Popen(
                ["cmd", "/c", str(bat_path)],
                env=clean_pyinstaller_env(),
                creationflags=get_subprocess_flags(),
                close_fds=True,
            )
            return UpdateApplyResult(
                success=True,
                message="Blesková aktualizace byla nainstalována! Aplikace se restartuje.",
                needs_restart=True,
                launched_external_updater=True,
            )

        _emit(100.0, "Aktualizace nainstalována!")
        return UpdateApplyResult(
            success=True,
            message="Blesková aktualizace byla nainstalována! Aplikace se restartuje.",
            needs_restart=True,
        )

    # 1B. Full standalone Zpevnik.exe mode (GitHub Releases -> download -> temp .bat swap -> restart)
    if check.mode == "release" and is_frozen_exe():
        if not check.download_url:
            return UpdateApplyResult(
                success=False,
                message="V nejnovějším Release nebyl nalezen soubor Zpevnik.exe.",
            )

        token = _resolve_github_token(github_token)
        headers = _github_headers(token)
        if "api.github.com" in check.download_url:
            headers["Accept"] = "application/octet-stream"

        _emit(2.0, f"Stahuji {check.asset_name or 'Zpevnik.exe'}…")

        tmp_dir = Path(tempfile.mkdtemp(prefix="zpevnik_update_"))
        downloaded_file = tmp_dir / (check.asset_name or "Zpevnik_new.exe")
        with requests.get(check.download_url, headers=headers, stream=True, timeout=180) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            downloaded = 0
            with downloaded_file.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=131072):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            pct = min(98.0, (downloaded / total) * 98.0)
                            mb_done = downloaded / (1024 * 1024)
                            mb_tot = total / (1024 * 1024)
                            _emit(pct, f"Stahuji novou verzi… {mb_done:.1f} / {mb_tot:.1f} MB ({pct:.0f}%)")

        if not downloaded_file.is_file() or downloaded_file.stat().st_size < 100_000:
            return UpdateApplyResult(
                success=False,
                message="Stažený soubor je neplatný nebo poškozený. Aktualizace byla zrušena.",
            )

        shutil.rmtree(get_app_data_dir() / "app_code", ignore_errors=True)

        if sys.platform == "win32":
            current_exe = Path(sys.executable).resolve()
            pid = os.getpid()
            bat_path = tmp_dir / "apply_update.bat"
            bat_content = build_windows_exe_updater_script(current_exe, downloaded_file, pid, tmp_dir)
            bat_path.write_text(bat_content, encoding="utf-8")

            _emit(100.0, "Spouštím výměnu souboru a restart…")
            subprocess.Popen(
                ["cmd", "/c", str(bat_path)],
                env=clean_pyinstaller_env(),
                creationflags=get_subprocess_flags(),
                close_fds=True,
            )
            return UpdateApplyResult(
                success=True,
                message="Nová verze Zpevnik.exe byla stažena. Aplikace se nyní zavře, přepíše a sama znovu spustí.",
                needs_restart=True,
                launched_external_updater=True,
            )

        return UpdateApplyResult(
            success=True,
            message=f"Nová verze byla stažena do: {downloaded_file}",
            needs_restart=False,
        )

    # 2. Developer Git pull mode
    if check.mode == "git" and is_git_installation():
        _emit(15.0, "Stahuji nové soubory z GitHubu (git pull)…")
        pull = _run_git(["pull", "--ff-only", "origin", GITHUB_BRANCH], root, timeout=60)
        if pull.returncode != 0:
            err = (pull.stderr or pull.stdout).strip()
            return UpdateApplyResult(
                success=False,
                message=f"Nepodařilo se provést git pull:\n{err}",
            )

        req_file = root / "requirements.txt"
        if req_file.exists():
            _emit(60.0, "Kontroluji a instaluji případné nové knihovny…")
            pip_res = subprocess.run(
                [sys.executable, "-m", "pip", "install", "-r", str(req_file)],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                creationflags=get_subprocess_flags(),
            )
            if pip_res.returncode != 0:
                return UpdateApplyResult(
                    success=False,
                    message=f"Kód byl stažen, ale instalace balíčků selhala:\n{(pip_res.stderr or pip_res.stdout)[-400:]}",
                )

        _emit(100.0, "Aktualizace dokončena!")
        return UpdateApplyResult(
            success=True,
            message="Aktualizace dokončena! Aplikace se nyní restartuje.",
            needs_restart=True,
        )

    # 3. Non-git Python source folder fallback
    if check.download_url and not is_frozen_exe():
        token = _resolve_github_token(github_token)
        headers = _github_headers(token)
        zip_url = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/zipball/{GITHUB_BRANCH}"
        _emit(20.0, "Stahuji balíček aktualizace z GitHubu…")

        with tempfile.TemporaryDirectory(prefix="zpevnik_zip_") as tmp_dir:
            zip_path = Path(tmp_dir) / "update.zip"
            with requests.get(zip_url, headers=headers, stream=True, timeout=120) as resp:
                resp.raise_for_status()
                with zip_path.open("wb") as f:
                    for chunk in resp.iter_content(chunk_size=131072):
                        if chunk:
                            f.write(chunk)

            extract_dir = Path(tmp_dir) / "extracted"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            subdirs = [p for p in extract_dir.iterdir() if p.is_dir()]
            src_root = subdirs[0] if subdirs else extract_dir

            _emit(70.0, "Kopíruji aktualizované soubory…")
            protected = {".venv", "venv", "config.json", "downloads", "output", ".git"}
            for item in src_root.iterdir():
                if item.name in protected:
                    continue
                dest = root / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dest)

        _emit(100.0, "Aktualizace dokončena!")
        return UpdateApplyResult(
            success=True,
            message="Aktualizace byla úspěšně nainstalována! Aplikace se restartuje.",
            needs_restart=True,
        )

    return UpdateApplyResult(
        success=False,
        message="Nebyla nalezena žádná cesta ke stažení aktualizace.",
    )


def relaunch_application() -> None:
    """Spawn a fresh instance of the application before exiting the current one."""
    clean_env = clean_pyinstaller_env()
    if is_frozen_exe():
        subprocess.Popen([sys.executable, *sys.argv[1:]], env=clean_env, close_fds=True)
    else:
        script = str(get_app_root() / "main.py")
        subprocess.Popen([sys.executable, script, *sys.argv[1:]], cwd=str(get_app_root()), env=clean_env)
