# 🎸 Zpěvník

Desktopová aplikace pro Windows (Python + PySide6) i offline **mobilní/tabletová PWA aplikace** (Android & iOS) — kompletní **Zpěvník** s akordy, transpozicí, kytarovými diagramy, tiskem do A4 PDF, **Knihovnou výstupů**, **Nastavením**, **aktualizací na jedno kliknutí** a **přenosem mezi zařízeními**.

## 📱 Mobilní & tabletová aplikace (Android + iPhone/iPad bez obchodů)

Otevřete v prohlížeči na mobilu nebo tabletu:
**https://dasvuvs.github.io/ZPEVNIK/**

- **Android (Chrome / Edge):** Menu (⋮) → *Přidat na plochu* / *Nainstalovat aplikaci*
- **iPhone / iPad (Safari):** Tlačítko *Sdílet* → *Přidat na plochu*
- Po přidání na plochu běží **100% offline** bez internetu (Service Worker + lokální úložiště).

## 🔄 Přenos zpěvníku mezi PC, mobilem a tabletem

V desktopové aplikaci klikněte na **🔄 Přenos / Mobil**, v mobilní PWA otevřete záložku **🔄 Přenos**. Na výběr jsou dva styly:

1. **📡 Dočasný 6místný kód přes internet** (funguje i mimo stejnou Wi-Fi) — na jednom zařízení kliknete *Odeslat zpěvník a vytvořit kód*, zobrazí se 6místný kód (např. `482 915`, platnost 1 hodina, data jsou end-to-end šifrovaná), který opíšete na druhém zařízení.
2. **💾 Soubor JSON** — offline export a import celého zpěvníku včetně složek a uložených transpozic (režim *Sloučit* nebo *Nahradit vše*).

---

## ✨ Funkce desktopové aplikace

- **🎸 Zpěvník** — online vyhledávání (Velký zpěvník, Akordy.kytary.cz, Písničky-akordy, Supermusic, Ultimate Guitar), offline SQLite databáze se složkami, transpozice ±12, CZ/INTL značení, kytarové diagramy, Auto-Scroll a 1stránkový A4 PDF tisk.
- **🗂️ Knihovna & 📁 Výstupy** — přehled exportovaných PDF/TXT souborů a rychlé otevření výstupní složky.
- **🔄 Aktualizace & ⚙️ Nastavení** — bleskové hot-patch aktualizace i automatický build `Zpevnik.exe` v GitHub Releases (`latest`).

### 🚀 Spuštění na Windows
Stáhněte **`Zpevnik.exe`** ze sekce **Releases** (*Zpěvník (Latest)*), nebo pro vývojáře spusťte `start.bat`.