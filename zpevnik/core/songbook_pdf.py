"""Single-page A4 songbook PDF generator (auto 1/2-column layout + auto-fit scaling)."""

from __future__ import annotations

import html
import re
from pathlib import Path

from PySide6.QtCore import QMarginsF, QSizeF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument

from zpevnik.core.chord_diagrams import extract_unique_chords
from zpevnik.core.songbook_chords import (
    CHORDPRO_BRACKET_RE,
    _detect_source_is_czech,
    is_section_marker,
    transpose_chord,
)
from zpevnik.core.songbook_db import SongRecord

# Czech single-letter prepositions and conjunctions that must never be orphaned at line end
_CZECH_SINGLE_LETTER_RE = re.compile(r"(^|[\s(\[\"„‚\u00a0])([aAiIkKoOsSuUvVzZ]) (?=\S)")


def format_czech_typography_html(text: str) -> str:
    """Escape text for HTML while preserving word-boundary wrapping and Czech typography.

    - Leading spaces and multi-space runs use &nbsp; so chord alignment stays intact.
    - Normal single spaces stay breakable so words are NEVER split mid-word.
    - Czech single-letter prepositions/conjunctions (a, i, k, o, s, u, v, z) are bound
      to the following word with &nbsp; so lines never end with a single hanging letter.
    """
    escaped = html.escape(text)
    # Preserve leading indentation
    m_lead = re.match(r"^( +)", escaped)
    lead = "&nbsp;" * len(m_lead.group(1)) if m_lead else ""
    body = escaped[len(m_lead.group(1)) :] if m_lead else escaped

    # Bind Czech single-letter prepositions/conjunctions to the next word (including chains like "a v lese")
    body = _CZECH_SINGLE_LETTER_RE.sub("\\1\\2\u00a0", body)
    body = _CZECH_SINGLE_LETTER_RE.sub("\\1\\2\u00a0", body)
    body = body.replace("\u00a0", "&nbsp;")

    # Preserve runs of 2+ consecutive spaces (keeps column spacing without turning whole line into 1 unbreakable token)
    body = re.sub(r" {2,}", lambda m: " " + "&nbsp;" * (len(m.group(0)) - 1), body)
    return lead + body


def _render_stanzas(
    chordpro_text: str,
    transpose_offset: int,
    notation: str,
    font_pt: float,
) -> list[tuple[int, str]]:
    """Split ChordPro song into stanza HTML blocks with estimated visual line weights."""
    src_cz = _detect_source_is_czech(chordpro_text)
    chord_pt = max(5.5, font_pt - 0.5)
    sec_pt = font_pt + 0.3

    stanzas: list[tuple[int, str]] = []
    cur_blocks: list[str] = []
    cur_weight = 0

    def _flush() -> None:
        nonlocal cur_blocks, cur_weight
        if cur_blocks:
            stanza_html = (
                "<div style='margin-bottom: 7px;'>"
                + "\n".join(cur_blocks)
                + "</div>"
            )
            stanzas.append((cur_weight + 1, stanza_html))
            cur_blocks = []
            cur_weight = 0

    for raw_line in chordpro_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            _flush()
            continue

        # Section header only when entire line is a single [Section] marker
        if (
            stripped.startswith("[")
            and stripped.endswith("]")
            and "[" not in stripped[1:-1]
            and "]" not in stripped[1:-1]
            and is_section_marker(stripped[1:-1])
        ):
            _flush()
            sec = html.escape(stripped[1:-1].strip())
            cur_blocks.append(
                f"<div style='margin-top: 2px; margin-bottom: 2px; font-weight: 700; "
                f"color: #B45309; font-size: {sec_pt:.1f}pt; "
                f"font-family: \"Segoe UI\", Arial, sans-serif;'>▸ {sec}</div>"
            )
            cur_weight += 1
            continue

        chord_line_chars: list[str] = []
        lyric_chars: list[str] = []
        has_chords = False
        pos = 0

        for match in CHORDPRO_BRACKET_RE.finditer(raw_line):
            lyric_seg = raw_line[pos : match.start()]
            if lyric_seg:
                lyric_chars.append(lyric_seg)
            raw_tok = match.group(1).strip()
            tr_tok = transpose_chord(
                raw_tok,
                transpose_offset,
                target_notation=notation,
                source_is_czech=src_cz,
            )
            has_chords = True
            target_col = sum(len(s) for s in lyric_chars)
            cur_len = sum(len(s) for s in chord_line_chars)
            if target_col > cur_len:
                chord_line_chars.append(" " * (target_col - cur_len))
            elif cur_len > 0 and not chord_line_chars[-1].endswith(" "):
                chord_line_chars.append(" ")
            chord_line_chars.append(tr_tok)
            pos = match.end()

        tail = raw_line[pos:]
        if tail:
            lyric_chars.append(tail)

        lyric_str = "".join(lyric_chars)
        chord_str = "".join(chord_line_chars).rstrip()

        if has_chords and chord_str:
            esc_chords = format_czech_typography_html(chord_str)
            cur_blocks.append(
                f"<div style='color: #0369A1; font-weight: 700; font-size: {chord_pt:.1f}pt; "
                "line-height: 1.08; margin-top: 2px; white-space: pre-wrap; "
                'font-family: "Cascadia Mono", "Consolas", "Courier New", monospace;\'>'
                f"{esc_chords}</div>"
            )
            cur_weight += 1

        if lyric_str.strip() or not has_chords:
            esc_lyric = format_czech_typography_html(lyric_str)
            cur_blocks.append(
                f"<div style='color: #0F172A; font-size: {font_pt:.1f}pt; line-height: 1.18; "
                "white-space: pre-wrap; "
                'font-family: "Cascadia Mono", "Consolas", "Courier New", monospace;\'>'
                f"{esc_lyric}</div>"
            )
            cur_weight += 1

    _flush()
    return stanzas


def _split_stanzas_two_columns(stanzas: list[tuple[int, str]]) -> tuple[str, str]:
    """Balance stanzas into left and right columns without splitting any stanza in half."""
    if len(stanzas) <= 1:
        return (stanzas[0][1] if stanzas else "", "")

    total = sum(w for w, _ in stanzas)
    target = total / 2.0
    acc = 0
    best_idx = 1
    best_diff = float("inf")

    for i in range(1, len(stanzas)):
        acc += stanzas[i - 1][0]
        diff = abs(acc - target)
        if diff < best_diff:
            best_diff = diff
            best_idx = i

    left_html = "\n".join(h for _, h in stanzas[:best_idx])
    right_html = "\n".join(h for _, h in stanzas[best_idx:])
    return left_html, right_html


def build_song_print_html(
    song: SongRecord,
    notation: str = "cz",
    columns: int = 1,
    font_pt: float = 10.0,
) -> str:
    """Build compact, print-ready A4 songbook HTML (1-column or 2-column left-to-right)."""
    offset = song.transpose_offset
    title_html = html.escape(song.title)
    artist_html = html.escape(song.artist) if song.artist else ""

    meta_parts: list[str] = []
    if artist_html:
        meta_parts.append(f"<b>{artist_html}</b>")
    if song.key and song.key != "—":
        tr_key = transpose_chord(song.key, offset, notation)
        if offset != 0:
            sign = f"+{offset}" if offset > 0 else str(offset)
            meta_parts.append(f"Tónina: <b>{html.escape(tr_key)}</b> (pův. {html.escape(song.key)}, {sign})")
        else:
            meta_parts.append(f"Tónina: <b>{html.escape(tr_key)}</b>")

    meta_line = " &nbsp;•&nbsp; ".join(meta_parts)

    # Compact written chord list right below the title (saves vertical space for 1-page A4!)
    unique_chords = extract_unique_chords(song.content, offset, notation)
    chords_bar = ""
    if unique_chords:
        chord_pills = " &nbsp;·&nbsp; ".join(
            f"<span style='color: #0369A1; font-weight: 700;'>{html.escape(ch)}</span>"
            for ch in unique_chords
        )
        chords_bar = (
            "<div style='margin-top: 4px; margin-bottom: 8px; padding: 4px 8px; "
            "background-color: #F1F5F9; border: 1px solid #CBD5E1; border-radius: 4px; "
            "font-size: 9pt; font-family: \"Segoe UI\", Arial, sans-serif;'>"
            f"<span style='color: #475569; font-weight: 700;'>Akordy:</span> &nbsp;{chord_pills}"
            "</div>"
        )

    stanzas = _render_stanzas(song.content, offset, notation, font_pt=font_pt)

    if columns == 2 and len(stanzas) > 1:
        left_html, right_html = _split_stanzas_two_columns(stanzas)
        body_html = (
            "<table width='100%' cellspacing='0' cellpadding='0' style='border-collapse: collapse;'>"
            "<tr>"
            f"<td width='50%' valign='top' style='padding-right: 10px; border-right: 1px solid #CBD5E1;'>{left_html}</td>"
            f"<td width='50%' valign='top' style='padding-left: 12px;'>{right_html}</td>"
            "</tr>"
            "</table>"
        )
    else:
        body_html = "\n".join(h for _, h in stanzas)

    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'></head>"
        "<body style='color: #0F172A; background: #FFFFFF; margin: 0; padding: 0; "
        "font-family: \"Segoe UI\", Arial, sans-serif;'>"
        "<div style='border-bottom: 1.5px solid #0F172A; padding-bottom: 5px; margin-bottom: 6px;'>"
        f"<div style='font-size: 14.5pt; font-weight: 700; color: #0F172A;'>{title_html}</div>"
        + (f"<div style='font-size: 9pt; color: #334155; margin-top: 2px;'>{meta_line}</div>" if meta_line else "")
        + "</div>"
        + chords_bar
        + f"<div>{body_html}</div>"
        + "</body></html>"
    )


def export_song_to_pdf(
    song: SongRecord,
    output_pdf_path: str | Path,
    notation: str = "cz",
) -> Path:
    """Render a SongRecord guaranteed to fit on a SINGLE clean A4 page (auto 1/2-column + auto-fit)."""
    out_path = Path(output_pdf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    writer = QPdfWriter(str(out_path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(10, 10, 10, 10), QPageLayout.Unit.Millimeter)
    writer.setResolution(150)
    writer.setTitle(song.title)
    if song.artist:
        writer.setCreator(f"Zpěvník — {song.artist}")

    # Measure layout in points (72 DPI) so font pt sizes map 1:1 to physical A4 dimensions
    page_rect_pt = writer.pageLayout().paintRectPoints()
    avail_w = float(page_rect_pt.width())
    avail_h = float(page_rect_pt.height())

    # Try candidate layouts from most readable to most compact until it fits on 1 page:
    # 1) 1-column at 10.5pt / 9.5pt (great for short songs)
    # 2) 2-column left-to-right from 9.5pt down to 6.0pt (classic Czech songbook layout!)
    candidates: list[tuple[int, float]] = [
        (1, 10.5),
        (1, 9.5),
        (2, 9.5),
        (2, 9.0),
        (2, 8.5),
        (2, 8.0),
        (2, 7.5),
        (2, 7.0),
        (2, 6.5),
        (2, 6.0),
    ]

    chosen_doc: QTextDocument | None = None
    for cols, fpt in candidates:
        doc = QTextDocument()
        doc.setDocumentMargin(0)
        doc.setTextWidth(avail_w)
        doc.setHtml(build_song_print_html(song, notation=notation, columns=cols, font_pt=fpt))
        if doc.size().height() <= avail_h:
            chosen_doc = doc
            break
        chosen_doc = doc  # keep most compact as fallback

    assert chosen_doc is not None
    doc_h = float(chosen_doc.size().height())

    # Render onto a single A4 page via QPainter (converting pt -> writer device pixels)
    painter = QPainter(writer)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    paint_rect_px = writer.pageLayout().paintRectPixels(writer.resolution())
    pt_to_px = paint_rect_px.width() / avail_w
    fit_scale = min(1.0, avail_h / doc_h) if doc_h > 0 else 1.0
    total_scale = pt_to_px * fit_scale

    painter.scale(total_scale, total_scale)
    chosen_doc.drawContents(painter)
    painter.end()
    return out_path
