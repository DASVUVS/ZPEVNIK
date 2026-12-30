/**
 * Guitar chord diagram voicing engine & inline SVG renderer
 * (1:1 port of zpevnik/core/chord_diagrams.py: open + CAGED E/A barre chords).
 */

const OPEN_VOICINGS = {
  C: [-1, 3, 2, 0, 1, 0],
  D: [-1, -1, 0, 2, 3, 2],
  E: [0, 2, 2, 1, 0, 0],
  F: [1, 3, 3, 2, 1, 1],
  G: [3, 2, 0, 0, 0, 3],
  A: [-1, 0, 2, 2, 2, 0],
  B: [-1, 2, 4, 4, 4, 2],

  Am: [-1, 0, 2, 2, 1, 0],
  Dm: [-1, -1, 0, 2, 3, 1],
  Em: [0, 2, 2, 0, 0, 0],
  Bm: [-1, 2, 4, 4, 3, 2],
  Cm: [-1, 3, 5, 5, 4, 3],
  Fm: [1, 3, 3, 1, 1, 1],
  Gm: [3, 5, 5, 3, 3, 3],

  C7: [-1, 3, 2, 3, 1, 0],
  D7: [-1, -1, 0, 2, 1, 2],
  E7: [0, 2, 0, 1, 0, 0],
  F7: [1, 3, 1, 2, 1, 1],
  G7: [3, 2, 0, 0, 0, 1],
  A7: [-1, 0, 2, 0, 2, 0],
  B7: [-1, 2, 1, 2, 0, 2],

  Am7: [-1, 0, 2, 0, 1, 0],
  Dm7: [-1, -1, 0, 2, 1, 1],
  Em7: [0, 2, 0, 0, 0, 0],
  Bm7: [-1, 2, 4, 2, 3, 2],
  "F#m7": [2, 4, 2, 2, 2, 2],

  Cmaj7: [-1, 3, 2, 0, 0, 0],
  Dmaj7: [-1, -1, 0, 2, 2, 2],
  Emaj7: [0, 2, 1, 1, 0, 0],
  Fmaj7: [-1, -1, 3, 2, 1, 0],
  Gmaj7: [3, 2, 0, 0, 0, 2],
  Amaj7: [-1, 0, 2, 1, 2, 0],

  Dsus2: [-1, -1, 0, 2, 3, 0],
  Dsus4: [-1, -1, 0, 2, 3, 3],
  Asus2: [-1, 0, 2, 2, 0, 0],
  Asus4: [-1, 0, 2, 2, 3, 0],
  Esus4: [0, 2, 2, 2, 0, 0],
  Csus4: [-1, 3, 3, 0, 1, 1],
  Gsus4: [3, 3, 0, 0, 1, 3],
  Cadd9: [-1, 3, 2, 0, 3, 0],
  Gadd9: [3, 2, 0, 2, 0, 3],
  Dadd9: [-1, -1, 0, 2, 3, 0],
  Em9: [0, 2, 2, 0, 0, 2],

  E5: [0, 2, 2, -1, -1, -1],
  A5: [-1, 0, 2, 2, -1, -1],
  D5: [-1, -1, 0, 2, 3, -1],
};

const E_SHAPE_OFFSETS = {
  "": [0, 2, 2, 1, 0, 0],
  m: [0, 2, 2, 0, 0, 0],
  7: [0, 2, 0, 1, 0, 0],
  m7: [0, 2, 0, 0, 0, 0],
  maj7: [0, 2, 1, 1, 0, 0],
  sus4: [0, 2, 2, 2, 0, 0],
  5: [0, 2, 2, -1, -1, -1],
  dim: [0, 1, 2, 0, -1, -1],
  aug: [0, 3, 2, 1, 1, 0],
  6: [0, 2, 2, 1, 2, 0],
  m6: [0, 2, 2, 0, 2, 0],
};

const A_SHAPE_OFFSETS = {
  "": [-1, 0, 2, 2, 2, 0],
  m: [-1, 0, 2, 2, 1, 0],
  7: [-1, 0, 2, 0, 2, 0],
  m7: [-1, 0, 2, 0, 1, 0],
  maj7: [-1, 0, 2, 1, 2, 0],
  sus2: [-1, 0, 2, 2, 0, 0],
  sus4: [-1, 0, 2, 2, 3, 0],
  add9: [-1, 0, 2, 4, 2, 0],
  5: [-1, 0, 2, 2, -1, -1],
  dim: [-1, 0, 1, 2, 1, -1],
  aug: [-1, 0, 3, 2, 2, 1],
  6: [-1, 0, 2, 2, 2, 2],
  9: [-1, 0, 2, 0, 0, 0],
};

const INTL_ROOT_SEMITONE = {
  C: 0, "C#": 1, Db: 1, D: 2, "D#": 3, Eb: 3,
  E: 4, F: 5, "F#": 6, Gb: 6, G: 7, "G#": 8,
  Ab: 8, A: 9, "A#": 10, Bb: 10, B: 11,
};

function normalizeQualityForDiagram(quality) {
  const q = String(quality || "").trim();
  if (!q) return "";
  if (["m", "7", "m7", "maj7", "sus2", "sus4", "add9", "5", "dim", "aug", "6", "m6", "9"].includes(q)) {
    return q;
  }
  if (q.startsWith("maj")) return "maj7";
  if (q.startsWith("sus2")) return "sus2";
  if (q.startsWith("sus")) return "sus4";
  if (q.startsWith("dim")) return "dim";
  if (q.startsWith("aug") || q.includes("+")) return "aug";
  if (q.startsWith("m7") || q.startsWith("m9") || q.startsWith("m11")) return "m7";
  if (q.startsWith("m")) return "m";
  if (q.includes("add9")) return "add9";
  if (q.startsWith("9") || q.startsWith("11") || q.startsWith("13")) return "7";
  if (q.startsWith("7")) return "7";
  if (q.startsWith("6")) return "6";
  return "";
}

function getGuitarVoicing(chordName, notation = "cz") {
  const intl = window.ZpevnikChords.transposeChord(
    chordName,
    0,
    "intl",
    notation === "cz"
  );
  const baseIntl = intl.split("/")[0].trim();
  if (OPEN_VOICINGS[baseIntl]) return OPEN_VOICINGS[baseIntl];

  const m = window.ZpevnikChords.CHORD_TOKEN_RE.exec(baseIntl);
  if (!m) return null;
  const root = m[1];
  const normQ = normalizeQualityForDiagram(m[2] || "");

  if (OPEN_VOICINGS[root + normQ]) return OPEN_VOICINGS[root + normQ];

  const semi = INTL_ROOT_SEMITONE[root];
  if (semi === undefined) return null;

  const eFret = ((semi - 4) % 12 + 12) % 12;
  const aFret = ((semi - 9) % 12 + 12) % 12;

  const candidates = [];
  if (E_SHAPE_OFFSETS[normQ]) {
    const f = eFret === 0 ? 12 : eFret;
    candidates.push([f, E_SHAPE_OFFSETS[normQ]]);
  }
  if (A_SHAPE_OFFSETS[normQ]) {
    const f = aFret === 0 ? 12 : aFret;
    candidates.push([f, A_SHAPE_OFFSETS[normQ]]);
  }
  if (!candidates.length) return null;
  candidates.sort((a, b) => a[0] - b[0]);
  const [fret, offsets] = candidates[0];
  return offsets.map((off) => (off < 0 ? -1 : fret + off));
}

function renderChordDiagramSvg(chordName, notation = "cz") {
  const voicing = getGuitarVoicing(chordName, notation);
  const safeName = window.ZpevnikChords.escapeHtml(chordName);
  if (!voicing) {
    return `<svg viewBox="0 0 150 170" class="chord-svg" aria-label="${safeName}">
      <rect x="1" y="1" width="148" height="168" rx="12" fill="#131824" stroke="#293247"/>
      <text x="75" y="28" text-anchor="middle" fill="#38BDF8" font-size="16" font-weight="700">${safeName}</text>
      <text x="75" y="96" text-anchor="middle" fill="#94A3B8" font-size="12">Diagram nedostupný</text>
    </svg>`;
  }

  const positive = voicing.filter((f) => f > 0);
  const maxFret = positive.length ? Math.max(...positive) : 0;
  const minFret = positive.length ? Math.min(...positive) : 1;
  const baseFret = maxFret <= 5 ? 1 : minFret;

  const left = 26;
  const top = 46;
  const gridW = 100;
  const gridH = 104;
  const strGap = gridW / 5;
  const fretGap = gridH / 5;

  let parts = [];
  parts.push(`<rect x="1" y="1" width="148" height="168" rx="12" fill="#131824" stroke="#293247"/>`);
  parts.push(`<text x="75" y="24" text-anchor="middle" fill="#38BDF8" font-size="16" font-weight="700">${safeName}</text>`);

  // Nut or base fret indicator
  if (baseFret === 1) {
    parts.push(`<line x1="${left}" y1="${top}" x2="${left + gridW}" y2="${top}" stroke="#E2E8F0" stroke-width="4" stroke-linecap="round"/>`);
  } else {
    parts.push(`<text x="${left - 8}" y="${top + fretGap * 0.65}" text-anchor="end" fill="#F59E0B" font-size="11" font-weight="700">${baseFret}fr</text>`);
    parts.push(`<line x1="${left}" y1="${top}" x2="${left + gridW}" y2="${top}" stroke="#475569" stroke-width="1.5"/>`);
  }

  // Fret lines
  for (let f = 1; f <= 5; f++) {
    const y = top + f * fretGap;
    parts.push(`<line x1="${left}" y1="${y}" x2="${left + gridW}" y2="${y}" stroke="#334155" stroke-width="1.2"/>`);
  }

  // String lines
  for (let s = 0; s < 6; s++) {
    const x = left + s * strGap;
    parts.push(`<line x1="${x}" y1="${top}" x2="${x}" y2="${top + gridH}" stroke="#64748B" stroke-width="${s < 3 ? 1.5 : 1.1}"/>`);
  }

  // Dots / Open / Muted
  for (let s = 0; s < 6; s++) {
    const fret = voicing[s];
    const x = left + s * strGap;
    if (fret < 0) {
      parts.push(`<text x="${x}" y="${top - 8}" text-anchor="middle" fill="#94A3B8" font-size="11" font-weight="700">×</text>`);
    } else if (fret === 0) {
      parts.push(`<circle cx="${x}" cy="${top - 11}" r="4" fill="none" stroke="#94A3B8" stroke-width="1.5"/>`);
    } else {
      const rel = fret - baseFret + 1;
      if (rel >= 1 && rel <= 5) {
        const y = top + (rel - 0.5) * fretGap;
        parts.push(`<circle cx="${x}" cy="${y}" r="7.2" fill="#38BDF8"/>`);
      }
    }
  }

  return `<svg viewBox="0 0 150 170" class="chord-svg" aria-label="${safeName}">${parts.join("")}</svg>`;
}

window.ZpevnikDiagrams = {
  getGuitarVoicing,
  renderChordDiagramSvg,
};
