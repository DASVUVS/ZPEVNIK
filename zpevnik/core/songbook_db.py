"""Offline SQLite songbook database persisted in %APPDATA%/Zpevnik/songbook.db."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from zpevnik.config import get_app_data_dir
from zpevnik.core.songbook_chords import auto_convert_to_chordpro, estimate_key


@dataclass
class SongRecord:
    """Single song stored in the local SongBook database."""

    id: int | None
    title: str
    artist: str
    key: str
    source: str
    source_url: str
    content: str               # Unified ChordPro format: [Ami]Text...
    transpose_offset: int = 0
    created_at: str = ""


@dataclass
class FolderRecord:
    """User-created custom folder for organizing SongBook songs."""

    id: int
    name: str
    song_count: int = 0
    created_at: str = ""


class SongBookDB:
    """SQLite persistence layer for offline SongBook songs and custom folders."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else (get_app_data_dir() / "songbook.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS songs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL DEFAULT '',
                    song_key TEXT NOT NULL DEFAULT '—',
                    source TEXT NOT NULL DEFAULT 'Ruční',
                    source_url TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    transpose_offset INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS folders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS song_folders (
                    song_id INTEGER NOT NULL,
                    folder_id INTEGER NOT NULL,
                    PRIMARY KEY (song_id, folder_id),
                    FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE,
                    FOREIGN KEY (folder_id) REFERENCES folders(id) ON DELETE CASCADE
                )
                """
            )
            conn.commit()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> SongRecord:
        return SongRecord(
            id=int(row["id"]),
            title=str(row["title"]),
            artist=str(row["artist"]),
            key=str(row["song_key"]),
            source=str(row["source"]),
            source_url=str(row["source_url"]),
            content=str(row["content"]),
            transpose_offset=int(row["transpose_offset"]),
            created_at=str(row["created_at"]),
        )

    def list_songs(self) -> list[SongRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM songs ORDER BY created_at DESC, id DESC").fetchall()
        return [self._row_to_record(r) for r in rows]

    def get_song(self, song_id: int) -> SongRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
        return self._row_to_record(row) if row else None

    def add_song(
        self,
        title: str,
        artist: str,
        content: str,
        key: str = "",
        source: str = "Ruční",
        source_url: str = "",
        transpose_offset: int = 0,
    ) -> SongRecord:
        clean_title = title.strip() or "Bez názvu"
        clean_artist = artist.strip()
        clean_key = key.strip() or estimate_key(content)
        created = datetime.now().strftime("%Y-%m-%d %H:%M")

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO songs (title, artist, song_key, source, source_url, content, transpose_offset, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (clean_title, clean_artist, clean_key, source.strip() or "Ruční", source_url.strip(), content, int(transpose_offset), created),
            )
            conn.commit()
            new_id = int(cur.lastrowid)
        return SongRecord(
            id=new_id,
            title=clean_title,
            artist=clean_artist,
            key=clean_key,
            source=source.strip() or "Ruční",
            source_url=source_url.strip(),
            content=content,
            transpose_offset=int(transpose_offset),
            created_at=created,
        )

    def update_song(
        self,
        song_id: int,
        title: str,
        artist: str,
        content: str,
        key: str = "",
        transpose_offset: int = 0,
    ) -> SongRecord | None:
        clean_title = title.strip() or "Bez názvu"
        clean_artist = artist.strip()
        clean_key = key.strip() or estimate_key(content)
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE songs
                SET title = ?, artist = ?, song_key = ?, content = ?, transpose_offset = ?
                WHERE id = ?
                """,
                (clean_title, clean_artist, clean_key, content, int(transpose_offset), song_id),
            )
            conn.commit()
        return self.get_song(song_id)

    def update_transpose(self, song_id: int, offset: int) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE songs SET transpose_offset = ? WHERE id = ?", (int(offset), song_id))
            conn.commit()

    def delete_song(self, song_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM song_folders WHERE song_id = ?", (song_id,))
            conn.execute("DELETE FROM songs WHERE id = ?", (song_id,))
            conn.commit()

    # ------------------------------------------------------------------
    # Custom Folders (Playlists / Categories)
    # ------------------------------------------------------------------
    def list_folders(self) -> list[FolderRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT f.id, f.name, f.created_at, COUNT(sf.song_id) AS song_count
                FROM folders f
                LEFT JOIN song_folders sf ON sf.folder_id = f.id
                GROUP BY f.id
                ORDER BY f.name COLLATE NOCASE ASC
                """
            ).fetchall()
        return [
            FolderRecord(
                id=int(r["id"]),
                name=str(r["name"]),
                song_count=int(r["song_count"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def create_folder(self, name: str) -> FolderRecord:
        clean = name.strip()
        if not clean:
            raise ValueError("Název složky nesmí být prázdný.")
        created = datetime.now().strftime("%Y-%m-%d %H:%M")
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO folders (name, created_at) VALUES (?, ?)",
                    (clean, created),
                )
                conn.commit()
                new_id = int(cur.lastrowid)
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Složka „{clean}“ už existuje.") from exc
        return FolderRecord(id=new_id, name=clean, song_count=0, created_at=created)

    def rename_folder(self, folder_id: int, new_name: str) -> FolderRecord | None:
        clean = new_name.strip()
        if not clean:
            raise ValueError("Název složky nesmí být prázdný.")
        try:
            with self._connect() as conn:
                conn.execute("UPDATE folders SET name = ? WHERE id = ?", (clean, int(folder_id)))
                conn.commit()
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Složka „{clean}“ už existuje.") from exc
        for f in self.list_folders():
            if f.id == int(folder_id):
                return f
        return None

    def delete_folder(self, folder_id: int) -> None:
        """Delete a folder without deleting any songs inside it."""
        with self._connect() as conn:
            conn.execute("DELETE FROM song_folders WHERE folder_id = ?", (int(folder_id),))
            conn.execute("DELETE FROM folders WHERE id = ?", (int(folder_id),))
            conn.commit()

    def get_song_folder_ids(self, song_id: int) -> set[int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT folder_id FROM song_folders WHERE song_id = ?",
                (int(song_id),),
            ).fetchall()
        return {int(r["folder_id"]) for r in rows}

    def set_song_folders(self, song_id: int, folder_ids: list[int] | set[int]) -> None:
        sid = int(song_id)
        unique_ids = sorted({int(fid) for fid in folder_ids})
        with self._connect() as conn:
            conn.execute("DELETE FROM song_folders WHERE song_id = ?", (sid,))
            for fid in unique_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO song_folders (song_id, folder_id) VALUES (?, ?)",
                    (sid, fid),
                )
            conn.commit()

    def add_song_to_folder(self, song_id: int, folder_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO song_folders (song_id, folder_id) VALUES (?, ?)",
                (int(song_id), int(folder_id)),
            )
            conn.commit()

    def remove_song_from_folder(self, song_id: int, folder_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM song_folders WHERE song_id = ? AND folder_id = ?",
                (int(song_id), int(folder_id)),
            )
            conn.commit()

    def get_all_song_folder_map(self) -> dict[int, list[int]]:
        """Return mapping of song_id -> list of folder_ids for fast library filtering."""
        mapping: dict[int, list[int]] = {}
        with self._connect() as conn:
            rows = conn.execute("SELECT song_id, folder_id FROM song_folders").fetchall()
        for r in rows:
            mapping.setdefault(int(r["song_id"]), []).append(int(r["folder_id"]))
        return mapping

    def import_text_file(self, file_path: str | Path) -> SongRecord:
        """Import a .txt, .cho, or .chopro file into the database with ChordPro directive parsing."""
        p = Path(file_path)
        raw = p.read_text(encoding="utf-8", errors="replace")

        title = ""
        artist = ""
        key = ""
        body_lines: list[str] = []

        for line in raw.splitlines():
            m_t = re.match(r"^\{\s*(?:title|t)\s*:\s*(.+?)\s*\}$", line.strip(), flags=re.IGNORECASE)
            if m_t:
                title = m_t.group(1).strip()
                continue
            m_a = re.match(r"^\{\s*(?:artist|subtitle|st)\s*:\s*(.+?)\s*\}$", line.strip(), flags=re.IGNORECASE)
            if m_a:
                artist = m_a.group(1).strip()
                continue
            m_k = re.match(r"^\{\s*key\s*:\s*(.+?)\s*\}$", line.strip(), flags=re.IGNORECASE)
            if m_k:
                key = m_k.group(1).strip()
                continue
            body_lines.append(line)

        if not title:
            stem = p.stem
            if " - " in stem:
                parts = stem.split(" - ", 1)
                artist = artist or parts[0].strip()
                title = parts[1].strip()
            else:
                title = stem

        chordpro = auto_convert_to_chordpro("\n".join(body_lines))
        return self.add_song(
            title=title,
            artist=artist,
            content=chordpro,
            key=key,
            source=f"Import ({p.suffix.lstrip('.').lower() or 'txt'})",
        )
