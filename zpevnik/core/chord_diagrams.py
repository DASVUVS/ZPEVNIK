"""Guitar chord diagram library and QPainter renderer (open + smart CAGED barre chords)."""

from __future__ import annotations

import re

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap

from zpevnik.core.songbook_chords import (
    CHORDPRO_BRACKET_RE,
    CHORD_TOKEN_RE,
    _detect_source_is_czech,
    is_section_marker,
    is_valid_chord,
    transpose_chord,
)

# Standard guitar voicings: 6 strings (Low E, A, D, G, B, High E)
# -1 = muted (X), 0 = open (O), >0 = fret number
_OPEN_VOICINGS: dict[str, tuple[int, int, int, int, int, int]] = {
    # Major
    "C": (-1, 3, 2, 0, 1, 0),
    "D": (-1, -1, 0, 2, 3, 2),
    "E": (0, 2, 2, 1, 0, 0),
    "F": (1, 3, 3, 2, 1, 1),
    "G": (3, 2, 0, 0, 0, 3),
    "A": (-1, 0, 2, 2, 2, 0),
    "B": (-1, 2, 4, 4, 4, 2),
    # Minor
    "Am": (-1, 0, 2, 2, 1, 0),
    "Dm": (-1, -1, 0, 2, 3, 1),
    "Em": (0, 2, 2, 0, 0, 0),
    "Bm": (-1, 2, 4, 4, 3, 2),
    "Cm": (-1, 3, 5, 5, 4, 3),
    "Fm": (1, 3, 3, 1, 1, 1),
    "Gm": (3, 5, 5, 3, 3, 3),
    # Dominant 7
    "C7": (-1, 3, 2, 3, 1, 0),
    "D7": (-1, -1, 0, 2, 1, 2),
    "E7": (0, 2, 0, 1, 0, 0),
    "F7": (1, 3, 1, 2, 1, 1),
    "G7": (3, 2, 0, 0, 0, 1),
    "A7": (-1, 0, 2, 0, 2, 0),
    "B7": (-1, 2, 1, 2, 0, 2),
    # Minor 7
    "Am7": (-1, 0, 2, 0, 1, 0),
    "Dm7": (-1, -1, 0, 2, 1, 1),
    "Em7": (0, 2, 0, 0, 0, 0),
    "Bm7": (-1, 2, 4, 2, 3, 2),
    "F#m7": (2, 4, 2, 2, 2, 2),
    # Major 7
    "Cmaj7": (-1, 3, 2, 0, 0, 0),
    "Dmaj7": (-1, -1, 0, 2, 2, 2),
    "Emaj7": (0, 2, 1, 1, 0, 0),
    "Fmaj7": (-1, -1, 3, 2, 1, 0),
    "Gmaj7": (3, 2, 0, 0, 0, 2),
    "Amaj7": (-1, 0, 2, 1, 2, 0),
    # Sus2 / Sus4 / Add9
    "Dsus2": (-1, -1, 0, 2, 3, 0),
    "Dsus4": (-1, -1, 0, 2, 3, 3),
    "Asus2": (-1, 0, 2, 2, 0, 0),
    "Asus4": (-1, 0, 2, 2, 3, 0),
    "Esus4": (0, 2, 2, 2, 0, 0),
    "Csus4": (-1, 3, 3, 0, 1, 1),
    "Gsus4": (3, 3, 0, 0, 1, 3),
    "Cadd9": (-1, 3, 2, 0, 3, 0),
    "Gadd9": (3, 2, 0, 2, 0, 3),
    "Dadd9": (-1, -1, 0, 2, 3, 0),
    "Em9": (0, 2, 2, 0, 0, 2),
    # Power chords
    "E5": (0, 2, 2, -1, -1, -1),
    "A5": (-1, 0, 2, 2, -1, -1),
    "D5": (-1, -1, 0, 2, 3, -1),
}

# Movable E-shape (root on 6th string, E=4) and A-shape (root on 5th string, A=9) barre templates
# Values are relative offsets from the barre fret (0 = barre fret, -1 = muted)
_E_SHAPE_OFFSETS: dict[str, tuple[int, int, int, int, int, int]] = {
    "": (0, 2, 2, 1, 0, 0),
    "m": (0, 2, 2, 0, 0, 0),
    "7": (0, 2, 0, 1, 0, 0),
    "m7": (0, 2, 0, 0, 0, 0),
    "maj7": (0, 2, 1, 1, 0, 0),
    "sus4": (0, 2, 2, 2, 0, 0),
    "5": (0, 2, 2, -1, -1, -1),
    "dim": (0, 1, 2, 0, -1, -1),
    "aug": (0, 3, 2, 1, 1, 0),
    "6": (0, 2, 2, 1, 2, 0),
    "m6": (0, 2, 2, 0, 2, 0),
}

_A_SHAPE_OFFSETS: dict[str, tuple[int, int, int, int, int, int]] = {
    "": (-1, 0, 2, 2, 2, 0),
    "m": (-1, 0, 2, 2, 1, 0),
    "7": (-1, 0, 2, 0, 2, 0),
    "m7": (-1, 0, 2, 0, 1, 0),
    "maj7": (-1, 0, 2, 1, 2, 0),
    "sus2": (-1, 0, 2, 2, 0, 0),
    "sus4": (-1, 0, 2, 2, 3, 0),
    "add9": (-1, 0, 2, 4, 2, 0),
    "5": (-1, 0, 2, 2, -1, -1),
    "dim": (-1, 0, 1, 2, 1, -1),
    "aug": (-1, 0, 3, 2, 2, 1),
    "6": (-1, 0, 2, 2, 2, 2),
    "9": (-1, 0, 2, 0, 0, 0),
}

_INTL_ROOT_SEMITONE: dict[str, int] = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
    "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11,
}


def _normalize_quality_for_diagram(quality: str) -> str:
    """Simplify complex chord extensions to the closest playable diagram template."""
    q = quality.strip()
    if not q:
        return ""
    if q.startswith("maj7") or q.startswith("M7"):
        return "maj7"
    if re.match(r"^(?:mi|min|m(?!aj))7", q):
        return "m7"
    if re.match(r"^(?:mi|min|m(?!aj))6", q):
        return "m6"
    if re.match(r"^(?:mi|min|m(?!aj))", q):
        return "m"
    if "sus4" in q:
        return "sus4"
    if "sus2" in q:
        return "sus2"
    if "add9" in q:
        return "add9"
    if "dim" in q:
        return "dim"
    if "aug" in q or "+" in q:
        return "aug"
    if q.startswith("9"):
        return "9"
    if q.startswith("7"):
        return "7"
    if q.startswith("6"):
        return "6"
    if q == "5":
        return "5"
    return ""


def get_guitar_voicing(chord_name: str, notation: str = "cz") -> tuple[int, int, int, int, int, int] | None:
    """Return a 6-string guitar fret tuple (low E..high E) for any valid chord."""
    # Convert to international notation (0 semitones) so lookup is unified
    intl = transpose_chord(chord_name, 0, target_notation="intl", source_is_czech=(notation == "cz"))
    # Strip slash bass for main chord shape lookup
    main_part = intl.split("/", 1)[0].strip()

    if main_part in _OPEN_VOICINGS:
        return _OPEN_VOICINGS[main_part]

    m = CHORD_TOKEN_RE.match(main_part)
    if not m:
        return None

    root = m.group("root")
    qual_raw = m.group("quality") or ""
    qual = _normalize_quality_for_diagram(qual_raw)

    simple_key = f"{root}{qual}"
    if simple_key in _OPEN_VOICINGS:
        return _OPEN_VOICINGS[simple_key]

    semi = _INTL_ROOT_SEMITONE.get(root)
    if semi is None:
        return None

    # Compute fret for E-shape (root on low E string = 4) and A-shape (root on A string = 9)
    e_fret = (semi - 4) % 12
    if e_fret == 0:
        e_fret = 12
    a_fret = (semi - 9) % 12
    if a_fret == 0:
        a_fret = 12

    # Choose the lower-position barre shape (easier to play on guitar!)
    use_a = a_fret <= e_fret and qual in _A_SHAPE_OFFSETS
    if not use_a and qual not in _E_SHAPE_OFFSETS and qual in _A_SHAPE_OFFSETS:
        use_a = True

    if use_a:
        offsets = _A_SHAPE_OFFSETS.get(qual, _A_SHAPE_OFFSETS[""])
        return tuple(-1 if o < 0 else a_fret + o for o in offsets)  # type: ignore[return-value]

    offsets = _E_SHAPE_OFFSETS.get(qual, _E_SHAPE_OFFSETS[""])
    return tuple(-1 if o < 0 else e_fret + o for o in offsets)  # type: ignore[return-value]


def extract_unique_chords(
    chordpro_text: str,
    transpose_offset: int = 0,
    notation: str = "cz",
) -> list[str]:
    """Return unique transposed chords used in a ChordPro song in order of first appearance."""
    src_cz = _detect_source_is_czech(chordpro_text)
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in CHORDPRO_BRACKET_RE.findall(chordpro_text):
        tok = raw.strip()
        if not tok or is_section_marker(tok) or not is_valid_chord(tok):
            continue
        tr = transpose_chord(tok, transpose_offset, target_notation=notation, source_is_czech=src_cz)
        if tr not in seen:
            seen.add(tr)
            ordered.append(tr)
    return ordered


def render_chord_diagram_pixmap(
    chord_name: str,
    notation: str = "cz",
    width: int = 112,
    height: int = 132,
    light_mode: bool = False,
) -> QPixmap:
    """Render a crisp dark-mode or print-friendly light-mode guitar fretboard chord diagram."""
    pix = QPixmap(width, height)
    pix.fill(Qt.GlobalColor.transparent)

    if light_mode:
        c_bg = QColor("#FFFFFF")
        c_border = QColor("#CBD5E1")
        c_title = QColor("#0369A1")
        c_muted = QColor("#64748B")
        c_nut = QColor("#0F172A")
        c_fret = QColor("#94A3B8")
        c_string = QColor("#475569")
        c_fr_lbl = QColor("#334155")
        c_dot = QColor("#0F172A")
        c_dot_pen = QColor("#FFFFFF")
        c_x = QColor("#DC2626")
        c_o = QColor("#334155")
    else:
        c_bg = QColor("#181D2B")
        c_border = QColor("#2E374D")
        c_title = QColor("#38BDF8")
        c_muted = QColor("#94A3B8")
        c_nut = QColor("#E2E8F0")
        c_fret = QColor("#3B4661")
        c_string = QColor("#64748B")
        c_fr_lbl = QColor("#CBD5E1")
        c_dot = QColor("#38BDF8")
        c_dot_pen = QColor("#0F1117")
        c_x = QColor("#F87171")
        c_o = QColor("#94A3B8")

    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Card background
    bg_rect = QRectF(1, 1, width - 2, height - 2)
    painter.setBrush(c_bg)
    painter.setPen(QPen(c_border, 1.2))
    painter.drawRoundedRect(bg_rect, 10, 10)

    # Chord title
    title_font = QFont("Segoe UI", max(10, int(width * 0.105)), QFont.Weight.Bold)
    painter.setFont(title_font)
    painter.setPen(c_title)
    painter.drawText(QRectF(4, 4, width - 8, 22), Qt.AlignmentFlag.AlignCenter, chord_name)

    voicing = get_guitar_voicing(chord_name, notation=notation)
    if voicing is None:
        muted_font = QFont("Segoe UI", 9)
        painter.setFont(muted_font)
        painter.setPen(c_muted)
        painter.drawText(QRectF(8, 30, width - 16, height - 38), Qt.AlignmentFlag.AlignCenter, "Diagram\nnení k dispozici")
        painter.end()
        return pix

    # Determine starting fret window (4 frets displayed)
    fretted = [f for f in voicing if f > 0]
    max_fret = max(fretted) if fretted else 0
    min_fret = min(fretted) if fretted else 1
    if max_fret <= 4:
        base_fret = 1
    else:
        base_fret = min_fret

    # Grid geometry
    left_margin = width * 0.22
    right_margin = width * 0.13
    top_y = height * 0.30
    bottom_y = height * 0.89
    grid_w = width - left_margin - right_margin
    grid_h = bottom_y - top_y
    num_frets = 4
    str_step = grid_w / 5.0
    fret_step = grid_h / float(num_frets)

    # Draw frets (horizontal lines)
    for f in range(num_frets + 1):
        y = top_y + f * fret_step
        if f == 0 and base_fret == 1:
            painter.setPen(QPen(c_nut, 3.0))
        else:
            painter.setPen(QPen(c_fret, 1.1))
        painter.drawLine(int(left_margin), int(y), int(left_margin + grid_w), int(y))

    # Draw strings (vertical lines)
    for s in range(6):
        x = left_margin + s * str_step
        thickness = 1.6 - s * 0.12
        painter.setPen(QPen(c_string, thickness))
        painter.drawLine(int(x), int(top_y), int(x), int(bottom_y))

    # Fret position label (e.g., "3fr") for barre chords
    if base_fret > 1:
        fr_font = QFont("Segoe UI", max(8, int(width * 0.075)), QFont.Weight.Bold)
        painter.setFont(fr_font)
        painter.setPen(c_fr_lbl)
        painter.drawText(
            QRectF(2, top_y - 2, left_margin - 5, fret_step + 4),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"{base_fret}fr",
        )

    # Detect barre on base_fret (3+ strings on base_fret with no open strings)
    barre_strings = [s for s, f in enumerate(voicing) if f == base_fret]
    if base_fret > 1 and len(barre_strings) >= 3 and 0 not in voicing:
        first_s, last_s = min(barre_strings), max(barre_strings)
        by = top_y + fret_step * 0.5
        dot_r = min(str_step, fret_step) * 0.34
        bx1 = left_margin + first_s * str_step - dot_r
        bx2 = left_margin + last_s * str_step + dot_r
        painter.setBrush(c_dot)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(bx1, by - dot_r * 0.75, bx2 - bx1, dot_r * 1.5), dot_r * 0.75, dot_r * 0.75)

    # Draw open (O), muted (X), and finger dots
    marker_font = QFont("Segoe UI", max(8, int(width * 0.085)), QFont.Weight.Bold)
    painter.setFont(marker_font)
    dot_r = min(str_step, fret_step) * 0.36

    for s, fret in enumerate(voicing):
        x = left_margin + s * str_step
        if fret < 0:
            painter.setPen(c_x)
            painter.drawText(QRectF(x - 7, top_y - 17, 14, 15), Qt.AlignmentFlag.AlignCenter, "×")
        elif fret == 0:
            painter.setPen(QPen(c_o, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            r = 4.2
            painter.drawEllipse(QRectF(x - r, top_y - 13, r * 2, r * 2))
        else:
            rel = fret - base_fret + 1
            if 1 <= rel <= num_frets:
                y = top_y + (rel - 0.5) * fret_step
                painter.setBrush(c_dot)
                painter.setPen(QPen(c_dot_pen, 1.0))
                painter.drawEllipse(QRectF(x - dot_r, y - dot_r, dot_r * 2, dot_r * 2))

    painter.end()
    return pix
