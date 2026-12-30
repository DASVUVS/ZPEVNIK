/**
 * ChordPro parser, auto-chord detector, 12-semitone transposition engine,
 * and interactive HTML renderer (1:1 port of zpevnik/core/songbook_chords.py).
 */

const SHARP_INTL = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const SHARP_CZ = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "B", "H"];

const NOTE_TO_SEMITONE_INTL = {
  C: 0, "C#": 1, Db: 1, Cis: 1, Des: 1,
  D: 2, "D#": 3, Eb: 3, Dis: 3, Es: 3,
  E: 4, Fb: 4, "E#": 5,
  F: 5, "F#": 6, Gb: 6, Fis: 6, Ges: 6,
  G: 7, "G#": 8, Ab: 8, Gis: 8, As: 8,
  A: 9, "A#": 10, Bb: 10, Ais: 10,
  B: 11, H: 11, Cb: 11, Ces: 11,
};

const NOTE_TO_SEMITONE_CZ = {
  ...NOTE_TO_SEMITONE_INTL,
  B: 10,
  Bb: 10,
  H: 11,
};

const ROOT_PAT = "(?:Cis|Dis|Fis|Gis|Ais|Des|Ges|Ces|Es|As|[A-H](?:#|b)?)";
const QUALITY_PAT =
  "(?:maj|min|mi|m|dim|aug|sus|add|M|°|ø)?" +
  "(?:2|4|5|6|7|9|11|13)?" +
  "(?:(?:maj|min|mi|m|dim|aug|sus|add|°|ø)(?:2|4|5|6|7|9|11|13)?)?" +
  "(?:(?:#|b|\\+|-)(?:5|7|9|11|13)?)?" +
  "(?:(?:#|b|\\+|-)(?:5|7|9|11|13))*" +
  "(?:/(?:4|5[+-b#]?|6|7[+-]?|9[+-b#]?|11[#+-]?|13[b+-]?))?" +
  "(?:\\((?:add|sus|maj|min|b|#|\\+|-)?[0-9]{1,2}[+-]?\\))?";
const BASS_PAT = `(?:/${ROOT_PAT})?`;

const CHORD_TOKEN_RE = new RegExp(`^(${ROOT_PAT})(${QUALITY_PAT})(${BASS_PAT})$`);
const CHORDPRO_BRACKET_RE = /\[([^\[\]\r\n]+)\]/g;

const SECTION_KEYWORDS = new Set([
  "intro", "outro", "verse", "chorus", "bridge", "solo", "pre-chorus", "interlude",
  "refrén", "refren", "ref", "r", "sloka", "mezihra", "dohra", "předehra", "predehra",
  "coda", "instrumental", "ending", "hook", "tag",
]);

const CHORD_LINE_FILLER_RE = /^(?:[|/\\\-–—.,:;*]+|\(?[x×]?\d+[x×]?\)?|N\.?C\.?)$/i;

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function isSectionMarker(token) {
  const cleaned = String(token || "").trim().replace(/:+$/, "").toLowerCase();
  if (!cleaned) return false;
  const firstWord = cleaned.split(/[\s0-9.:-]+/)[0];
  if (SECTION_KEYWORDS.has(firstWord) || SECTION_KEYWORDS.has(cleaned)) return true;
  if (cleaned.includes(" ") && !isValidChord(cleaned)) return true;
  return false;
}

function isValidChord(token) {
  const cleaned = String(token || "").trim().replace(/^[.,;:|()*]+|[.,;:|()*]+$/g, "");
  if (!cleaned || cleaned.length > 16) return false;
  if (SECTION_KEYWORDS.has(cleaned.toLowerCase())) return false;
  const m = CHORD_TOKEN_RE.exec(cleaned);
  if (!m) return false;
  return Object.prototype.hasOwnProperty.call(NOTE_TO_SEMITONE_INTL, m[1]);
}

function detectSourceIsCzech(text) {
  const matches = String(text || "").matchAll(CHORDPRO_BRACKET_RE);
  for (const m of matches) {
    const t = m[1].trim();
    if (/(^|\/)H($|m|mi|7|maj|dim|sus)/.test(t)) return true;
    if (/^[A-H](#|b)?mi(7|9|6)?(\/|$)/.test(t)) return true;
  }
  return false;
}

function formatQuality(quality, targetNotation) {
  if (!quality) return "";
  if (targetNotation === "cz") {
    if (/^m(?!aj|i|in)/.test(quality)) return "mi" + quality.slice(1);
    if (quality.startsWith("min")) return "mi" + quality.slice(3);
    return quality;
  }
  if (quality.startsWith("min")) return "m" + quality.slice(3);
  if (quality.startsWith("mi")) return "m" + quality.slice(2);
  return quality;
}

function transposeChord(chord, semitones = 0, targetNotation = "cz", sourceIsCzech = null) {
  const raw = String(chord || "").trim();
  if (!raw || isSectionMarker(raw)) return raw;
  const m = CHORD_TOKEN_RE.exec(raw);
  if (!m) return raw;

  const root = m[1];
  const quality = m[2] || "";
  const bass = m[3] || "";

  const srcCz = sourceIsCzech !== null
    ? sourceIsCzech
    : (root === "H" || quality.startsWith("mi") || bass.includes("/H"));

  const lookup = srcCz ? NOTE_TO_SEMITONE_CZ : NOTE_TO_SEMITONE_INTL;
  const scale = targetNotation === "cz" ? SHARP_CZ : SHARP_INTL;

  if (!Object.prototype.hasOwnProperty.call(lookup, root)) return raw;

  const mod = (n) => ((n % 12) + 12) % 12;
  const newRoot = scale[mod(lookup[root] + semitones)];
  const newQuality = formatQuality(quality, targetNotation);

  let newBass = "";
  if (bass.startsWith("/")) {
    const bassNote = bass.slice(1);
    if (Object.prototype.hasOwnProperty.call(lookup, bassNote)) {
      newBass = "/" + scale[mod(lookup[bassNote] + semitones)];
    } else {
      newBass = bass;
    }
  }
  return `${newRoot}${newQuality}${newBass}`;
}

function isChordLine(line) {
  const stripped = line.trim();
  if (!stripped) return false;
  if (stripped.startsWith("[") && stripped.endsWith("]") && isSectionMarker(stripped.slice(1, -1))) {
    return false;
  }
  const tokens = stripped
    .split(/\s+/)
    .filter((t) => t && !CHORD_LINE_FILLER_RE.test(t))
    .map((t) => t.replace(/^[.,;:|()*]+|[.,;:|()*]+$/g, ""))
    .filter(Boolean);
  if (!tokens.length) return false;
  if (tokens.length === 1 && (tokens[0] === "A" || tokens[0] === "I")) return false;
  const validCount = tokens.filter((t) => isValidChord(t)).length;
  return validCount > 0 && validCount / tokens.length >= 0.75;
}

function extractChordPositions(chordLine) {
  const positions = [];
  const re = /\S+/g;
  let m;
  while ((m = re.exec(chordLine)) !== null) {
    const cleaned = m[0].replace(/^[.,;:|()]+|[.,;:|()]+$/g, "");
    if (isValidChord(cleaned)) {
      positions.push([m.index, cleaned]);
    }
  }
  return positions;
}

function mergeChordsIntoLyric(chordLine, lyricLine) {
  const positions = extractChordPositions(chordLine);
  if (!positions.length) return lyricLine;
  const maxCol = Math.max(...positions.map(([col]) => col));
  let result = lyricLine.replace(/[\r\n]+$/, "");
  if (result.length < maxCol) {
    result = result.padEnd(maxCol, " ");
  }
  for (let i = positions.length - 1; i >= 0; i--) {
    const [col, chord] = positions[i];
    const idx = Math.min(col, result.length);
    result = result.slice(0, idx) + `[${chord}]` + result.slice(idx);
  }
  return result.trimEnd();
}

function autoConvertToChordPro(rawText) {
  if (!rawText) return "";
  let text = String(rawText).replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  text = text.replace(/\[\/?tab\]/gi, "");
  if (text.toLowerCase().includes("[ch]")) {
    text = text.replace(/\[ch\](.*?)\[\/ch\]/gi, "$1");
  }

  const lines = text.split("\n");
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const brackets = [...line.matchAll(CHORDPRO_BRACKET_RE)].map((m) => m[1]);
    if (brackets.length && brackets.some((b) => isValidChord(b))) {
      out.push(line.trimEnd());
      i++;
      continue;
    }

    if (isChordLine(line)) {
      if (i + 1 < lines.length && lines[i + 1].trim() && !isChordLine(lines[i + 1])) {
        const nextLine = lines[i + 1];
        const nextStripped = nextLine.trim();
        if (!(nextStripped.startsWith("[") && nextStripped.endsWith("]") && isSectionMarker(nextStripped.slice(1, -1)))) {
          out.push(mergeChordsIntoLyric(line, nextLine));
          i += 2;
          continue;
        }
      }
      const chordsOnly = extractChordPositions(line).map(([, c]) => `[${c}]`).join("  ");
      out.push(chordsOnly);
      i++;
      continue;
    }

    out.push(line.trimEnd());
    i++;
  }
  return out.join("\n").trim();
}

function estimateKey(chordProText, notation = "cz") {
  const srcCz = detectSourceIsCzech(chordProText);
  const found = [];
  for (const m of String(chordProText || "").matchAll(CHORDPRO_BRACKET_RE)) {
    const tok = m[1].trim();
    if (!isSectionMarker(tok) && isValidChord(tok)) {
      found.push(transposeChord(tok, 0, notation, srcCz));
    }
  }
  if (!found.length) return "—";
  return found[0];
}

function extractUniqueChords(chordProText, transposeOffset = 0, notation = "cz") {
  const srcCz = detectSourceIsCzech(chordProText);
  const seen = new Set();
  const ordered = [];
  for (const m of String(chordProText || "").matchAll(CHORDPRO_BRACKET_RE)) {
    const inner = m[1].trim();
    if (!inner || isSectionMarker(inner) || !isValidChord(inner)) continue;
    const t = transposeChord(inner, transposeOffset, notation, srcCz);
    if (!seen.has(t)) {
      seen.add(t);
      ordered.push(t);
    }
  }
  return ordered;
}

function renderChordProToHtml(chordProText, transposeOffset = 0, notation = "cz") {
  const srcCz = detectSourceIsCzech(chordProText);
  const lines = String(chordProText || "").split("\n");
  const blocks = [];

  for (const rawLine of lines) {
    const stripped = rawLine.trim();
    if (!stripped) {
      blocks.push('<div class="song-spacer"></div>');
      continue;
    }

    // Section header when whole line is a single [Section] marker
    if (
      stripped.startsWith("[") &&
      stripped.endsWith("]") &&
      !stripped.slice(1, -1).includes("[") &&
      !stripped.slice(1, -1).includes("]") &&
      isSectionMarker(stripped.slice(1, -1))
    ) {
      const label = escapeHtml(stripped.slice(1, -1).trim());
      blocks.push(`<div class="song-section">▸ ${label}</div>`);
      continue;
    }

    // Parse inline [Chord] segments into paired chord-over-lyric tokens
    const segments = [];
    let lastIdx = 0;
    let hasChords = false;
    CHORDPRO_BRACKET_RE.lastIndex = 0;
    let m;
    while ((m = CHORDPRO_BRACKET_RE.exec(rawLine)) !== null) {
      if (m.index > lastIdx) {
        const prevText = rawLine.slice(lastIdx, m.index);
        if (segments.length && segments[segments.length - 1].lyric === null) {
          segments[segments.length - 1].lyric = prevText;
        } else {
          segments.push({ chord: null, lyric: prevText });
        }
      }
      const inner = m[1].trim();
      if (!isSectionMarker(inner) && isValidChord(inner)) {
        hasChords = true;
        const tChord = transposeChord(inner, transposeOffset, notation, srcCz);
        segments.push({ chord: tChord, lyric: null });
      } else {
        segments.push({ chord: null, lyric: m[0] });
      }
      lastIdx = m.index + m[0].length;
    }
    if (lastIdx < rawLine.length) {
      const tail = rawLine.slice(lastIdx);
      if (segments.length && segments[segments.length - 1].lyric === null) {
        segments[segments.length - 1].lyric = tail;
      } else {
        segments.push({ chord: null, lyric: tail });
      }
    }

    if (!hasChords) {
      blocks.push(`<div class="song-line song-line-plain">${escapeHtml(rawLine)}</div>`);
      continue;
    }

    const tokensHtml = segments
      .map((seg) => {
        const lyricText = seg.lyric === null ? "" : seg.lyric;
        if (seg.chord) {
          const safeChord = escapeHtml(seg.chord);
          const lyricDisplay = lyricText ? escapeHtml(lyricText) : "&nbsp;";
          return (
            `<span class="chord-pair">` +
            `<button type="button" class="chord-badge" data-chord="${safeChord}">${safeChord}</button>` +
            `<span class="lyric-seg">${lyricDisplay}</span>` +
            `</span>`
          );
        }
        return (
          `<span class="chord-pair">` +
          `<span class="chord-empty">&nbsp;</span>` +
          `<span class="lyric-seg">${escapeHtml(lyricText)}</span>` +
          `</span>`
        );
      })
      .join("");

    blocks.push(`<div class="song-line">${tokensHtml}</div>`);
  }

  return blocks.join("\n");
}

window.ZpevnikChords = {
  isSectionMarker,
  isValidChord,
  transposeChord,
  autoConvertToChordPro,
  estimateKey,
  extractUniqueChords,
  renderChordProToHtml,
  escapeHtml,
  CHORD_TOKEN_RE,
};
