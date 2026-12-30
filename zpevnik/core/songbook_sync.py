"""SongBook cross-device sync & backup (JSON file + encrypted 6-digit internet transfer code).

Both Desktop (Python) and Mobile/Tablet PWA (JavaScript) implement the exact same:
1. JSON backup schema (`zpevnik_backup_v1`) with songs, folders, and transpose offsets.
2. Temporary 6-digit code transfer over HTTPS (`ntfy.sh` ephemeral topic relay) with
   end-to-end SHA-256 CTR stream encryption + HMAC-SHA256 authentication derived from
   the 6-digit code, working across different Wi-Fi / mobile networks with zero server setup.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from zpevnik.core.songbook_db import SongBookDB

BACKUP_FORMAT = "zpevnik_backup_v1"
NTFY_BASE_URL = "https://ntfy.sh"
CODE_VALIDITY_HINT = "1 hodina"


@dataclass
class SyncImportStats:
    """Summary of an import/merge operation."""

    added_songs: int = 0
    updated_songs: int = 0
    skipped_songs: int = 0
    added_folders: int = 0


# ---------------------------------------------------------------------------
# JSON Backup Export & Import
# ---------------------------------------------------------------------------
def export_songbook_dict(db: SongBookDB) -> dict[str, Any]:
    """Serialize all songs, folders, and folder memberships into a portable dict."""
    folders = db.list_folders()
    folder_id_to_name = {f.id: f.name for f in folders}
    song_folder_map = db.get_all_song_folder_map()
    songs = db.list_songs()

    songs_payload: list[dict[str, Any]] = []
    for s in songs:
        f_ids = song_folder_map.get(s.id or -1, [])
        f_names = [folder_id_to_name[fid] for fid in f_ids if fid in folder_id_to_name]
        songs_payload.append(
            {
                "title": s.title,
                "artist": s.artist,
                "key": s.key,
                "source": s.source,
                "source_url": s.source_url,
                "content": s.content,
                "transpose_offset": int(s.transpose_offset),
                "created_at": s.created_at,
                "folders": f_names,
            }
        )

    return {
        "format": BACKUP_FORMAT,
        "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "app": "Zpěvník",
        "folders": [{"name": f.name} for f in folders],
        "songs": songs_payload,
    }


def export_songbook_json_file(db: SongBookDB, dest_path: str | Path) -> Path:
    """Write the complete songbook backup to a UTF-8 JSON file."""
    out = Path(dest_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = export_songbook_dict(db)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def import_songbook_dict(db: SongBookDB, payload: dict[str, Any], mode: str = "merge") -> SyncImportStats:
    """Import songs and folders from a `zpevnik_backup_v1` dict into SongBookDB.

    `mode`:
      - "merge": keeps existing songs/folders, adds missing ones, updates matching (title+artist) if changed.
      - "replace": clears existing songs & folders first, then imports everything from payload.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("songs"), list):
        raise ValueError("Neplatný formát zálohy Zpěvníku (chybí seznam písniček).")

    stats = SyncImportStats()

    if mode == "replace":
        for existing in db.list_songs():
            if existing.id is not None:
                db.delete_song(existing.id)
        for existing_folder in db.list_folders():
            db.delete_folder(existing_folder.id)

    # Ensure folders exist (case-insensitive map)
    existing_folders = {f.name.lower(): f.id for f in db.list_folders()}

    def _ensure_folder(name: str) -> int | None:
        clean = str(name or "").strip()
        if not clean:
            return None
        key = clean.lower()
        if key in existing_folders:
            return existing_folders[key]
        created = db.create_folder(clean)
        existing_folders[key] = created.id
        stats.added_folders += 1
        return created.id

    for f_obj in payload.get("folders") or []:
        fname = f_obj.get("name") if isinstance(f_obj, dict) else str(f_obj)
        _ensure_folder(fname)

    # Map existing songs by (title.lower(), artist.lower()) for smart merge
    existing_songs_by_key = {
        (s.title.strip().lower(), s.artist.strip().lower()): s for s in db.list_songs()
    }

    for item in payload.get("songs") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        content = str(item.get("content") or "")
        if not title and not content.strip():
            continue
        artist = str(item.get("artist") or "").strip()
        key = str(item.get("key") or "").strip()
        source = str(item.get("source") or "Import").strip()
        source_url = str(item.get("source_url") or "").strip()
        try:
            transpose_offset = int(item.get("transpose_offset") or 0)
        except (TypeError, ValueError):
            transpose_offset = 0

        folder_names = item.get("folders") or []
        folder_ids: list[int] = []
        for fn in folder_names:
            fid = _ensure_folder(str(fn))
            if fid is not None:
                folder_ids.append(fid)

        dedup_key = (title.lower(), artist.lower())
        existing = existing_songs_by_key.get(dedup_key)

        if existing is not None and existing.id is not None:
            changed = (
                existing.content != content
                or int(existing.transpose_offset) != transpose_offset
                or (key and existing.key != key)
            )
            if changed:
                db.update_song(
                    existing.id,
                    title=title or existing.title,
                    artist=artist,
                    content=content,
                    key=key or existing.key,
                    transpose_offset=transpose_offset,
                )
                stats.updated_songs += 1
            else:
                stats.skipped_songs += 1
            if folder_ids:
                current_fids = db.get_song_folder_ids(existing.id)
                db.set_song_folders(existing.id, current_fids | set(folder_ids))
        else:
            added = db.add_song(
                title=title or "Bez názvu",
                artist=artist,
                content=content,
                key=key,
                source=source,
                source_url=source_url,
                transpose_offset=transpose_offset,
            )
            if added.id is not None:
                existing_songs_by_key[dedup_key] = added
                if folder_ids:
                    db.set_song_folders(added.id, folder_ids)
            stats.added_songs += 1

    return stats


def import_songbook_json_file(db: SongBookDB, file_path: str | Path, mode: str = "merge") -> SyncImportStats:
    """Read a JSON backup file and import it into SongBookDB."""
    raw = Path(file_path).read_text(encoding="utf-8")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Soubor není platný JSON: {exc}") from exc
    return import_songbook_dict(db, payload, mode=mode)


# ---------------------------------------------------------------------------
# 6-Digit Temporary Internet Transfer Code (E2E Encrypted over ntfy.sh)
# ---------------------------------------------------------------------------
def normalize_sync_code(raw_code: str) -> str:
    """Extract and validate a 6-digit sync code (allows spaces or dashes like '482-915')."""
    digits = re.sub(r"\D+", "", str(raw_code or ""))
    if len(digits) != 6:
        raise ValueError("Přenosový kód musí mít přesně 6 číslic (např. 482 915).")
    return digits


def generate_sync_code() -> str:
    """Generate a cryptographically random 6-digit code."""
    return f"{secrets.randbelow(1_000_000):06d}"


def format_sync_code(code: str) -> str:
    """Format '482915' as '482 915' for easy reading."""
    digits = normalize_sync_code(code)
    return f"{digits[:3]} {digits[3:]}"


def derive_sync_topic(code: str) -> str:
    """Deterministically derive an unguessable ntfy topic name from the 6-digit code."""
    digits = normalize_sync_code(code)
    digest = hashlib.sha256(f"zpevnik-topic-v1:{digits}".encode("utf-8")).hexdigest()
    return f"zpevnik_sync_{digest[:24]}"


def _derive_keys(code: str) -> tuple[bytes, bytes]:
    digits = normalize_sync_code(code)
    enc_key = hashlib.sha256(f"zpevnik-enc-v1:{digits}".encode("utf-8")).digest()
    mac_key = hashlib.sha256(f"zpevnik-mac-v1:{digits}".encode("utf-8")).digest()
    return enc_key, mac_key


def _sha256_ctr_xor(data: bytes, enc_key: bytes, nonce: bytes) -> bytes:
    """Portable SHA-256 CTR stream cipher (identical in Python and JS without external libs)."""
    out = bytearray(len(data))
    offset = 0
    counter = 0
    total = len(data)
    while offset < total:
        ctr_bytes = counter.to_bytes(4, "big")
        keystream = hashlib.sha256(enc_key + nonce + ctr_bytes).digest()
        chunk_len = min(32, total - offset)
        for i in range(chunk_len):
            out[offset + i] = data[offset + i] ^ keystream[i]
        offset += chunk_len
        counter += 1
    return bytes(out)


def encrypt_sync_payload(payload: dict[str, Any], code: str) -> bytes:
    """Encrypt a JSON dict into binary blob: [magic 4B 'ZPV1'][nonce 16B][ciphertext][hmac 32B]."""
    enc_key, mac_key = _derive_keys(code)
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    nonce = secrets.token_bytes(16)
    ciphertext = _sha256_ctr_xor(plaintext, enc_key, nonce)
    header_and_body = b"ZPV1" + nonce + ciphertext
    tag = hmac.new(mac_key, header_and_body, hashlib.sha256).digest()
    return header_and_body + tag


def decrypt_sync_payload(blob: bytes, code: str) -> dict[str, Any]:
    """Verify HMAC and decrypt a binary blob produced by `encrypt_sync_payload`."""
    if len(blob) < 4 + 16 + 32 or blob[:4] != b"ZPV1":
        raise ValueError("Stažená data nejsou platný balíček Zpěvníku.")
    enc_key, mac_key = _derive_keys(code)
    header_and_body = blob[:-32]
    received_tag = blob[-32:]
    expected_tag = hmac.new(mac_key, header_and_body, hashlib.sha256).digest()
    if not hmac.compare_digest(received_tag, expected_tag):
        raise ValueError("Kód nesouhlasí nebo byla data poškozena.")
    nonce = blob[4:20]
    ciphertext = blob[20:-32]
    plaintext = _sha256_ctr_xor(ciphertext, enc_key, nonce)
    return json.loads(plaintext.decode("utf-8"))


def upload_songbook_by_code(
    db: SongBookDB,
    code: str | None = None,
    base_url: str = NTFY_BASE_URL,
) -> tuple[str, int, int]:
    """Encrypt and upload the songbook under a temporary 6-digit code.

    Returns (six_digit_code, songs_count, folders_count).
    """
    sync_code = normalize_sync_code(code) if code else generate_sync_code()
    payload = export_songbook_dict(db)
    blob = encrypt_sync_payload(payload, sync_code)
    topic = derive_sync_topic(sync_code)

    url = f"{base_url.rstrip('/')}/{topic}"
    resp = requests.put(
        url,
        data=blob,
        headers={
            "Filename": "zpevnik_sync.bin",
            "Title": "Zpevnik Sync",
        },
        timeout=30,
    )
    if resp.status_code not in (200, 201, 202):
        raise RuntimeError(f"Přenosový server vrátil chybu ({resp.status_code}). Zkuste to znovu.")

    return sync_code, len(payload["songs"]), len(payload["folders"])


def download_songbook_by_code(
    raw_code: str,
    base_url: str = NTFY_BASE_URL,
) -> dict[str, Any]:
    """Download and decrypt a songbook payload uploaded with a 6-digit code."""
    sync_code = normalize_sync_code(raw_code)
    topic = derive_sync_topic(sync_code)
    poll_url = f"{base_url.rstrip('/')}/{topic}/json?poll=1&since=1h"

    resp = requests.get(poll_url, timeout=20)
    if resp.status_code != 200:
        raise RuntimeError(f"Nepodařilo se kontaktovat přenosový server ({resp.status_code}).")

    attachment_url = ""
    for line in resp.text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            evt = json.loads(line)
        except json.JSONDecodeError:
            continue
        if evt.get("event") == "message":
            att = evt.get("attachment") or {}
            if isinstance(att, dict) and att.get("url"):
                attachment_url = str(att["url"])

    if not attachment_url:
        raise RuntimeError(
            "Kód nebyl nalezen nebo už vypršel (platnost je 1 hodina). "
            "Zkontrolujte prosím správnost všech 6 číslic."
        )

    bin_resp = requests.get(attachment_url, timeout=30)
    if bin_resp.status_code != 200:
        raise RuntimeError(f"Nepodařilo se stáhnout data zálohy ({bin_resp.status_code}).")

    return decrypt_sync_payload(bin_resp.content, sync_code)
