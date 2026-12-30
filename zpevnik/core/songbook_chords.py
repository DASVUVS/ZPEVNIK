"""ChordPro parser, auto-chord detector, 12-semitone transposition engine, and HTML/text renderer."""

from __future__ import annotations

import html as html_lib
import re
from collections import Counter
from urllib.parse import quote

# Chromatic scales (0 = C .. 11 = B/H)
_SHARP_INTL = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_SHARP_CZ = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "B", "H"]
_FLAT_INTL = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
_FLAT_CZ = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "B", "H"]

# Map note name -> semitone (0..11) for international and Czech notations
_NOTE_TO_SEMITONE_INTL: dict[str, int] = {
    "C": 0, "C#": 1, "Db": 1, "Cis": 1, "Des": 1,
    "D": 2, "D#": 3, "Eb": 3, "Dis": 3, "Es": 3,
    "E": 4, "Fb": 4, "E#": 5,
    "F": 5, "F#": 6, "Gb": 6, "Fis": 6, "Ges": 6,
    "G": 7, "G#": 8, "Ab": 8, "Gis": 8, "As": 8,
    "A": 9, "A#": 10, "Bb": 10, "Ais": 10,
    "B": 11, "H": 11, "Cb": 11, "Ces": 11,
}

_NOTE_TO_SEMITONE_CZ: dict[str, int] = {
    **_NOTE_TO_SEMITONE_INTL,
    "B": 10,   # In Czech notation, B = Bb (10) and H = B natural (11)
    "Bb": 10,
    "H": 11,
}

# Comprehensive musical chord regex (supports C, Ami, F#m7, G/H, Dmaj7, Bb, Es, Csus4, E7+, Hmi7/5-, G6/9, C°7, etc.)
_ROOT_PAT = r"(?:Cis|Dis|Fis|Gis|Ais|Des|Ges|Ces|Es|As|[A-H](?:#|b)?)"
_QUALITY_PAT = (
    r"(?:maj|min|mi|m|dim|aug|sus|add|M|°|ø)?"
    r"(?:2|4|5|6|7|9|11|13)?"
    r"(?:(?:maj|min|mi|m|dim|aug|sus|add|°|ø)(?:2|4|5|6|7|9|11|13)?)?"
    r"(?:(?:#|b|\+|-)(?:5|7|9|11|13)?)?"
    r"(?:(?:#|b|\+|-)(?:5|7|9|11|13))*"
    r"(?:/(?:4|5[+-b#]?|6|7[+-]?|9[+-b#]?|11[#+-]?|13[b+-]?))?"
    r"(?:\((?:add|sus|maj|min|b|#|\+|-)?[0-9]{1,2}[+-]?\))?"
)
_BASS_PAT = rf"(?:/{_ROOT_PAT})?"

CHORD_TOKEN_RE = re.compile(rf"^(?P<root>{_ROOT_PAT})(?P<quality>{_QUALITY_PAT})(?P<bass>{_BASS_PAT})$")
CHORDPRO_BRACKET_RE = re.compile(r"\[([^\[\]\r\n]+)\]")

# Section headers like [Intro], [Chorus], [Refrén], [Sloka 1], [Verse 2], [Bridge]
_SECTION_KEYWORDS = {
    "intro", "outro", "verse", "chorus", "bridge", "solo", "pre-chorus", "interlude",
    "refrén", "refren", "ref", "r", "sloka", "mezihra", "dohra", "předehra", "predehra",
    "coda", "instrumental", "ending", "hook", "tag",
}

_CHORD_LINE_FILLER_RE = re.compile(r"^(?:[|/\\\-–—.,:;*]+|\(?[x×]?\d+[x×]?\)?|N\.?C\.?)$", re.IGNORECASE)


def is_section_marker(token: str) -> bool:
    """Return True if a bracketed token like [Chorus] or [Refrén 1] is a song section header, not a chord."""
    cleaned = token.strip().rstrip(":").lower()
    if not cleaned:
        return False
    first_word = re.split(r"[\s0-9.:-]+", cleaned)[0]
    if first_word in _SECTION_KEYWORDS or cleaned in _SECTION_KEYWORDS:
        return True
    # Multi-word descriptions like "Verse 1" or "Guitar Solo" are never chords
    if " " in cleaned and not is_valid_chord(cleaned):
        return True
    return False


def is_valid_chord(token: str) -> bool:
    """Return True if token is a valid musical chord symbol (e.g., C, Ami, F#m7, G/H, Dmaj7, E7+, Hmi7/5-)."""
    cleaned = token.strip().strip(".,;:|()*")
    if not cleaned or len(cleaned) > 16:
        return False
    if cleaned.lower() in _SECTION_KEYWORDS:
        return False
    m = CHORD_TOKEN_RE.match(cleaned)
    if not m:
        return False
    root = m.group("root")
    if root not in _NOTE_TO_SEMITONE_INTL:
        return False
    return True


def _detect_source_is_czech(text: str) -> bool:
    """Heuristic: return True if chord symbols in text use Czech notation (H, Ami, Dmi, Es...)."""
    tokens = CHORDPRO_BRACKET_RE.findall(text)
    for tok in tokens:
        t = tok.strip()
        if re.search(r"(^|/)H($|m|mi|7|maj|dim|sus)", t):
            return True
        if re.search(r"^[A-H](#|b)?mi(7|9|6)?(/|$)", t):
            return True
    return False


def _format_quality(quality: str, target_notation: str) -> str:
    """Convert minor suffix between Czech ('mi') and International ('m') while preserving extensions."""
    if not quality:
        return ""
    if target_notation == "cz":
        # Convert leading 'm' (not 'maj' or 'mi' or 'min') to 'mi'
        if re.match(r"^m(?!aj|i|in)", quality):
            return "mi" + quality[1:]
        if quality.startswith("min"):
            return "mi" + quality[3:]
        return quality
    else:
        # International: convert leading 'mi' or 'min' to 'm'
        if quality.startswith("min"):
            return "m" + quality[3:]
        if quality.startswith("mi"):
            return "m" + quality[2:]
        return quality


def transpose_chord(
    chord: str,
    semitones: int = 0,
    target_notation: str = "cz",
    source_is_czech: bool | None = None,
) -> str:
    """Transpose a single chord by `semitones` and format in 'cz' (H/Ami) or 'intl' (B/Am) notation."""
    raw = chord.strip()
    if not raw or is_section_marker(raw):
        return raw

    # Strip trailing punctuation if any
    m = CHORD_TOKEN_RE.match(raw)
    if not m:
        return raw

    root = m.group("root")
    quality = m.group("quality") or ""
    bass = m.group("bass") or ""

    if source_is_czech is None:
        source_is_czech = root == "H" or quality.startswith("mi") or "/H" in bass

    lookup = _NOTE_TO_SEMITONE_CZ if source_is_czech else _NOTE_TO_SEMITONE_INTL
    scale = _SHARP_CZ if target_notation == "cz" else _SHARP_INTL

    if root not in lookup:
        return raw

    new_root = scale[(lookup[root] + semitones) % 12]
    new_quality = _format_quality(quality, target_notation)

    new_bass = ""
    if bass.startswith("/"):
        bass_note = bass[1:]
        if bass_note in lookup:
            new_bass = "/" + scale[(lookup[bass_note] + semitones) % 12]
        else:
            new_bass = bass

    return f"{new_root}{new_quality}{new_bass}"


def transpose_chordpro(
    content: str,
    semitones: int = 0,
    target_notation: str = "cz",
) -> str:
    """Transpose all [Chord] markers in ChordPro text by `semitones`."""
    src_cz = _detect_source_is_czech(content)

    def _repl(match: re.Match[str]) -> str:
        inner = match.group(1)
        if is_section_marker(inner) or not is_valid_chord(inner):
            return match.group(0)
        return f"[{transpose_chord(inner, semitones, target_notation, source_is_czech=src_cz)}]"

    return CHORDPRO_BRACKET_RE.sub(_repl, content)


def _is_chord_line(line: str) -> bool:
    """Return True if a plain-text line consists primarily of chord symbols (chords above lyrics)."""
    stripped = line.strip()
    if not stripped:
        return False
    # Ignore pure section lines like [Chorus] or Verse 1:
    if stripped.startswith("[") and stripped.endswith("]") and is_section_marker(stripped[1:-1]):
        return False

    raw_tokens = [t for t in stripped.split() if t and not _CHORD_LINE_FILLER_RE.match(t)]
    tokens = [t.strip(".,;:|()*") for t in raw_tokens if t.strip(".,;:|()*")]
    if not tokens:
        return False

    # Reject single-word "A" (Czech conjunction) unless it has multiple spaces/chords
    if len(tokens) == 1 and tokens[0] in ("A", "I"):
        return False

    valid_count = sum(1 for t in tokens if is_valid_chord(t))
    # Require at least 75% of meaningful tokens on the line to be valid chords (and >=1 valid chord)
    return valid_count > 0 and (valid_count / len(tokens)) >= 0.75


def _extract_chord_positions(chord_line: str) -> list[tuple[int, str]]:
    """Return [(column_index, cleaned_chord)] for each chord token on a chord line."""
    positions: list[tuple[int, str]] = []
    for m in re.finditer(r"\S+", chord_line):
        raw_tok = m.group(0)
        cleaned = raw_tok.strip(".,;:|()")
        if is_valid_chord(cleaned):
            positions.append((m.start(), cleaned))
    return positions


def _merge_chords_into_lyric(chord_line: str, lyric_line: str) -> str:
    """Inject chords from `chord_line` at matching character columns into `lyric_line`."""
    positions = _extract_chord_positions(chord_line)
    if not positions:
        return lyric_line

    # Pad lyric line if chords extend past the end of the text
    max_col = max(col for col, _ in positions)
    padded = lyric_line.rstrip("\r\n")
    if len(padded) < max_col:
        padded = padded.ljust(max_col)

    # Insert from right to left so earlier column indices remain valid
    result = padded
    for col, chord in reversed(positions):
        col = min(col, len(result))
        result = result[:col] + f"[{chord}]" + result[col:]
    return result.rstrip()


def auto_convert_to_chordpro(raw_text: str) -> str:
    """Convert raw text (chords-above-lyrics, Ultimate Guitar [ch]...[/ch], or ChordPro) to unified ChordPro."""
    if not raw_text:
        return ""

    # Normalize Ultimate Guitar tags: [ch]Am7[/ch] -> Am7 (preserving column spacing on chord lines)
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\[/?tab\]", "", text, flags=re.IGNORECASE)
    if "[ch]" in text.lower():
        text = re.sub(r"\[ch\](.*?)\[/ch\]", r"\1", text, flags=re.IGNORECASE)

    lines = text.split("\n")
    out_lines: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        # Keep already-ChordPro lines (containing valid [Chord] tags) as-is
        existing_brackets = CHORDPRO_BRACKET_RE.findall(line)
        if existing_brackets and any(is_valid_chord(b) for b in existing_brackets):
            out_lines.append(line.rstrip())
            i += 1
            continue

        if _is_chord_line(line):
            # Look ahead: if next line is a non-empty lyric line (not a chord line / section), merge!
            if i + 1 < len(lines):
                nxt = lines[i + 1]
                nxt_s = nxt.strip()
                if nxt_s and not _is_chord_line(nxt) and not (nxt_s.startswith("[") and nxt_s.endswith("]")):
                    out_lines.append(_merge_chords_into_lyric(line, nxt))
                    i += 2
                    continue
            # Standalone instrumental chord line -> wrap each chord in [Chord]
            positions = _extract_chord_positions(line)
            out_lines.append("  ".join(f"[{c}]" for _, c in positions))
            i += 1
            continue

        out_lines.append(line.rstrip())
        i += 1

    # Collapse excessive blank lines (>2)
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()
    return cleaned


def estimate_key(chordpro_text: str, target_notation: str = "cz") -> str:
    """Estimate the song's musical key from its first/last/most common chords."""
    chords = [
        c.strip()
        for c in CHORDPRO_BRACKET_RE.findall(chordpro_text)
        if is_valid_chord(c) and not is_section_marker(c)
    ]
    if not chords:
        return "—"

    src_cz = _detect_source_is_czech(chordpro_text)
    normalized = [transpose_chord(c, 0, target_notation, source_is_czech=src_cz) for c in chords]
    # Strip extensions beyond minor/major for key label (e.g., Ami7 -> Ami, G7 -> G)
    base_keys: list[str] = []
    for ch in normalized:
        m = CHORD_TOKEN_RE.match(ch)
        if m:
            root = m.group("root")
            qual = m.group("quality") or ""
            is_minor = bool(re.match(r"^(mi|min|m(?!aj))", qual))
            suffix = ("mi" if target_notation == "cz" else "m") if is_minor else ""
            base_keys.append(f"{root}{suffix}")

    if not base_keys:
        return normalized[0]

    # Prefer last chord if it matches first chord (classic cadence), else first chord or most common
    if base_keys[0] == base_keys[-1]:
        return base_keys[0]
    counts = Counter(base_keys)
    most_common_key, _ = counts.most_common(1)[0]
    return base_keys[0] if counts[base_keys[0]] >= counts[most_common_key] * 0.6 else most_common_key


def _split_chordpro_line(line: str) -> tuple[str, str]:
    """Split a ChordPro line into two aligned monospace lines: (chords_line, lyrics_line)."""
    chords_buf: list[str] = []
    lyrics_buf: list[str] = []
    lyric_col = 0
    chord_col = 0

    pos = 0
    for m in CHORDPRO_BRACKET_RE.finditer(line):
        text_before = line[pos:m.start()]
        if text_before:
            lyrics_buf.append(text_before)
            lyric_col += len(text_before)

        token = m.group(1)
        if is_valid_chord(token) and not is_section_marker(token):
            # Ensure chords don't collide horizontally
            if chord_col > lyric_col:
                pad_lyrics = chord_col - lyric_col
                lyrics_buf.append(" " * pad_lyrics)
                lyric_col += pad_lyrics
            elif lyric_col > chord_col:
                chords_buf.append(" " * (lyric_col - chord_col))
                chord_col = lyric_col
            chords_buf.append(token + " ")
            chord_col += len(token) + 1
        else:
            # Keep section markers inline on lyrics line
            lyrics_buf.append(m.group(0))
            lyric_col += len(m.group(0))
        pos = m.end()

    tail = line[pos:]
    if tail:
        lyrics_buf.append(tail)

    return "".join(chords_buf).rstrip(), "".join(lyrics_buf).rstrip()


def render_chordpro_to_plain(
    content: str,
    transpose_offset: int = 0,
    notation: str = "cz",
) -> str:
    """Render ChordPro text into clean plain text with transposed chords aligned above lyrics."""
    transposed = transpose_chordpro(content, transpose_offset, notation)
    out: list[str] = []
    for line in transposed.splitlines():
        if not line.strip():
            out.append("")
            continue
        if CHORDPRO_BRACKET_RE.search(line):
            c_line, l_line = _split_chordpro_line(line)
            if c_line:
                out.append(c_line)
            if l_line:
                out.append(l_line)
        else:
            out.append(line)
    return "\n".join(out)


def render_chordpro_to_html(
    content: str,
    transpose_offset: int = 0,
    notation: str = "cz",
    font_size: int = 15,
) -> str:
    """Render ChordPro text into dark-mode HTML with colored chords aligned above lyrics."""
    transposed = transpose_chordpro(content, transpose_offset, notation)
    blocks: list[str] = []

    for line in transposed.splitlines():
        stripped = line.strip()
        if not stripped:
            blocks.append("<div style='height: 10px;'></div>")
            continue

        # Section header like [Refrén] or [Chorus] (must NOT contain inner brackets like [B]text[F#])
        if (
            stripped.startswith("[")
            and stripped.endswith("]")
            and "[" not in stripped[1:-1]
            and "]" not in stripped[1:-1]
            and is_section_marker(stripped[1:-1])
        ):
            label = html_lib.escape(stripped[1:-1])
            blocks.append(
                f"<div style='margin-top: 12px; margin-bottom: 4px; color: #A5B4FC; "
                f"font-weight: 700; font-size: {max(12, font_size - 1)}px;'>▸ {label}</div>"
            )
            continue

        if CHORDPRO_BRACKET_RE.search(line):
            c_line, l_line = _split_chordpro_line(line)
            if c_line:
                # Wrap each chord token in a hoverable chord: link (URL-encoded so '#' in G#/F# isn't a fragment!)
                parts: list[str] = []
                last = 0
                for m in re.finditer(r"\S+", c_line):
                    if m.start() > last:
                        parts.append("&nbsp;" * (m.start() - last))
                    tok = m.group(0)
                    esc_tok = html_lib.escape(tok)
                    encoded_tok = quote(tok, safe="")
                    parts.append(
                        f"<a href='chord:{encoded_tok}' "
                        f"style='color: #38BDF8; text-decoration: none; font-weight: 700;'>{esc_tok}</a>"
                    )
                    last = m.end()
                if last < len(c_line):
                    parts.append("&nbsp;" * (len(c_line) - last))
                blocks.append(
                    f"<div style='color: #38BDF8; font-weight: 700; line-height: 1.25; "
                    f"margin-top: 4px;'>{''.join(parts)}</div>"
                )
            if l_line:
                esc_l = html_lib.escape(l_line).replace(" ", "&nbsp;")
                blocks.append(f"<div style='color: #F1F5F9; line-height: 1.35;'>{esc_l}</div>")
        elif _is_chord_line(line):
            src_cz = _detect_source_is_czech(content)
            parts = []
            last = 0
            for m in re.finditer(r"\S+", line):
                if m.start() > last:
                    parts.append("&nbsp;" * (m.start() - last))
                raw_tok = m.group(0)
                cleaned = raw_tok.strip(".,;:|()*")
                if is_valid_chord(cleaned):
                    t_tok = transpose_chord(cleaned, transpose_offset, notation, source_is_czech=src_cz)
                    esc_tok = html_lib.escape(t_tok)
                    encoded_tok = quote(t_tok, safe="")
                    parts.append(
                        f"<a href='chord:{encoded_tok}' "
                        f"style='color: #38BDF8; text-decoration: none; font-weight: 700;'>{esc_tok}</a>"
                    )
                else:
                    parts.append(f"<span style='color: #94A3B8;'>{html_lib.escape(raw_tok)}</span>")
                last = m.end()
            blocks.append(
                f"<div style='color: #38BDF8; font-weight: 700; line-height: 1.25; margin-top: 4px;'>"
                f"{''.join(parts)}</div>"
            )
        else:
            esc = html_lib.escape(line).replace(" ", "&nbsp;")
            blocks.append(f"<div style='color: #F1F5F9; line-height: 1.45;'>{esc}</div>")

    return (
        f"<div style='font-family: \"Cascadia Mono\", \"Consolas\", \"Courier New\", monospace; "
        f"font-size: {font_size}px; color: #F1F5F9;'>"
        + "".join(blocks)
        + "</div>"
    )
