"""Unit & Python<->JS cross-compatibility tests for JSON backup and 6-digit code sync."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from zpevnik.core.songbook_db import SongBookDB
from zpevnik.core.songbook_sync import (
    BACKUP_FORMAT,
    decrypt_sync_payload,
    derive_sync_topic,
    download_songbook_by_code,
    encrypt_sync_payload,
    export_songbook_dict,
    export_songbook_json_file,
    format_sync_code,
    import_songbook_dict,
    import_songbook_json_file,
    normalize_sync_code,
    upload_songbook_by_code,
)


def test_json_backup_export_merge_and_replace(tmp_path: Path) -> None:
    db1 = SongBookDB(tmp_path / "db1.db")
    f_rock = db1.create_folder("Rock")
    f_camp = db1.create_folder("Táborák")
    s1 = db1.add_song("Pohoda", "Kabát", "[E]Když se [A]ráno [H]vzbudím", transpose_offset=2)
    s2 = db1.add_song("Stánky", "Nedvědi", "[D]U stánků [G]na levnou [A]krásu")
    db1.set_song_folders(s1.id, [f_rock.id])
    db1.set_song_folders(s2.id, [f_camp.id])

    json_file = export_songbook_json_file(db1, tmp_path / "backup.json")
    assert json_file.is_file()
    raw = json.loads(json_file.read_text(encoding="utf-8"))
    assert raw["format"] == BACKUP_FORMAT
    assert len(raw["songs"]) == 2
    assert len(raw["folders"]) == 2

    # Merge into a second DB that already has 1 local song
    db2 = SongBookDB(tmp_path / "db2.db")
    db2.add_song("Lokální", "Autor", "[C]Text")
    stats = import_songbook_json_file(db2, json_file, mode="merge")
    assert stats.added_songs == 2
    assert stats.added_folders == 2
    assert len(db2.list_songs()) == 3

    # Re-importing identical backup skips duplicates cleanly
    stats2 = import_songbook_json_file(db2, json_file, mode="merge")
    assert stats2.added_songs == 0
    assert stats2.skipped_songs == 2

    # Replace mode wipes existing and keeps only backup songs
    stats3 = import_songbook_json_file(db2, json_file, mode="replace")
    assert stats3.added_songs == 2
    assert len(db2.list_songs()) == 2
    loaded_pohoda = next(s for s in db2.list_songs() if s.title == "Pohoda")
    assert loaded_pohoda.transpose_offset == 2


def test_encrypted_6digit_code_roundtrip_and_tamper_detection() -> None:
    assert normalize_sync_code("482-915") == "482915"
    assert format_sync_code("482915") == "482 915"
    with pytest.raises(ValueError):
        normalize_sync_code("12345")

    payload = {"format": BACKUP_FORMAT, "songs": [{"title": "Žlutý pes", "content": "[C]Česká diakritika ěščřžýáíé"}]}
    blob = encrypt_sync_payload(payload, "482915")
    assert blob[:4] == b"ZPV1"

    decrypted = decrypt_sync_payload(blob, "482 915")
    assert decrypted == payload

    # Wrong code fails HMAC check
    with pytest.raises(ValueError, match="nesouhlasí"):
        decrypt_sync_payload(blob, "999999")

    # Tampered byte fails HMAC check
    tampered = bytearray(blob)
    tampered[22] ^= 0xFF
    with pytest.raises(ValueError, match="nesouhlasí"):
        decrypt_sync_payload(bytes(tampered), "482915")


def test_python_and_pwa_js_crypto_are_100_percent_compatible() -> None:
    """Verify Python <-> docs/js/sync.js topic derivation and encryption/decryption match byte-for-byte."""
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("node not available")

    sync_js = Path(__file__).resolve().parents[1] / "docs" / "js" / "sync.js"
    code = "731904"
    py_topic = derive_sync_topic(code)
    payload = {
        "format": BACKUP_FORMAT,
        "folders": [{"name": "Táborák"}],
        "songs": [{"title": "Řekni kde ty kytky jsou", "artist": "Marie Rottrová", "content": "[C]Řekni [Ami]kde"}],
    }
    py_blob_b64 = base64.b64encode(encrypt_sync_payload(payload, code)).decode("ascii")

    js_script = f"""
    const fs = require('fs');
    const vm = require('vm');
    const webcrypto = require('crypto').webcrypto;
    const sandbox = {{
      window: {{}},
      crypto: webcrypto,
      TextEncoder,
      TextDecoder,
      fetch: () => {{}},
    }};
    vm.runInNewContext(fs.readFileSync({json.dumps(str(sync_js))}, 'utf8'), sandbox);
    const Sync = sandbox.window.ZpevnikSync;

    const topic = Sync.deriveSyncTopic({json.dumps(code)});
    const pyBlob = Uint8Array.from(Buffer.from({json.dumps(py_blob_b64)}, 'base64'));
    const decFromPy = Sync.decryptSyncPayload(pyBlob, {json.dumps(code)});
    const jsBlob = Sync.encryptSyncPayload(decFromPy, {json.dumps(code)});
    console.log(JSON.stringify({{
      topic,
      decFromPy,
      jsBlobB64: Buffer.from(jsBlob).toString('base64'),
    }}));
    """

    proc = subprocess.run([node_bin, "-e", js_script], capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout)

    assert out["topic"] == py_topic
    assert out["decFromPy"] == payload

    # Now decrypt the JS-encrypted blob back in Python!
    js_blob = base64.b64decode(out["jsBlobB64"])
    assert decrypt_sync_payload(js_blob, code) == payload


def test_upload_and_download_via_ntfy_relay_mocked(tmp_path: Path) -> None:
    db = SongBookDB(tmp_path / "relay.db")
    db.add_song("Anděl", "Karel Kryl", "[C]Z rozmlácenýho [Ami]kostela")

    stored_blob: dict[str, bytes] = {}

    def _fake_put(url, data, headers, timeout):
        stored_blob["data"] = data
        resp = MagicMock()
        resp.status_code = 200
        return resp

    def _fake_get(url, timeout):
        resp = MagicMock()
        resp.status_code = 200
        if "/json?poll=1" in url:
            resp.text = json.dumps({
                "event": "message",
                "attachment": {"url": "https://ntfy.sh/file/abc123.bin"},
            })
        else:
            resp.content = stored_blob["data"]
        return resp

    with (
        patch("zpevnik.core.songbook_sync.requests.put", side_effect=_fake_put),
        patch("zpevnik.core.songbook_sync.requests.get", side_effect=_fake_get),
    ):
        code, s_cnt, f_cnt = upload_songbook_by_code(db, code="123456")
        assert code == "123456"
        assert s_cnt == 1 and f_cnt == 0

        downloaded = download_songbook_by_code("123 456")
        assert downloaded["songs"][0]["title"] == "Anděl"
        assert downloaded["songs"][0]["artist"] == "Karel Kryl"
