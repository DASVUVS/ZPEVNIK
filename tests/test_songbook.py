"""Unit tests for SongBook chords, transposition, SQLite DB, and scraper helpers."""

from __future__ import annotations

from pathlib import Path

from zpevnik.core.songbook_chords import (
    auto_convert_to_chordpro,
    estimate_key,
    render_chordpro_to_html,
    render_chordpro_to_plain,
    transpose_chord,
    transpose_chordpro,
)
from zpevnik.core.songbook_db import SongBookDB


def test_transposition_all_12_semitones_and_slash_chords() -> None:
    # Slash chord G/H +2 semitones -> A/C#
    assert transpose_chord("G/H", 2, target_notation="cz") == "A/C#"
    assert transpose_chord("G/H", 2, target_notation="intl") == "A/C#"

    # Czech vs International notation conversion
    assert transpose_chord("Ami7", 0, target_notation="intl") == "Am7"
    assert transpose_chord("Am7", 0, target_notation="cz") == "Ami7"
    assert transpose_chord("Bm", 0, target_notation="cz", source_is_czech=False) == "Hmi"
    assert transpose_chord("Hmi", 0, target_notation="intl", source_is_czech=True) == "Bm"

    # Full octave wrap-around returns identical chord
    assert transpose_chord("F#m7", 12, target_notation="intl") == "F#m7"
    assert transpose_chord("Dmaj7", -12, target_notation="cz") == "Dmaj7"

    # ChordPro transposition preserves section headers
    cp = "[Refrén]\n[C]Když se [Ami]ráno [G/H]probudím"
    t = transpose_chordpro(cp, 2, target_notation="cz")
    assert "[Refrén]" in t
    assert "[D]Když se [Hmi]ráno [A/C#]probudím" in t


def test_auto_detect_chords_above_lyrics_and_ug_tags() -> None:
    raw = (
        "C        Ami       F       G\n"
        "Když se ráno probudím a venku svítí\n"
    )
    cp = auto_convert_to_chordpro(raw)
    assert "[C]" in cp and "[Ami]" in cp and "[F]" in cp and "[G]" in cp
    assert estimate_key(cp, "cz") == "C"

    ug_raw = "[Intro]\n[ch]F#m7[/ch]   [ch]A[/ch]   [ch]Esus4[/ch]\nToday is gonna be the day"
    ug_cp = auto_convert_to_chordpro(ug_raw)
    assert "[Intro]" in ug_cp
    assert "[F#m7]" in ug_cp and "[Esus4]" in ug_cp

    html_out = render_chordpro_to_html(cp, transpose_offset=2, notation="cz", font_size=15)
    assert "#38BDF8" in html_out
    plain_out = render_chordpro_to_plain(cp, transpose_offset=2, notation="cz")
    assert "D" in plain_out and "Hmi" in plain_out


def test_songbook_sqlite_db_crud_and_import(tmp_path: Path) -> None:
    db = SongBookDB(tmp_path / "songbook.db")
    song = db.add_song(
        title="Pohoda",
        artist="Kabát",
        content="[E]Když se [A]ráno [H]vzbudím",
        source="velkyzpevnik.cz",
    )
    assert song.id is not None
    assert song.key == "E"

    db.update_transpose(song.id, 3)
    loaded = db.get_song(song.id)
    assert loaded is not None and loaded.transpose_offset == 3

    # Import .cho file with ChordPro directives
    cho_file = tmp_path / "wonderwall.cho"
    cho_file.write_text(
        "{title: Wonderwall}\n{artist: Oasis}\n[F#m7]Today is [A]gonna be the day\n",
        encoding="utf-8",
    )
    imported = db.import_text_file(cho_file)
    assert imported.title == "Wonderwall"
    assert imported.artist == "Oasis"
    assert len(db.list_songs()) == 2

    db.delete_song(song.id)
    assert len(db.list_songs()) == 1


def test_guitar_chord_diagrams_and_hover_links() -> None:
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from zpevnik.core.chord_diagrams import (
        extract_unique_chords,
        get_guitar_voicing,
        render_chord_diagram_pixmap,
    )

    _app = QApplication.instance() or QApplication([])

    # Open & barre chords resolve to 6-string voicings
    for ch in ("C", "Ami", "G", "D", "F#m7", "C#m", "Bb", "G/H", "Esus4"):
        v = get_guitar_voicing(ch, notation="cz")
        assert v is not None and len(v) == 6
        pix = render_chord_diagram_pixmap(ch, notation="cz")
        assert not pix.isNull() and pix.width() == 112 and pix.height() == 132

    cp = "[C]První [Ami]sloka [F]a [G]zase [C]konec"
    assert extract_unique_chords(cp, transpose_offset=0, notation="cz") == ["C", "Ami", "F", "G"]
    assert extract_unique_chords(cp, transpose_offset=2, notation="cz") == ["D", "Hmi", "G", "A"]

    html_doc = render_chordpro_to_html(cp, transpose_offset=0, notation="cz")
    assert "href='chord:C'" in html_doc
    assert "href='chord:Ami'" in html_doc

    # Regression 1: line starting AND ending with chord brackets must NOT render as a section header (▸)
    tricky = "[B]I'm already w[G#m]ay too deep[F#]"
    tricky_html = render_chordpro_to_html(tricky, transpose_offset=0, notation="cz")
    assert "▸" not in tricky_html
    assert "I&#x27;m" in tricky_html or "I'm" in tricky_html

    # Regression 2: sharp chords (G#mi, F#) are URL-encoded so QUrl doesn't strip '#' as fragment
    assert "href='chord:G%23mi'" in tricky_html
    assert "href='chord:F%23'" in tricky_html
    from urllib.parse import unquote
    from PySide6.QtCore import QUrl

    u = QUrl("chord:G%23mi")
    assert unquote(u.path(QUrl.ComponentFormattingOption.FullyEncoded)) == "G#mi"


def test_songbook_custom_folders_db_and_ui(tmp_path: Path) -> None:
    import os
    import pytest

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from zpevnik.config import AppConfig
    from zpevnik.ui.pages.songbook_page import SongBookPage

    _app = QApplication.instance() or QApplication([])

    db = SongBookDB(tmp_path / "folders.db")
    s1 = db.add_song("Pohoda", "Kabát", "[C]Všechno je v pohodě")
    s2 = db.add_song("Wonderwall", "Oasis", "[Emi]Today is gonna be the day")
    s3 = db.add_song("Tři kříže", "Hop Trop", "[Dmi]Dávám sbohem")

    f_taborak = db.create_folder("Táborák")
    f_rock = db.create_folder("Rock")
    with pytest.raises(ValueError):
        db.create_folder("táborák")  # case-insensitive duplicate rejected

    db.set_song_folders(s1.id, [f_taborak.id, f_rock.id])
    db.add_song_to_folder(s2.id, f_rock.id)
    db.add_song_to_folder(s3.id, f_taborak.id)

    folders = {f.name: f.song_count for f in db.list_folders()}
    assert folders == {"Rock": 2, "Táborák": 2}
    assert db.get_song_folder_ids(s1.id) == {f_taborak.id, f_rock.id}

    # UI filtering by folder
    page = SongBookPage(AppConfig(), db=db)
    assert page.table.rowCount() == 3  # "Všechny" shows all 3 songs

    page._select_folder(f_rock.id)
    assert page.table.rowCount() == 2

    page._select_folder(f_taborak.id)
    assert page.table.rowCount() == 2

    # Open song detail & verify folder count button
    page.open_song(s1)
    assert page.btn_song_folders.text() == "Složky (2)"

    # Rename folder and delete folder without deleting songs
    renamed = db.rename_folder(f_rock.id, "Rockovky")
    assert renamed is not None and renamed.name == "Rockovky"

    db.delete_folder(f_rock.id)
    assert len(db.list_songs()) == 3  # songs remain safely in library
    assert db.get_song_folder_ids(s2.id) == set()


def test_songbook_smooth_autoscroll(tmp_path: Path) -> None:
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from zpevnik.config import AppConfig
    from zpevnik.ui.pages.songbook_page import SongBookPage

    _app = QApplication.instance() or QApplication([])

    db = SongBookDB(tmp_path / "scroll.db")
    long_text = "\n".join(f"[C]Řádek {i} textu písničky pro test plynulého posunu" for i in range(80))
    song = db.add_song("Dlouhá píseň", "Test", long_text)

    page = SongBookPage(AppConfig(), db=db)
    page.resize(900, 600)
    page.open_song(song)

    assert page._autoscroll_timer.timerType() == Qt.TimerType.PreciseTimer
    assert page._autoscroll_timer.interval() <= 16

    # Monotonic speed curve from gentle (~8 px/s) to fast (~121 px/s)
    speeds = [SongBookPage.autoscroll_px_per_sec(s) for s in range(1, 21)]
    assert speeds[0] >= 7.0 and speeds[-1] >= 110.0
    assert all(speeds[i] < speeds[i + 1] for i in range(len(speeds) - 1))

    # Verify pixel-level progression on tick
    page.speed_slider.setValue(10)
    page._start_autoscroll_now()
    page._autoscroll_ramp_elapsed = 1.0  # past ease-in
    # Simulate 25ms frame delta
    page._autoscroll_pos = 10.0
    page._autoscroll_last_bar_val = 10
    bar = page.song_viewer.verticalScrollBar()
    if bar.maximum() > 20:
        bar.setValue(10)
        page._on_autoscroll_tick()
        assert bar.value() >= 10
    page._stop_autoscroll()


def test_songbook_print_pdf_and_sidebar_icons(tmp_path: Path) -> None:
    import os
    import re

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from zpevnik.core.songbook_pdf import build_song_print_html, export_song_to_pdf
    from zpevnik.ui.main_window import load_menu_icon

    _app = QApplication.instance() or QApplication([])

    db = SongBookDB(tmp_path / "pdf.db")
    song = db.add_song(
        "Pohoda",
        "Kabát",
        "[Refrén]\n[C]Všechno je v [G]pohodě a [Ami]hraje se [F]dál",
        key="C",
        transpose_offset=2,
    )

    html_doc = build_song_print_html(song, notation="cz", columns=1)
    assert "Pohoda" in html_doc
    assert "Kabát" in html_doc
    assert "Akordy:" in html_doc
    assert "▸ Refrén" in html_doc

    pdf_out = export_song_to_pdf(song, tmp_path / "Kabát - Pohoda.pdf", notation="cz")
    assert pdf_out.is_file()
    pdf_bytes = pdf_out.read_bytes()
    assert pdf_bytes[:5] == b"%PDF-"
    assert len(re.findall(rb"/Type\s*/Page\b(?!s)", pdf_bytes)) == 1  # Guaranteed 1 single A4 page

    # Long 8-verse song must ALSO fit cleanly onto 1 single A4 page (via 2-column auto-fit)
    verses = []
    for v in range(1, 9):
        verses.append(
            f"[Sloka {v}]\n"
            f"[C]První řádek sloky číslo {v} s [G]akordy nahoře\n"
            f"[Ami]Druhý řádek sloky číslo {v} [F]zpíváme dál\n"
            f"[C]Třetí řádek dlouhé písničky [G]do tábora\n"
            f"[F]Čtvrtý řádek končí vždycky [G]v pohodě [C]dál"
        )
    long_song = db.add_song("Dlouhá táborová", "Test Band", "\n\n".join(verses), key="C")
    long_pdf = export_song_to_pdf(long_song, tmp_path / "long.pdf", notation="cz")
    assert long_pdf.is_file()
    long_bytes = long_pdf.read_bytes()
    assert long_bytes[:5] == b"%PDF-"
    assert len(re.findall(rb"/Type\s*/Page\b(?!s)", long_bytes)) == 1  # Strictly 1 single A4 page!

    # Verify all 5 custom sidebar icons load cleanly
    for key in ("songbook", "library", "settings", "output", "update"):
        ico = load_menu_icon(key)
        assert ico is not None and not ico.isNull(), f"Missing or invalid sidebar icon: {key}"


def test_scraper_preserves_inline_chord_alignment() -> None:
    from bs4 import BeautifulSoup
    from zpevnik.core.songbook_scraper import _extract_song_element_text

    # Exact Velký zpěvník <pre class="format"> structure with inline <span> chord tags
    sample_html = (
        '<pre class="format">'
        '  <span class="chord">F</span>\n'
        'ON: Všichni už jsou v gala, tak jak dlouho jsi spala,\n'
        '                     <span class="chord">C7</span>     <span class="chord">F</span>\n'
        '    ty vůbec neznáš přesný čas.\n'
        '</pre>'
    )
    soup = BeautifulSoup(sample_html, "html.parser")
    raw = _extract_song_element_text(soup.find("pre"))
    chordpro = auto_convert_to_chordpro(raw)

    # C7 and F must be merged inline onto the lyric line, NOT dumped on separate lines at column 0!
    lines = [ln for ln in chordpro.splitlines() if ln.strip()]
    assert len(lines) == 2
    assert "[F]" in lines[0] and "Všichni už jsou" in lines[0]
    assert "[C7]" in lines[1] and "[F]" in lines[1] and "ty vůbec neznáš" in lines[1]
    assert lines[1].index("[C7]") > 10  # Positioned over "přesný", not column 0

    # Also verify inline <sup>Chord</sup> tags (used on some Czech songbooks) convert cleanly
    sup_html = "<div>Tady je <sup>Ami</sup>text a <sup>G</sup>konec<br>Další <sup>C</sup>řádek</div>"
    sup_soup = BeautifulSoup(sup_html, "html.parser")
    sup_raw = _extract_song_element_text(sup_soup.find("div"))
    assert "[Ami]text" in sup_raw and "[G]konec" in sup_raw and "\nDalší [C]řádek" in sup_raw

    # Verify akordy.kytary.cz smartchordsheet parser extracts syllable-exact ChordPro
    from zpevnik.core.songbook_scraper import _extract_akordy_kytary_sheet

    kytary_html = (
        '<div id="snippet--sheetContent">'
        '<div class="scs-section" data-type="verse">'
        '<div><span class="scs-chord"><span class="scs-chord-label"><span class="scs-chk">G#</span><span class="scs-chv">m</span></span></span>Jenom se '
        '<span class="scs-chord"><span class="scs-chord-label"><span class="scs-chk">C#</span><span class="scs-chv">m</span></span></span>ptej<br/></div>'
        '</div>'
        '<div class="scs-section" data-type="chorus">'
        '<div><span class="scs-chord"><span class="scs-chord-label"><span class="scs-chk">E</span></span></span>Refrén text<br/></div>'
        '</div></div>'
    )
    kytary_cp = _extract_akordy_kytary_sheet(BeautifulSoup(kytary_html, "html.parser"))
    assert "[Sloka 1]" in kytary_cp
    assert "[Refrén]" in kytary_cp
    assert "[G#m]Jenom se [C#m]ptej" in kytary_cp

    # Verify Czech typography binds single-letter prepositions/conjunctions and keeps word spaces breakable
    from zpevnik.core.songbook_pdf import format_czech_typography_html

    typo = format_czech_typography_html("Jdu k vodě a v lese s kamarádem")
    assert "k&nbsp;vodě" in typo
    assert "a&nbsp;v&nbsp;lese" in typo
    assert "s&nbsp;kamarádem" in typo
    assert "Jdu k&nbsp;vodě" in typo  # normal space before 'k' stays breakable


def test_song_list_mouse_wheel_scrolling_with_global_filter(tmp_path):
    """Ensure NoWheelChangeFilter does not block mouse wheel scrolling on the song library table."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    from zpevnik.config import AppConfig
    from zpevnik.core.songbook_db import SongBookDB, SongRecord
    from zpevnik.ui.pages.songbook_page import SongBookPage
    from zpevnik.ui.widgets import NoWheelChangeFilter

    app = QApplication.instance() or QApplication([])
    wheel_filter = NoWheelChangeFilter(app)
    app.installEventFilter(wheel_filter)

    try:
        db = SongBookDB(tmp_path / "scroll_songs.db")
        for i in range(40):
            db.add_song(f"Píseň {i:02d}", "Test", "[C]Text")

        cfg = AppConfig(output_dir=str(tmp_path))
        page = SongBookPage(cfg, db=db)
        page.resize(900, 480)
        page.show()
        app.processEvents()

        bar = page.table.verticalScrollBar()
        assert bar.maximum() > 0
        assert bar.value() == 0

        wheel_evt = QWheelEvent(
            QPointF(100, 100),
            QPointF(100, 100),
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(page.table.viewport(), wheel_evt)
        app.processEvents()

        assert bar.value() > 0, "Mouse wheel scrolling on SongBookPage.table must move the vertical scrollbar"
        assert not hasattr(page, "btn_import"), "Top-right Import button should be removed"
        page.close()
    finally:
        app.removeEventFilter(wheel_filter)




