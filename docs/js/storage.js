/**
 * Offline localStorage persistence + zpevnik_backup_v1 JSON export/import
 * (100% compatible with Desktop zpevnik/core/songbook_sync.py).
 */

const STORAGE_KEY = "zpevnik_pwa_data_v1";
const SETTINGS_KEY = "zpevnik_pwa_settings_v1";
const BACKUP_FORMAT = "zpevnik_backup_v1";

function nowStamp() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function makeId() {
  return "id_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 8);
}

function defaultState() {
  return {
    folders: [],
    songs: [],
  };
}

function loadState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return defaultState();
    const parsed = JSON.parse(raw);
    return {
      folders: Array.isArray(parsed.folders) ? parsed.folders : [],
      songs: Array.isArray(parsed.songs) ? parsed.songs : [],
    };
  } catch {
    return defaultState();
  }
}

function saveState(state) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
}

function loadSettings() {
  const defaults = {
    notation: "cz",
    fontSize: 16,
    wakeLock: true,
    stickyControls: true,
    scrollSpeed: 4,
  };
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return defaults;
    return { ...defaults, ...JSON.parse(raw) };
  } catch {
    return defaults;
  }
}

function saveSettings(settings) {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
}

function exportBackupObject(state) {
  const folderNames = new Set(state.folders.map((f) => f.name));
  return {
    format: BACKUP_FORMAT,
    exported_at: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
    app: "Zpěvník",
    folders: state.folders.map((f) => ({ name: f.name })),
    songs: state.songs.map((s) => ({
      title: s.title,
      artist: s.artist || "",
      key: s.key || "—",
      source: s.source || "Ruční",
      source_url: s.source_url || "",
      content: s.content || "",
      transpose_offset: Number(s.transpose_offset) || 0,
      created_at: s.created_at || nowStamp(),
      folders: (s.folders || []).filter((fn) => folderNames.has(fn)),
    })),
  };
}

function importBackupObject(state, payload, mode = "merge") {
  if (!payload || typeof payload !== "object" || !Array.isArray(payload.songs)) {
    throw new Error("Neplatný formát zálohy Zpěvníku (chybí seznam písniček).");
  }

  const stats = {
    added_songs: 0,
    updated_songs: 0,
    skipped_songs: 0,
    added_folders: 0,
  };

  if (mode === "replace") {
    state.folders = [];
    state.songs = [];
  }

  const folderMap = new Map(state.folders.map((f) => [f.name.toLowerCase(), f.name]));

  const ensureFolder = (name) => {
    const clean = String(name || "").trim();
    if (!clean) return null;
    const key = clean.toLowerCase();
    if (folderMap.has(key)) return folderMap.get(key);
    state.folders.push({ id: makeId(), name: clean, created_at: nowStamp() });
    folderMap.set(key, clean);
    stats.added_folders++;
    return clean;
  };

  for (const fObj of payload.folders || []) {
    const fname = typeof fObj === "object" && fObj ? fObj.name : String(fObj);
    ensureFolder(fname);
  }

  const songsByKey = new Map(
    state.songs.map((s) => [`${(s.title || "").trim().toLowerCase()}||${(s.artist || "").trim().toLowerCase()}`, s])
  );

  for (const item of payload.songs) {
    if (!item || typeof item !== "object") continue;
    const title = String(item.title || "").trim();
    const content = String(item.content || "");
    if (!title && !content.trim()) continue;
    const artist = String(item.artist || "").trim();
    const key = String(item.key || "").trim() || window.ZpevnikChords.estimateKey(content);
    const source = String(item.source || "Import").trim();
    const source_url = String(item.source_url || "").trim();
    const transpose_offset = parseInt(item.transpose_offset || 0, 10) || 0;
    const created_at = String(item.created_at || nowStamp());

    const resolvedFolders = [];
    for (const fn of item.folders || []) {
      const canonical = ensureFolder(fn);
      if (canonical && !resolvedFolders.includes(canonical)) {
        resolvedFolders.push(canonical);
      }
    }

    const dedupKey = `${title.toLowerCase()}||${artist.toLowerCase()}`;
    const existing = songsByKey.get(dedupKey);
    if (existing) {
      const changed =
        existing.content !== content ||
        (Number(existing.transpose_offset) || 0) !== transpose_offset ||
        (key && existing.key !== key);
      if (changed) {
        existing.title = title || existing.title;
        existing.artist = artist;
        existing.content = content;
        existing.key = key || existing.key;
        existing.transpose_offset = transpose_offset;
        stats.updated_songs++;
      } else {
        stats.skipped_songs++;
      }
      if (resolvedFolders.length) {
        const merged = new Set([...(existing.folders || []), ...resolvedFolders]);
        existing.folders = [...merged];
      }
    } else {
      const newSong = {
        id: makeId(),
        title: title || "Bez názvu",
        artist,
        key,
        source,
        source_url,
        content,
        transpose_offset,
        created_at,
        folders: resolvedFolders,
      };
      state.songs.unshift(newSong);
      songsByKey.set(dedupKey, newSong);
      stats.added_songs++;
    }
  }

  state.folders.sort((a, b) => a.name.localeCompare(b.name, "cs"));
  saveState(state);
  return stats;
}

function parseSingleTextSongFile(filename, rawText) {
  let title = "";
  let artist = "";
  let key = "";
  const bodyLines = [];

  for (const line of String(rawText || "").split(/\r?\n/)) {
    const trimmed = line.trim();
    const mt = /^\{\s*(?:title|t)\s*:\s*(.+?)\s*\}$/i.exec(trimmed);
    if (mt) { title = mt[1].trim(); continue; }
    const ma = /^\{\s*(?:artist|subtitle|st)\s*:\s*(.+?)\s*\}$/i.exec(trimmed);
    if (ma) { artist = ma[1].trim(); continue; }
    const mk = /^\{\s*key\s*:\s*(.+?)\s*\}$/i.exec(trimmed);
    if (mk) { key = mk[1].trim(); continue; }
    bodyLines.push(line);
  }

  if (!title) {
    const stem = String(filename || "Bez názvu").replace(/\.[^.]+$/, "");
    if (stem.includes(" - ")) {
      const idx = stem.indexOf(" - ");
      artist = artist || stem.slice(0, idx).trim();
      title = stem.slice(idx + 3).trim();
    } else {
      title = stem;
    }
  }

  const content = window.ZpevnikChords.autoConvertToChordPro(bodyLines.join("\n"));
  return {
    id: makeId(),
    title: title || "Bez názvu",
    artist,
    key: key || window.ZpevnikChords.estimateKey(content),
    source: "Import",
    source_url: "",
    content,
    transpose_offset: 0,
    created_at: nowStamp(),
    folders: [],
  };
}

window.ZpevnikStorage = {
  nowStamp,
  makeId,
  loadState,
  saveState,
  loadSettings,
  saveSettings,
  exportBackupObject,
  importBackupObject,
  parseSingleTextSongFile,
};
