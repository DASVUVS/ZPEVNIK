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
  // Normalize scrollSpeed to 1..10 scale if migrated from older px/s value
  if (!settings.scrollSpeed || settings.scrollSpeed > 10) {
    settings.scrollSpeed = 4;
    Storage.saveSettings(settings);
  }

  let activeTab = "library";
  let activeFolder = null;
  let currentSongId = null;
  let editingSongId = null;

  // Library Filter & Sort state
  let filterKey = "all";
  let filterSource = "all";
  let sortMode = "newest"; // "newest" | "title" | "artist" | "key"

  // Bulk multi-select state (like iPhone Photos gallery)
  let selectMode = false;
  let selectedSongIds = new Set();
  let foldersModalMode = "single"; // "single" | "bulk"
  let hideChords = false;

  // Auto-scroll & Wake Lock
  let autoScrollRunning = false;
  let autoScrollFrame = null;
  let autoScrollLastTs = 0;
  let autoScrollAccum = 0;
  let autoScrollLastY = 0;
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

  function updateOfflineStatusInSettings() {
    const el = $("settings-offline-status");
    if (!el) return;
    if (navigator.onLine) {
      el.textContent = "✅ Online • Offline režim připraven (Ready)";
      el.classList.remove("is-offline");
    } else {
      el.textContent = "✈️ Offline režim aktivní (vše funguje bez internetu)";
      el.classList.add("is-offline");
    }
  }
  window.addEventListener("online", updateOfflineStatusInSettings);
  window.addEventListener("offline", updateOfflineStatusInSettings);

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

  // ==================== LIBRARY VIEW, FILTERS & MULTI-SELECT ====================
  function updateFilterDot() {
    const isFiltered = filterKey !== "all" || filterSource !== "all" || sortMode !== "newest";
    $("filter-active-dot").classList.toggle("hidden", !isFiltered);
  }

  function openFilterModal() {
    const keys = [...new Set(state.songs.map((s) => s.key).filter((k) => k && k !== "—"))].sort((a, b) =>
      a.localeCompare(b, "cs")
    );
    const sources = [...new Set(state.songs.map((s) => s.source).filter(Boolean))].sort((a, b) =>
      a.localeCompare(b, "cs")
    );

    const keySel = $("filter-key");
    keySel.innerHTML =
      `<option value="all">Všechny tóniny</option>` +
      keys.map((k) => `<option value="${escapeHtml(k)}">${escapeHtml(k)}</option>`).join("");
    keySel.value = keys.includes(filterKey) ? filterKey : "all";

    const srcSel = $("filter-source");
    srcSel.innerHTML =
      `<option value="all">Všechny zdroje</option>` +
      sources.map((src) => `<option value="${escapeHtml(src)}">${escapeHtml(src)}</option>`).join("");
    srcSel.value = sources.includes(filterSource) ? filterSource : "all";

    $("filter-sort").value = sortMode;
    $("modal-filter").classList.remove("hidden");
  }

  function toggleSelectMode(forceValue = null) {
    selectMode = forceValue !== null ? forceValue : !selectMode;
    if (!selectMode) selectedSongIds.clear();
    $("btn-select-mode").textContent = selectMode ? "Hotovo" : "Vybrat";
    $("bulk-bar").classList.toggle("hidden", !selectMode);
    updateBulkBar();
    renderLibrary();
  }

  function updateBulkBar() {
    const cnt = selectedSongIds.size;
    $("bulk-count").textContent = `Vybráno: ${cnt}`;
    $("btn-bulk-folder").disabled = cnt === 0;
    $("btn-bulk-delete").disabled = cnt === 0;
  }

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
    updateFilterDot();
    const query = ($("search-input").value || "").trim().toLowerCase();
    const listEl = $("song-list");
    const emptyEl = $("empty-state");

    let filtered = state.songs.filter((s) => {
      if (activeFolder && !(s.folders || []).includes(activeFolder)) return false;
      if (filterKey !== "all" && (s.key || "—") !== filterKey) return false;
      if (filterSource !== "all" && (s.source || "") !== filterSource) return false;
      if (query) {
        const hay = `${s.title} ${s.artist} ${s.key}`.toLowerCase();
        if (!hay.includes(query)) return false;
      }
      return true;
    });

    if (sortMode === "title") {
      filtered = [...filtered].sort((a, b) => (a.title || "").localeCompare(b.title || "", "cs"));
    } else if (sortMode === "artist") {
      filtered = [...filtered].sort((a, b) =>
        (a.artist || "zzz").localeCompare(b.artist || "zzz", "cs") ||
        (a.title || "").localeCompare(b.title || "", "cs")
      );
    } else if (sortMode === "key") {
      filtered = [...filtered].sort((a, b) =>
        (a.key || "zzz").localeCompare(b.key || "zzz", "cs") ||
        (a.title || "").localeCompare(b.title || "", "cs")
      );
    }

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
        const isSelected = selectMode && selectedSongIds.has(s.id);
        const checkboxHtml = selectMode
          ? `<span class="song-select-box">${isSelected ? "✓" : ""}</span>`
          : "";
        return `
          <button type="button" class="song-card ${isSelected ? "selected" : ""}" data-song-id="${escapeHtml(s.id)}">
            ${checkboxHtml}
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
      card.addEventListener("click", () => {
        const sid = card.dataset.songId;
        if (selectMode) {
          if (selectedSongIds.has(sid)) selectedSongIds.delete(sid);
          else selectedSongIds.add(sid);
          updateBulkBar();
          renderLibrary();
        } else {
          openSongReader(sid);
        }
      });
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
    $("reader-author").textContent = song.artist || "Neznámý interpret";

    // Inline segmented key stepper: show actual key (e.g. "Ami" or "Hmi +2") inside fixed width
    const sign = off > 0 ? `+${off}` : String(off);
    if (effKey !== "—") {
      $("trans-badge").textContent = off !== 0 ? `${effKey} ${sign}` : effKey;
    } else {
      $("trans-badge").textContent = sign;
    }
    $("btn-trans-reset").classList.toggle("is-invisible", off === 0);

    $("font-size-badge").textContent = String(settings.fontSize || 16);
    $("btn-notation-toggle").textContent = settings.notation === "cz" ? "H" : "B";
    $("btn-notation-toggle").classList.toggle("is-on", settings.notation === "cz");

    const chordsBtn = $("btn-chords-toggle");
    chordsBtn.textContent = "Akordy";
    chordsBtn.classList.toggle("is-on", !hideChords);

    $("reader-controls").classList.toggle("is-floating", settings.stickyControls !== false);
    $("reader-more-menu").classList.add("hidden");

    const spd = Math.max(1, Math.min(10, Number(settings.scrollSpeed) || 4));
    $("scroll-speed").value = String(spd);
    $("scroll-speed-val").textContent = String(spd);

    // Drawn SVG Guitar Chord Diagrams Strip (hidden when hideChords is active)
    const uniqueChords = extractUniqueChords(song.content, off, settings.notation);
    const diagStrip = $("reader-chord-diagrams");
    diagStrip.innerHTML = uniqueChords
      .map(
        (ch) =>
          `<button type="button" class="chord-diagram-card" data-chord="${escapeHtml(ch)}" title="Zvětšit diagram ${escapeHtml(ch)}">` +
          renderChordDiagramSvg(ch, settings.notation) +
          `</button>`
      )
      .join("");
    diagStrip.classList.toggle("hidden", hideChords || uniqueChords.length === 0);

    const body = $("reader-body");
    body.style.fontSize = `${settings.fontSize}px`;
    body.classList.toggle("chords-hidden", hideChords);
    body.innerHTML = renderChordProToHtml(song.content, off, settings.notation);
  }

  function openChordModal(chordName) {
    $("chord-diagram-slot").innerHTML = renderChordDiagramSvg(chordName, settings.notation);
    $("modal-chord").classList.remove("hidden");
  }

  // ==================== iOS-STYLE LEFT-EDGE SWIPE-BACK & SCROLL-UP STOP ====================
  let touchStartX = 0;
  let touchStartY = 0;
  let touchIsLeftEdge = false;

  const readerEl = $("view-reader");
  readerEl.addEventListener(
    "touchstart",
    (e) => {
      if (e.touches.length !== 1) return;
      const target = e.target;
      const blocked = Boolean(
        target.closest(".chord-diagrams-strip") || target.closest("input[type='range']")
      );
      touchStartX = e.touches[0].clientX;
      touchStartY = e.touches[0].clientY;
      // Like iOS native back gesture: ONLY trigger when starting near the left edge (<= 36px)
      touchIsLeftEdge = !blocked && touchStartX <= 36;
    },
    { passive: true }
  );

  readerEl.addEventListener(
    "touchmove",
    (e) => {
      if (!autoScrollRunning || e.touches.length !== 1) return;
      // Finger dragging DOWN scrolls the page UP -> immediately stop auto-scroll!
      const dy = e.touches[0].clientY - touchStartY;
      if (dy > 18) {
        stopAutoScroll();
      }
    },
    { passive: true }
  );

  readerEl.addEventListener(
    "touchend",
    (e) => {
      if (!touchIsLeftEdge || e.changedTouches.length !== 1) return;
      const dx = e.changedTouches[0].clientX - touchStartX;
      const dy = e.changedTouches[0].clientY - touchStartY;
      if (dx > 72 && Math.abs(dx) > Math.abs(dy) * 1.5) {
        switchTab("library");
      }
    },
    { passive: true }
  );

  // Stop auto-scroll if user scrolls upward with mouse wheel or scrollbar
  window.addEventListener(
    "wheel",
    (e) => {
      if (autoScrollRunning && e.deltaY < 0) {
        stopAutoScroll();
      }
    },
    { passive: true }
  );

  window.addEventListener(
    "scroll",
    () => {
      const y = window.scrollY;
      if (autoScrollRunning && y < autoScrollLastY - 4) {
        stopAutoScroll();
      }
      autoScrollLastY = y;
    },
    { passive: true }
  );

  // ==================== 1-PAGE A4 PRINT HELPER ====================
  function printSinglePageA4() {
    const song = getCurrentSong();
    if (!song) return;
    const lines = String(song.content || "").split("\n").length;
    const body = $("reader-body");
    let cols = lines > 30 ? 2 : 1;
    let pt = 9.5;
    if (lines > 95) pt = 6.8;
    else if (lines > 75) pt = 7.5;
    else if (lines > 55) pt = 8.2;
    else if (lines > 38) pt = 8.8;
    body.style.setProperty("--print-cols", String(cols));
    body.style.setProperty("--print-font", `${pt}pt`);
    window.print();
  }

  // ==================== AUTO-SCROLL ====================
  function speedToPxPerSec(level) {
    return 10 + (Math.max(1, Math.min(10, level)) - 1) * 8;
  }

  function setScrollSpeed(nextLevel) {
    const clamped = Math.max(1, Math.min(10, Number(nextLevel) || 4));
    settings.scrollSpeed = clamped;
    Storage.saveSettings(settings);
    $("scroll-speed").value = String(clamped);
    $("scroll-speed-val").textContent = String(clamped);
  }

  function stopAutoScroll() {
    autoScrollRunning = false;
    if (autoScrollFrame !== null) {
      cancelAnimationFrame(autoScrollFrame);
      autoScrollFrame = null;
    }
    const btn = $("btn-autoscroll");
    if (btn) {
      btn.textContent = "▶ Posuv";
      btn.classList.remove("is-on");
    }
  }

  function startAutoScroll() {
    autoScrollRunning = true;
    autoScrollLastTs = performance.now();
    autoScrollAccum = 0;
    autoScrollLastY = window.scrollY;
    const btn = $("btn-autoscroll");
    btn.textContent = "⏸ Pauza";
    btn.classList.add("is-on");

    const step = (ts) => {
      if (!autoScrollRunning) return;
      const dt = Math.min(0.1, (ts - autoScrollLastTs) / 1000);
      autoScrollLastTs = ts;
      const pxPerSec = speedToPxPerSec(Number($("scroll-speed").value) || 4);
      autoScrollAccum += pxPerSec * dt;
      if (autoScrollAccum >= 1) {
        const move = Math.floor(autoScrollAccum);
        autoScrollAccum -= move;
        window.scrollBy(0, move);
        autoScrollLastY = window.scrollY;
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

  // ==================== FOLDERS MODAL (SINGLE & BULK) ====================
  function openFoldersModal(mode = "single") {
    foldersModalMode = mode;
    const list = $("folders-checklist");
    if (mode === "bulk") {
      $("folders-modal-title").textContent = `Přidat ${selectedSongIds.size} vybraných do složek`;
    } else {
      $("folders-modal-title").textContent = "Zařadit do složek";
    }

    if (!state.folders.length) {
      list.innerHTML = `<p class="muted small">Zatím nemáte žádné složky. Vytvořte si je na hlavní stránce tlačítkem „＋ Složka“.</p>`;
    } else {
      const current = mode === "single" && getCurrentSong() ? new Set(getCurrentSong().folders || []) : new Set();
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
    const checked = [...$("folders-checklist").querySelectorAll("input[type=checkbox]:checked")].map(
      (cb) => cb.value
    );
    if (foldersModalMode === "bulk") {
      if (!checked.length) {
        $("modal-folders").classList.add("hidden");
        return;
      }
      for (const s of state.songs) {
        if (selectedSongIds.has(s.id)) {
          const merged = new Set([...(s.folders || []), ...checked]);
          s.folders = [...merged];
        }
      }
      Storage.saveState(state);
      $("modal-folders").classList.add("hidden");
      showToast(`Přidáno ${selectedSongIds.size} písniček do vybraných složek.`);
      toggleSelectMode(false);
    } else {
      const song = getCurrentSong();
      if (!song) return;
      song.folders = checked;
      Storage.saveState(state);
      $("modal-folders").classList.add("hidden");
      showToast("Složky aktualizovány.");
    }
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
    updateOfflineStatusInSettings();
    $("setting-notation").value = settings.notation;
    $("setting-fontsize-val").textContent = String(settings.fontSize);
    $("setting-sticky-controls").checked = settings.stickyControls !== false;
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

  // Filter & Sort modal
  $("btn-filter").addEventListener("click", openFilterModal);
  $("btn-filter-close").addEventListener("click", () => $("modal-filter").classList.add("hidden"));
  $("modal-filter").querySelector(".modal-backdrop").addEventListener("click", () => $("modal-filter").classList.add("hidden"));
  $("btn-filter-reset").addEventListener("click", () => {
    filterKey = "all";
    filterSource = "all";
    sortMode = "newest";
    $("modal-filter").classList.add("hidden");
    renderLibrary();
  });
  $("btn-filter-apply").addEventListener("click", () => {
    filterKey = $("filter-key").value;
    filterSource = $("filter-source").value;
    sortMode = $("filter-sort").value;
    $("modal-filter").classList.add("hidden");
    renderLibrary();
  });

  // Multi-select ("Vybrat") events
  $("btn-select-mode").addEventListener("click", () => toggleSelectMode());
  $("btn-bulk-cancel").addEventListener("click", () => toggleSelectMode(false));
  $("btn-bulk-folder").addEventListener("click", () => {
    if (!selectedSongIds.size) return;
    openFoldersModal("bulk");
  });
  $("btn-bulk-delete").addEventListener("click", () => {
    const cnt = selectedSongIds.size;
    if (!cnt) return;
    if (!confirm(`Opravdu chcete trvale smazat ${cnt} vybraných písniček?`)) return;
    state.songs = state.songs.filter((s) => !selectedSongIds.has(s.id));
    Storage.saveState(state);
    showToast(`Smazáno ${cnt} písniček.`);
    toggleSelectMode(false);
  });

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
  $("btn-reader-folders").addEventListener("click", () => openFoldersModal("single"));
  $("btn-reader-print").addEventListener("click", printSinglePageA4);

  $("btn-reader-more").addEventListener("click", (e) => {
    e.stopPropagation();
    $("reader-more-menu").classList.toggle("hidden");
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".more-menu-wrap")) {
      $("reader-more-menu").classList.add("hidden");
    }
  });
  $("btn-reader-copy").addEventListener("click", () => {
    $("reader-more-menu").classList.add("hidden");
    const song = getCurrentSong();
    if (!song) return;
    const text = `${song.title}${song.artist ? " - " + song.artist : ""}\n\n${song.content}`;
    navigator.clipboard?.writeText(text).then(() => showToast("Text s akordy zkopírován.")).catch(() => {});
  });
  $("btn-reader-delete").addEventListener("click", () => {
    $("reader-more-menu").classList.add("hidden");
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

  $("btn-trans-reset").addEventListener("click", () => {
    const song = getCurrentSong();
    if (!song) return;
    song.transpose_offset = 0;
    Storage.saveState(state);
    renderReaderContent();
  });

  $("btn-notation-toggle").addEventListener("click", () => {
    settings.notation = settings.notation === "cz" ? "intl" : "cz";
    Storage.saveSettings(settings);
    renderReaderContent();
  });

  $("btn-chords-toggle").addEventListener("click", () => {
    hideChords = !hideChords;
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

  $("scroll-speed").addEventListener("input", (e) => setScrollSpeed(e.target.value));
  $("btn-speed-down").addEventListener("click", () => setScrollSpeed((Number(settings.scrollSpeed) || 4) - 1));
  $("btn-speed-up").addEventListener("click", () => setScrollSpeed((Number(settings.scrollSpeed) || 4) + 1));

  // Tap any chord in lyrics or chord diagram strip -> show enlarged guitar diagram
  const handleChordClick = (e) => {
    const btn = e.target.closest("[data-chord]");
    if (btn) openChordModal(btn.dataset.chord);
  };
  $("reader-body").addEventListener("click", handleChordClick);
  $("reader-chord-diagrams").addEventListener("click", handleChordClick);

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
  $("modal-folders").querySelector(".modal-backdrop").addEventListener("click", () => $("modal-folders").classList.add("hidden"));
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
  $("setting-sticky-controls").addEventListener("change", (e) => {
    settings.stickyControls = e.target.checked;
    Storage.saveSettings(settings);
    $("reader-controls").classList.toggle("is-floating", settings.stickyControls);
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
  updateOfflineStatusInSettings();
  renderLibrary();
})();
