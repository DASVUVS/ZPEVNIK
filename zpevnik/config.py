"""Persistent application configuration management."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


def get_app_data_dir() -> Path:
    """Return OS-appropriate persistent config directory for Zpěvník."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "Zpevnik"
    return Path.home() / ".config" / "zpevnik"


def get_default_output_dir() -> Path:
    """Return default output directory inside user's Downloads folder."""
    downloads = Path.home() / "Downloads"
    if downloads.exists():
        return downloads / "Zpevnik"
    return Path.home() / "Zpevnik_Output"


@dataclass
class AppConfig:
    """User-configurable settings stored as JSON."""

    output_dir: str = ""
    github_token: str = ""
    auto_check_updates: bool = True
    open_folder_after_done: bool = False
    open_song_after_download: bool = False
    sidebar_collapsed: bool = False

    def __post_init__(self) -> None:
        if not self.output_dir:
            self.output_dir = str(get_default_output_dir())

    @property
    def output_path(self) -> Path:
        path = Path(self.output_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @classmethod
    def config_file(cls) -> Path:
        return get_app_data_dir() / "config.json"

    @classmethod
    def load(cls) -> "AppConfig":
        cfg_file = cls.config_file()
        if cfg_file.exists():
            try:
                data = json.loads(cfg_file.read_text(encoding="utf-8"))
                valid_fields = {f for f in cls.__dataclass_fields__}
                filtered = {k: v for k, v in data.items() if k in valid_fields}
                return cls(**filtered)
            except Exception:
                pass
        return cls()

    def save(self) -> None:
        cfg_file = self.config_file()
        cfg_file.parent.mkdir(parents=True, exist_ok=True)
        cfg_file.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
