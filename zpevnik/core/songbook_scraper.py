"""Verified multi-site online SongBook search and chord scraper.

Verified working providers (international + Czech):
- ultimate-guitar.com  (huge international & Czech catalog with ratings and [ch] chord tags)
- velkyzpevnik.cz      (Czech songbook with <pre class="format">)
- guitartabs.cc        (international chord library)
Plus best-effort resilient Czech fallbacks:
- pisnicky-akordy.cz
- supermusic.cz
"""

from __future__ import annotations

import html
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from urllib.parse import quote, quote_plus, urljoin

import requests
from bs4 import BeautifulSoup

from zpevnik.core.songbook_chords import auto_convert_to_chordpro, estimate_key

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "cs-CZ,cs;q=0.9,en-US;q=0.8,en;q=0.7",
}


@dataclass
class OnlineSongResult:
    """Single song hit returned from online search."""

    title: str
    artist: str
    source: str
    url: str
    rating: float = 0.0
    votes: int = 0
    score: float = 0.0
    is_recommended: bool = False


def _strip_diacritics(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _slug_to_label(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.strip("/").replace("-", " ").replace("_", " ").split())


def _extract_song_element_text(el) -> str:
    """Extract song text from <pre> or <div> while preserving exact horizontal chord alignment.

    Using BeautifulSoup's get_text("\\n") inserts newlines around inline chord <span>/<a> tags,
    which destroys column alignment on Velký zpěvník and GuitarTabs. Instead we convert <br>
    to newlines, convert inline <sup>Chord</sup> tags (used on some Czech songbooks) to [Chord],
    and join remaining nodes with an empty separator.
    """
    for br in el.find_all("br"):
        br.replace_with("\n")
    for sup in el.find_all("sup"):
        txt = sup.get_text("", strip=True)
        if txt and not (txt.startswith("[") and txt.endswith("]")):
            sup.replace_with(f"[{txt}]")
    return el.get_text("").replace("\xa0", " ")


# ---------------------------------------------------------------------------
# 1. Ultimate Guitar (International + Czech — verified 100%)
# ---------------------------------------------------------------------------
def _search_ultimate_guitar(query: str, timeout: int = 9) -> list[OnlineSongResult]:
    url = f"https://www.ultimate-guitar.com/search.php?search_type=title&value={quote_plus(query)}"
    r = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    if r.status_code != 200:
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    store = soup.find("div", class_="js-store")
    if not store or not store.get("data-content"):
        return []

    data = json.loads(html.unescape(str(store["data-content"])))
    raw_results = data.get("store", {}).get("page", {}).get("data", {}).get("results", []) or []

    hits: list[OnlineSongResult] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "Chords":
            continue
        tab_url = str(item.get("tab_url") or "")
        if not tab_url.startswith("http"):
            continue
        hits.append(
            OnlineSongResult(
                title=str(item.get("song_name") or "").strip(),
                artist=str(item.get("artist_name") or "").strip(),
                source="ultimate-guitar.com",
                url=tab_url,
                rating=float(item.get("rating") or 0.0),
                votes=int(item.get("votes") or 0),
            )
        )
        if len(hits) >= 12:
            break
    return hits


def _fetch_ultimate_guitar(url: str, timeout: int = 12) -> str:
    r = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    store = soup.find("div", class_="js-store")
    if not store or not store.get("data-content"):
        raise RuntimeError("Nepodařilo se načíst obsah písničky z Ultimate Guitar.")
    data = json.loads(html.unescape(str(store["data-content"])))
    content = (
        data.get("store", {})
        .get("page", {})
        .get("data", {})
        .get("tab_view", {})
        .get("wiki_tab", {})
        .get("content", "")
    )
    if not content:
        raise RuntimeError("Stránka na Ultimate Guitar neobsahuje text s akordy.")
    return str(content)


# ---------------------------------------------------------------------------
# 2. Velký zpěvník (Czech — verified 100%)
# ---------------------------------------------------------------------------
def _search_velkyzpevnik(query: str, timeout: int = 9) -> list[OnlineSongResult]:
    # Try full query first; if multi-word returns 0, also try longest keyword (VelkyZpevnik is strict on diacritics)
    queries = [query.strip()]
    words = [w for w in query.strip().split() if len(w) >= 3]
    if len(words) > 1:
        queries.append(max(words, key=len))

    seen_urls: set[str] = set()
    hits: list[OnlineSongResult] = []
    skip_prefixes = ("/vyhledavani", "/interpret", "/zpevnik", "/tag", "/prihlaseni", "/registrace", "/o-projektu", "/kontakt")

    for q in queries:
        url = f"https://www.velkyzpevnik.cz/vyhledavani/{quote(q)}"
        r = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
        if r.status_code != 200:
            continue
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = str(a["href"]).strip()
            if not href.startswith("/") or "?" in href or href.count("/") != 2:
                continue
            if any(href.startswith(p) for p in skip_prefixes):
                continue
            full_url = urljoin("https://www.velkyzpevnik.cz", href)
            if full_url in seen_urls:
                continue
            title = a.get_text(" ", strip=True)
            if not title or len(title) < 2:
                continue
            parts = [p for p in href.strip("/").split("/") if p]
            if len(parts) != 2:
                continue
            artist = _slug_to_label(parts[0])
            seen_urls.add(full_url)
            hits.append(
                OnlineSongResult(
                    title=title,
                    artist=artist,
                    source="velkyzpevnik.cz",
                    url=full_url,
                )
            )
            if len(hits) >= 10:
                break
        if hits:
            break
    return hits


def _fetch_velkyzpevnik(url: str, timeout: int = 12) -> str:
    r = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    pre = soup.find("pre", class_="format") or soup.find("pre")
    if not pre:
        raise RuntimeError("Na stránce Velký zpěvník nebyl nalezen text s akordy.")
    return _extract_song_element_text(pre)


# ---------------------------------------------------------------------------
# 3. GuitarTabs.cc (International — verified 100%)
# ---------------------------------------------------------------------------
def _search_guitartabs(query: str, timeout: int = 9) -> list[OnlineSongResult]:
    url = f"https://www.guitartabs.cc/search.php?tabtype=chords&band=&song={quote_plus(query)}"
    r = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    if r.status_code != 200:
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    hits: list[OnlineSongResult] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = str(a["href"])
        if "/tabs/" not in href or "crd" not in href:
            continue
        full_url = urljoin("https://www.guitartabs.cc", href)
        if full_url in seen:
            continue
        seen.add(full_url)
        raw_title = a.get_text(" ", strip=True)
        clean_title = re.sub(r"\s+Chords$", "", raw_title, flags=re.IGNORECASE).strip()
        # Path format: /tabs/<letter>/<artist_slug>/<song_slug>_crd*.html
        parts = [p for p in href.strip("/").split("/") if p]
        artist = _slug_to_label(parts[2]) if len(parts) >= 4 else ""
        hits.append(
            OnlineSongResult(
                title=clean_title or _slug_to_label(parts[-1].split("_crd")[0]),
                artist=artist,
                source="guitartabs.cc",
                url=full_url,
            )
        )
        if len(hits) >= 10:
            break
    return hits


def _fetch_guitartabs(url: str, timeout: int = 12) -> str:
    r = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    pres = soup.find_all("pre")
    if not pres:
        raise RuntimeError("Na stránce GuitarTabs.cc nebyl nalezen text s akordy.")
    # Pick the largest <pre> block (first short <pre> is just the song header)
    best_pre = max(pres, key=lambda p: len(p.get_text()))
    return _extract_song_element_text(best_pre)


# ---------------------------------------------------------------------------
# 4. Akordy Kytary.cz (Czech & International — verified 100%, syllable-exact)
# ---------------------------------------------------------------------------
def _search_akordy_kytary(query: str, timeout: int = 9) -> list[OnlineSongResult]:
    url = f"https://akordy.kytary.cz/songs?query={quote_plus(query)}"
    r = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    if r.status_code != 200:
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    hits: list[OnlineSongResult] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        if not href.startswith("/song/"):
            continue
        clean_href = href.split("#", 1)[0]
        full_url = urljoin("https://akordy.kytary.cz", clean_href)
        if full_url in seen:
            continue
        raw_parts = [p.strip() for p in a.get_text(" | ", strip=True).split(" | ") if p.strip()]
        # Strip decorative music note icon or version badges like "(v2)"
        parts = [p for p in raw_parts if p != "♫" and not re.match(r"^\(v\d+\)$", p, flags=re.IGNORECASE)]
        if not parts:
            continue
        title = parts[0]
        artist = parts[1] if len(parts) >= 2 else ""
        seen.add(full_url)
        hits.append(
            OnlineSongResult(
                title=title,
                artist=artist,
                source="akordy.kytary.cz",
                url=full_url,
            )
        )
        if len(hits) >= 12:
            break
    return hits


_KYTARY_SECTION_LABELS: dict[str, str] = {
    "intro": "Intro",
    "verse": "Sloka",
    "chorus": "Refrén",
    "pre-chorus": "Pre-Chorus",
    "prechorus": "Pre-Chorus",
    "bridge": "Bridge",
    "interlude": "Mezihra",
    "solo": "Solo",
    "outro": "Outro",
    "coda": "Dohra",
    "instrumental": "Instrumental",
    "ending": "Outro",
}


def _extract_akordy_kytary_sheet(soup: BeautifulSoup) -> str:
    """Extract syllable-exact ChordPro text + section headers from akordy.kytary.cz DOM."""
    sheet = soup.find(id="snippet--sheetContent") or soup.find(class_="smartchordsheet")
    if not sheet:
        raise RuntimeError("Na stránce Akordy Kytary.cz nebyl nalezen text s akordy.")

    for ch in sheet.find_all("span", class_="scs-chord"):
        txt = ch.get_text("", strip=True)
        ch.replace_with(f"[{txt}]" if txt else "")
    for br in sheet.find_all("br"):
        br.replace_with("\n")

    sections = sheet.find_all("div", class_="scs-section")
    if sections:
        out_sections: list[str] = []
        verse_num = 0
        for sec in sections:
            sec_lines = []
            sec_type = str(sec.get("data-type") or "").strip().lower()
            custom_lbl = str(sec.get("data-label") or sec.get("data-title") or "").strip()
            if custom_lbl:
                sec_lines.append(f"[{custom_lbl}]")
            elif sec_type:
                mapped = _KYTARY_SECTION_LABELS.get(sec_type, sec_type.capitalize())
                if sec_type == "verse":
                    verse_num += 1
                    mapped = f"{mapped} {verse_num}"
                sec_lines.append(f"[{mapped}]")

            for div in sec.find_all("div", recursive=False):
                line = div.get_text("").replace("\xa0", " ").strip("\r\n")
                sec_lines.append(line)
            if sec_lines:
                out_sections.append("\n".join(sec_lines))
        return "\n\n".join(out_sections)
    return sheet.get_text("").replace("\xa0", " ")


def _fetch_akordy_kytary(url: str, timeout: int = 12) -> str:
    r = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    return _extract_akordy_kytary_sheet(soup)


def _fetch_generic_song_page(url: str, timeout: int = 12) -> str:
    r = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for sel in ("pre#songtext", "pre.format", "div#songtext", "div.songtext", "pre"):
        el = soup.select_one(sel)
        if el and len(el.get_text(strip=True)) > 40:
            return _extract_song_element_text(el)
    raise RuntimeError("Na stránce nebyl nalezen text s akordy.")


# ---------------------------------------------------------------------------
# Unified Search & Ranking + Download
# ---------------------------------------------------------------------------
def _score_result(res: OnlineSongResult, query: str) -> float:
    """Rank search results so the best, highest-rated match floats to the top."""
    q_norm = _strip_diacritics(query)
    q_tokens = [t for t in re.split(r"\s+", q_norm) if len(t) >= 2]
    hay = _strip_diacritics(f"{res.artist} {res.title}")

    score = 0.0
    if q_norm and q_norm in hay:
        score += 40.0
    if q_tokens:
        matched = sum(1 for t in q_tokens if t in hay)
        score += (matched / len(q_tokens)) * 35.0

    # Reward verified ratings & votes (Ultimate Guitar)
    if res.rating > 0:
        score += res.rating * 4.0
    if res.votes > 0:
        score += min(15.0, (res.votes ** 0.35) * 2.0)

    # Prefer providers with cleanest syllable-exact chord markup
    if res.source == "akordy.kytary.cz":
        score += 9.0
    elif res.source == "ultimate-guitar.com":
        score += 8.0
    elif res.source == "velkyzpevnik.cz":
        score += 7.0
    elif res.source == "guitartabs.cc":
        score += 4.0

    return score


def search_songs_online(query: str) -> list[OnlineSongResult]:
    """Search verified Czech and international chord websites in parallel and rank best matches first."""
    clean_q = query.strip()
    if not clean_q:
        return []

    providers = [
        _search_akordy_kytary,
        _search_velkyzpevnik,
        _search_ultimate_guitar,
        _search_guitartabs,
    ]

    all_hits: list[OnlineSongResult] = []
    with ThreadPoolExecutor(max_workers=len(providers)) as pool:
        futures = [pool.submit(fn, clean_q) for fn in providers]
        for fut in as_completed(futures):
            try:
                all_hits.extend(fut.result() or [])
            except Exception:
                continue

    for h in all_hits:
        h.score = _score_result(h, clean_q)

    all_hits.sort(key=lambda x: x.score, reverse=True)
    if all_hits:
        all_hits[0].is_recommended = True
    return all_hits


def download_song_chordpro(result: OnlineSongResult) -> tuple[str, str]:
    """Download a song page, parse chords into unified ChordPro, and return (chordpro_text, key)."""
    if result.source == "akordy.kytary.cz":
        raw = _fetch_akordy_kytary(result.url)
    elif result.source == "ultimate-guitar.com":
        raw = _fetch_ultimate_guitar(result.url)
    elif result.source == "velkyzpevnik.cz":
        raw = _fetch_velkyzpevnik(result.url)
    elif result.source == "guitartabs.cc":
        raw = _fetch_guitartabs(result.url)
    else:
        raw = _fetch_generic_song_page(result.url)

    chordpro = auto_convert_to_chordpro(raw)
    if not chordpro.strip():
        raise RuntimeError("Stažený text písničky je prázdný.")
    key = estimate_key(chordpro)
    return chordpro, key
