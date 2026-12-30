/**
 * Main interactive PWA controller for Zpěvník (Android / iOS / Tablet / Web).
 */

(() => {
  const {
    autoConvertToChordPro,
    estimateKey,
    extractUniqueChords,
    renderChordProToHtml,
    transposeChord,
    escapeHtml,
  } = window.ZpevnikChords;
  const { renderChordDiagramSvg } = window.ZpevnikDiagrams;
  const Storage = window.ZpevnikStorage;
  const Sync = window.ZpevnikSync;

  let state = Storage.loadState();
  let settings = Storage.loadSettings();
  let activeTab = "library";
  let activeFolder = null; // null = all songs, string = folder name
  let currentSongId = null;
  let editingSongId = null;
  let autoScrollRunning = false;
  let autoScrollFrame = null;
  let autoScrollLastTs = 0;
  let autoScrollAccum = 0;
  let wakeLockSentinel = null;
  let deferredInstallPrompt = null;
  let toastTimer = null;

  const $ = (id) => document.getElementById(id);

  // ==================== SERVICE WORKER & PWA INSTALL ====================
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("./sw.js").catch(() => {});
    });
  }

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    $("btn-pwa-install").classList.remove("hidden");
  });

  function updateOnlineBadge() {
    const el = $("offline-indicator");
    if (navigator.onLine) {
      el.textContent = "Online • Offline připraveno";
      el.classList.remove("is-offline");
    } else {
      el.textContent = "Offline režim (vše funguje)";
      el.classList.add("is-offline");
    }
  }
  window.addEventListener("online", updateOnlineBadge);
  window.addEventListener("offline", updateOnlineBadge);

  // ==================== TOAST ====================
  function showToast(msg) {
    const t = $("toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.add("hidden"), 2800);
  }

  // ==================== WAKE LOCK ====================
  async function requestWakeLock() {
    if (!settings.wakeLock || !("wakeLock" in navigator)) return;
    try {
      wakeLockSentinel = await navigator.wakeLock.request("screen");
    } catch {
      // ignore unsupported/denied wake lock
    }
  }

  function releaseWakeLock() {
    if (wakeLockSentinel) {
      wakeLockSentinel.release().catch(() => {});
      wakeLockSentinel = null;
    }
  }

  // ==================== NAVIGATION ====================
  function switchTab(tab) {
    stopAutoScroll();
    releaseWakeLock();
    activeTab = tab;
    currentSongId = null;

    $("main-header").classList.remove("hidden");
    $("bottom-nav").classList.remove("hidden");

    for (const v of ["library", "sync", "settings", "reader"]) {
      $(`view-${v}`).classList.toggle("active", v === tab);
    }
    document.querySelectorAll(".nav-tab").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tab);
    });

    if (tab === "library") renderLibrary();
    if (tab === "settings") renderSettings();
  }

  // ==================== LIBRARY VIEW ====================
  function renderFolders() {
    const wrap = $("folder-pills");
    const counts = new Map();
    for (const s of state.songs) {
      for (const fn of s.folders || []) {
        counts.set(fn, (counts.get(fn) || 0) + 1);
      }
    }

    const pills = [
      `<button type="button" class="pill ${activeFolder === null ? "active" : ""}" data-folder="">Všechny (${state.songs.length})</button>`,
      ...state.folders.map((f) => {
        const c = counts.get(f.name) || 0;
        const active = activeFolder === f.name ? "active" : "";
        return `<button type="button" class="pill ${active}" data-folder="${escapeHtml(f.name)}">📁 ${escapeHtml(f.name)} (${c})</button>`;
      }),
    ];
    wrap.innerHTML = pills.join("");

    wrap.querySelectorAll(".pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeFolder = btn.dataset.folder || null;
        renderLibrary();
      });
    });

    const manageBar = $("folder-manage-bar");
    if (activeFolder) {
      manageBar.classList.remove("hidden");
      $("active-folder-label").textContent = `Složka: ${activeFolder}`;
    } else {
      manageBar.classList.add("hidden");
    }
  }

  function renderLibrary() {
    renderFolders();
    const query = ($("search-input").value || "").trim().toLowerCase();
    const listEl = $("song-list");
    const emptyEl = $("empty-state");

    const filtered = state.songs.filter((s) => {
      if (activeFolder && !(s.folders || []).includes(activeFolder)) return false;
      if (query) {
        const hay = `${s.title} ${s.artist} ${s.key}`.toLowerCase();
        if (!hay.includes(query)) return false;
      }
      return true;
    });

    if (!filtered.length) {
      listEl.innerHTML = "";
      emptyEl.classList.remove("hidden");
      return;
    }

    emptyEl.classList.add("hidden");
    listEl.innerHTML = filtered
      .map((s) => {
        const off = Number(s.transpose_offset) || 0;
        const displayKey = s.key && s.key !== "—"
          ? transposeChord(s.key, off, settings.notation)
          : "—";
        const transTag = off !== 0 ? `<span class="muted small">${off > 0 ? "+" : ""}${off}</span>` : "";
        return `
          <button type="button" class="song-card" data-song-id="${escapeHtml(s.id)}">
            <div class="song-card-main">
              <div class="song-card-title">${escapeHtml(s.title)}</div>
              <div class="song-card-artist">${escapeHtml(s.artist || "Neznámý interpret")}</div>
            </div>
            <div class="song-card-badges">
              ${transTag}
              <span class="key-badge">${escapeHtml(displayKey)}</span>
            </div>
          </button>
        `;
      })
      .join("");

    listEl.querySelectorAll(".song-card").forEach((card) => {
      card.addEventListener("click", () => openSongReader(card.dataset.songId));
    });
  }

  // ==================== SONG READER ====================
  function getCurrentSong() {
    return state.songs.find((s) => s.id === currentSongId) || null;
  }

  function openSongReader(songId) {
    currentSongId = songId;
    const song = getCurrentSong();
    if (!song) return;

    $("main-header").classList.add("hidden");
    $("bottom-nav").classList.add("hidden");
    for (const v of ["library", "sync", "settings", "reader"]) {
      $(`view-${v}`).classList.toggle("active", v === "reader");
    }

    window.scrollTo(0, 0);
    renderReaderContent();
    requestWakeLock();
  }

  function renderReaderContent() {
    const song = getCurrentSong();
    if (!song) return;

    const off = Number(song.transpose_offset) || 0;
    const effKey = song.key && song.key !== "—"
      ? transposeChord(song.key, off, settings.notation)
      : "—";

    $("reader-title").textContent = song.title;
    $("reader-meta").textContent = `${song.artist || "Neznámý interpret"}  •  Tónina: ${effKey}`;
    $("trans-badge").textContent = off > 0 ? `+${off}` : String(off);
    $("btn-notation-toggle").textContent = settings.notation === "cz" ? "CZ" : "INTL";
    $("scroll-speed").value = String(settings.scrollSpeed || 28);

    const uniqueChords = extractUniqueChords(song.content, off, settings.notation);
    const strip = $("reader-chord-strip");
    strip.innerHTML = uniqueChords
      .map((ch) => `<button type="button" class="chord-chip" data-chord="${escapeHtml(ch)}">${escapeHtml(ch)}</button>`)
      .join("");
    strip.classList.toggle("hidden", uniqueChords.length === 0);

    const body = $("reader-body");
    body.style.fontSize = `${settings.fontSize}px`;
    body.innerHTML = renderChordProToHtml(song.content, off, settings.notation);
  }

  function openChordModal(chordName) {
    $("chord-diagram-slot").innerHTML = renderChordDiagramSvg(chordName, settings.notation);
    $("modal-chord").classList.remove("hidden");
  }

  // ==================== AUTO-SCROLL ====================
  function stopAutoScroll() {
    autoScrollRunning = false;
    if (autoScrollFrame !== null) {
      cancelAnimationFrame(autoScrollFrame);
      autoScrollFrame = null;
    }
    const btn = $("btn-autoscroll");
    if (btn) btn.textContent = "▶ Posuv";
  }

  function startAutoScroll() {
    autoScrollRunning = true;
    autoScrollLastTs = performance.now();
    autoScrollAccum = 0;
    $("btn-autoscroll").textContent = "⏸ Pauza";

    const step = (ts) => {
      if (!autoScrollRunning) return;
      const dt = Math.min(0.1, (ts - autoScrollLastTs) / 1000);
      autoScrollLastTs = ts;
      const pxPerSec = Number($("scroll-speed").value) || 28;
      autoScrollAccum += pxPerSec * dt;
      if (autoScrollAccum >= 1) {
        const move = Math.floor(autoScrollAccum);
        autoScrollAccum -= move;
        window.scrollBy(0, move);
      }
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2) {
        stopAutoScroll();
        return;
      }
      autoScrollFrame = requestAnimationFrame(step);
    };
    autoScrollFrame = requestAnimationFrame(step);
  }

  // ==================== SONG EDITOR MODAL ====================
  function openEditor(song = null) {
    editingSongId = song ? song.id : null;
    $("editor-heading").textContent = song ? "Upravit písničku" : "Přidat písničku";
    $("ed-title").value = song ? song.title : "";
    $("ed-artist").value = song ? song.artist : "";
    $("ed-key").value = song && song.key !== "—" ? song.key : "";
    $("ed-content").value = song ? song.content : "";
    $("modal-editor").classList.remove("hidden");
  }

  function saveEditor() {
    const title = $("ed-title").value.trim() || "Bez názvu";
    const artist = $("ed-artist").value.trim();
    const rawContent = $("ed-content").value;
    if (!rawContent.trim()) {
      showToast("Zadejte prosím text písničky.");
      return;
    }
    const content = autoConvertToChordPro(rawContent);
    const key = $("ed-key").value.trim() || estimateKey(content, settings.notation);

    if (editingSongId) {
      const song = state.songs.find((s) => s.id === editingSongId);
      if (song) {
        song.title = title;
        song.artist = artist;
        song.key = key;
        song.content = content;
      }
    } else {
      const newSong = {
        id: Storage.makeId(),
        title,
        artist,
        key,
        source: "Ruční",
        source_url: "",
        content,
        transpose_offset: 0,
        created_at: Storage.nowStamp(),
        folders: activeFolder ? [activeFolder] : [],
      };
      state.songs.unshift(newSong);
    }

    Storage.saveState(state);
    $("modal-editor").classList.add("hidden");
    showToast("Písnička uložena.");
    if (currentSongId && editingSongId === currentSongId) {
      renderReaderContent();
    } else {
      renderLibrary();
    }
  }

  // ==================== FOLDERS MODAL ====================
  function openFoldersModal() {
    const song = getCurrentSong();
    if (!song) return;
    const list = $("folders-checklist");
    if (!state.folders.length) {
      list.innerHTML = `<p class="muted small">Zatím nemáte žádné složky. Vytvořte si je na hlavní stránce tlačítkem „＋ Složka“.</p>`;
    } else {
      const current = new Set(song.folders || []);
      list.innerHTML = state.folders
        .map((f) => {
          const checked = current.has(f.name) ? "checked" : "";
          return `
            <label class="check-item">
              <input type="checkbox" value="${escapeHtml(f.name)}" ${checked}>
              <span>📁 ${escapeHtml(f.name)}</span>
            </label>
          `;
        })
        .join("");
    }
    $("modal-folders").classList.remove("hidden");
  }

  function saveFoldersModal() {
    const song = getCurrentSong();
    if (!song) return;
    const checked = [...$("folders-checklist").querySelectorAll("input[type=checkbox]:checked")].map(
      (cb) => cb.value
    );
    song.folders = checked;
    Storage.saveState(state);
    $("modal-folders").classList.add("hidden");
    showToast("Složky aktualizovány.");
  }

  // ==================== SYNC (6-DIGIT CODE + JSON) ====================
  function setStatus(elId, text, type = "") {
    const el = $(elId);
    el.textContent = text;
    el.classList.remove("hidden", "ok", "err");
    if (type) el.classList.add(type);
  }

  function formatImportStats(prefix, stats) {
    return (
      `✅ ${prefix}\n` +
      `Přidáno písniček: ${stats.added_songs} • Aktualizováno: ${stats.updated_songs} • ` +
      `Beze změny: ${stats.skipped_songs} • Nových složek: ${stats.added_folders}`
    );
  }

  async function handleCodeSend() {
    const btn = $("btn-code-send");
    btn.disabled = true;
    $("generated-code-box").classList.add("hidden");
    setStatus("sync-code-status", "🔒 Šifruji a odesílám zpěvník…");

    try {
      const payload = Storage.exportBackupObject(state);
      const res = await Sync.uploadSongbookByCode(payload);
      $("generated-code-value").textContent = res.formattedCode;
      $("generated-code-box").classList.remove("hidden");
      setStatus(
        "sync-code-status",
        `✅ Odesláno ${res.songsCount} písniček a ${res.foldersCount} složek.\nZadejte tento kód na druhém zařízení (platí 1 hodinu).`,
        "ok"
      );
    } catch (err) {
      setStatus("sync-code-status", `❌ ${err.message || err}`, "err");
    } finally {
      btn.disabled = false;
    }
  }

  async function handleCodeReceive() {
    const rawCode = $("code-receive-input").value.trim();
    if (!rawCode) {
      showToast("Zadejte 6místný kód.");
      return;
    }
    const mode = $("sync-import-mode").value;
    if (mode === "replace" && !confirm("Opravdu chcete nahradit celý zpěvník v tomto zařízení?")) {
      return;
    }

    const btn = $("btn-code-receive");
    btn.disabled = true;
    setStatus("sync-code-status", "📥 Stahuji a dešifruji zpěvník…");

    try {
      const payload = await Sync.downloadSongbookByCode(rawCode);
      const stats = Storage.importBackupObject(state, payload, mode);
      $("code-receive-input").value = "";
      setStatus("sync-code-status", formatImportStats("Přenos z kódu dokončen!", stats), "ok");
      showToast(`Importováno ${stats.added_songs + stats.updated_songs} písniček.`);
    } catch (err) {
      setStatus("sync-code-status", `❌ ${err.message || err}`, "err");
    } finally {
      btn.disabled = false;
    }
  }

  function handleJsonExport() {
    const payload = Storage.exportBackupObject(state);
    const stamp = new Date().toISOString().slice(0, 10);
    const filename = `zpevnik_zaloha_${stamp}.json`;
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setStatus(
      "sync-json-status",
      `✅ Soubor ${filename} byl stažen (${payload.songs.length} písniček, ${payload.folders.length} složek).`,
      "ok"
    );
  }

  async function handleJsonImportFile(file) {
    if (!file) return;
    const mode = $("sync-import-mode").value;
    if (file.name.toLowerCase().endsWith(".json")) {
      if (mode === "replace" && !confirm("Opravdu chcete nahradit celý zpěvník obsahem ze souboru JSON?")) {
        return;
      }
      try {
        const text = await file.text();
        const payload = JSON.parse(text);
        const stats = Storage.importBackupObject(state, payload, mode);
        setStatus("sync-json-status", formatImportStats("Import JSON dokončen!", stats), "ok");
        showToast("Záloha JSON importována.");
      } catch (err) {
        setStatus("sync-json-status", `❌ Chyba importu JSON: ${err.message || err}`, "err");
      }
    } else {
      try {
        const text = await file.text();
        const song = Storage.parseSingleTextSongFile(file.name, text);
        state.songs.unshift(song);
        Storage.saveState(state);
        setStatus("sync-json-status", `✅ Importována písnička „${song.title}“.`, "ok");
        showToast(`Přidána písnička „${song.title}“.`);
      } catch (err) {
        setStatus("sync-json-status", `❌ Chyba importu souboru: ${err.message || err}`, "err");
      }
    }
  }

  // ==================== SETTINGS VIEW ====================
  function renderSettings() {
    $("setting-notation").value = settings.notation;
    $("setting-fontsize-val").textContent = String(settings.fontSize);
    $("setting-wakelock").checked = Boolean(settings.wakeLock);
    const bytes = new Blob([localStorage.getItem("zpevnik_pwa_data_v1") || ""]).size;
    $("storage-stats").textContent =
      `Uloženo lokálně v zařízení: ${state.songs.length} písniček, ${state.folders.length} složek (${(bytes / 1024).toFixed(1)} KB).`;
  }

  // ==================== WIRE EVENTS ====================
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  $("search-input").addEventListener("input", renderLibrary);
  $("btn-add-song").addEventListener("click", () => openEditor(null));
  $("btn-empty-add").addEventListener("click", () => openEditor(null));
  $("btn-empty-sync").addEventListener("click", () => switchTab("sync"));

  $("btn-new-folder").addEventListener("click", () => {
    const name = prompt("Název nové složky:");
    if (!name || !name.trim()) return;
    const clean = name.trim();
    if (state.folders.some((f) => f.name.toLowerCase() === clean.toLowerCase())) {
      showToast(`Složka „${clean}“ už existuje.`);
      return;
    }
    state.folders.push({ id: Storage.makeId(), name: clean, created_at: Storage.nowStamp() });
    state.folders.sort((a, b) => a.name.localeCompare(b.name, "cs"));
    Storage.saveState(state);
    activeFolder = clean;
    renderLibrary();
  });

  $("btn-rename-folder").addEventListener("click", () => {
    if (!activeFolder) return;
    const next = prompt("Nový název složky:", activeFolder);
    if (!next || !next.trim() || next.trim() === activeFolder) return;
    const clean = next.trim();
    if (state.folders.some((f) => f.name.toLowerCase() === clean.toLowerCase())) {
      showToast(`Složka „${clean}“ už existuje.`);
      return;
    }
    const folder = state.folders.find((f) => f.name === activeFolder);
    if (folder) folder.name = clean;
    for (const s of state.songs) {
      if (s.folders) {
        s.folders = s.folders.map((fn) => (fn === activeFolder ? clean : fn));
      }
    }
    activeFolder = clean;
    Storage.saveState(state);
    renderLibrary();
  });

  $("btn-delete-folder").addEventListener("click", () => {
    if (!activeFolder) return;
    if (!confirm(`Smazat složku „${activeFolder}“? Písničky zůstanou v knihovně.`)) return;
    state.folders = state.folders.filter((f) => f.name !== activeFolder);
    for (const s of state.songs) {
      if (s.folders) s.folders = s.folders.filter((fn) => fn !== activeFolder);
    }
    activeFolder = null;
    Storage.saveState(state);
    renderLibrary();
  });

  // Reader events
  $("btn-reader-back").addEventListener("click", () => switchTab("library"));
  $("btn-reader-edit").addEventListener("click", () => openEditor(getCurrentSong()));
  $("btn-reader-folders").addEventListener("click", openFoldersModal);
  $("btn-reader-print").addEventListener("click", () => window.print());
  $("btn-reader-delete").addEventListener("click", () => {
    const song = getCurrentSong();
    if (!song) return;
    if (!confirm(`Opravdu smazat písničku „${song.title}“?`)) return;
    state.songs = state.songs.filter((s) => s.id !== song.id);
    Storage.saveState(state);
    showToast("Písnička smazána.");
    switchTab("library");
  });

  $("btn-trans-down").addEventListener("click", () => {
    const song = getCurrentSong();
    if (!song) return;
    song.transpose_offset = Math.max(-12, (Number(song.transpose_offset) || 0) - 1);
    Storage.saveState(state);
    renderReaderContent();
  });

  $("btn-trans-up").addEventListener("click", () => {
    const song = getCurrentSong();
    if (!song) return;
    song.transpose_offset = Math.min(12, (Number(song.transpose_offset) || 0) + 1);
    Storage.saveState(state);
    renderReaderContent();
  });

  $("btn-notation-toggle").addEventListener("click", () => {
    settings.notation = settings.notation === "cz" ? "intl" : "cz";
    Storage.saveSettings(settings);
    renderReaderContent();
  });

  $("btn-font-down").addEventListener("click", () => {
    settings.fontSize = Math.max(12, (settings.fontSize || 16) - 1);
    Storage.saveSettings(settings);
    renderReaderContent();
  });

  $("btn-font-up").addEventListener("click", () => {
    settings.fontSize = Math.min(28, (settings.fontSize || 16) + 1);
    Storage.saveSettings(settings);
    renderReaderContent();
  });

  $("btn-autoscroll").addEventListener("click", () => {
    if (autoScrollRunning) stopAutoScroll();
    else startAutoScroll();
  });

  $("scroll-speed").addEventListener("input", (e) => {
    settings.scrollSpeed = Number(e.target.value) || 28;
    Storage.saveSettings(settings);
  });

  // Tap any chord in lyrics or chord strip -> show guitar diagram
  const handleChordClick = (e) => {
    const btn = e.target.closest("[data-chord]");
    if (btn) openChordModal(btn.dataset.chord);
  };
  $("reader-body").addEventListener("click", handleChordClick);
  $("reader-chord-strip").addEventListener("click", handleChordClick);

  // Modals
  $("btn-editor-close").addEventListener("click", () => $("modal-editor").classList.add("hidden"));
  $("btn-editor-cancel").addEventListener("click", () => $("modal-editor").classList.add("hidden"));
  $("btn-editor-save").addEventListener("click", saveEditor);
  $("btn-ed-detect").addEventListener("click", () => {
    $("ed-content").value = autoConvertToChordPro($("ed-content").value);
    showToast("Akordy převedeny do ChordPro.");
  });

  $("btn-chord-close").addEventListener("click", () => $("modal-chord").classList.add("hidden"));
  $("modal-chord").querySelector(".modal-backdrop").addEventListener("click", () => $("modal-chord").classList.add("hidden"));
  $("btn-folders-close").addEventListener("click", () => $("modal-folders").classList.add("hidden"));
  $("btn-folders-save").addEventListener("click", saveFoldersModal);

  // Sync events
  $("btn-code-send").addEventListener("click", handleCodeSend);
  $("btn-code-receive").addEventListener("click", handleCodeReceive);
  $("btn-code-copy").addEventListener("click", () => {
    const text = $("generated-code-value").textContent.trim();
    navigator.clipboard?.writeText(text).then(() => showToast("Kód zkopírován.")).catch(() => {});
  });
  $("btn-json-export").addEventListener("click", handleJsonExport);
  $("btn-json-import").addEventListener("click", () => $("file-import-input").click());
  $("file-import-input").addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (file) handleJsonImportFile(file);
    e.target.value = "";
  });

  // Settings events
  $("setting-notation").addEventListener("change", (e) => {
    settings.notation = e.target.value;
    Storage.saveSettings(settings);
    showToast("Značení uloženo.");
  });
  $("setting-font-dec").addEventListener("click", () => {
    settings.fontSize = Math.max(12, settings.fontSize - 1);
    Storage.saveSettings(settings);
    renderSettings();
  });
  $("setting-font-inc").addEventListener("click", () => {
    settings.fontSize = Math.min(28, settings.fontSize + 1);
    Storage.saveSettings(settings);
    renderSettings();
  });
  $("setting-wakelock").addEventListener("change", (e) => {
    settings.wakeLock = e.target.checked;
    Storage.saveSettings(settings);
  });
  $("btn-pwa-install").addEventListener("click", async () => {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    await deferredInstallPrompt.userChoice;
    deferredInstallPrompt = null;
    $("btn-pwa-install").classList.add("hidden");
  });

  // Boot
  updateOnlineBadge();
  renderLibrary();
})();
