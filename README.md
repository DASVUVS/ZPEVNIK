# 🎸 Zpěvník

Desktopová aplikace pro Windows (Python + PySide6) — kompletní offline a online **Zpěvník** s akordy, transpozicí, kytarovými diagramy, tiskem do A4 PDF, **Knihovnou výstupů**, **Nastavením** a **aktualizací na jedno kliknutí**.

## ✨ Funkce

### 1. 🎸 Zpěvník
- **Vyhledávání online** přes více zdrojů (Velký zpěvník, Akordy.kytary.cz, Písničky-akordy, Supermusic, Ultimate Guitar) + rychlé tlačítko na YouTube
- **Offline SQLite databáze** s vlastními složkami a importem `.txt` / `.cho` / `.chordpro` souborů
- **Okamžitá transpozice** (půltóny ±12) a přepínání mezi českým (`H / Hmi / Ami`) a mezinárodním (`B / Bm / Am`) značením
- **Interaktivní kytarové diagramy akordů** při najetí myší + přehled všech akordů v písničce
- **Automatický posuv (Auto-Scroll)** s nastavitelnou rychlostí a velikostí písma
- **Export na 1 stránku A4 PDF** (automatický 1–2 sloupcový layout s českou typografií) a export do TXT

### 2. 🗂️ Knihovna & 📁 Výstupy
- Přehledný tmavý správce všech exportovaných PDF a TXT souborů (zobrazení Miniatury / Seznam, filtrování, řazení, vyhledávání, náhledy a rychlé mazání)
- Tlačítko **Otevřít výstupy** v levém menu otevře výstupní složku přímo v Průzkumníku Windows

### 3. 🔄 Aktualizace na 1 kliknutí & ⚙️ Nastavení
- Tlačítko **Aktualizace** v levém spodním menu automaticky hlídá novou verzi v GitHub Releases (`latest`)
- Podporuje bleskové ~100 KB hot-patch aktualizace i kompletní aktualizaci `Zpevnik.exe` s automatickým restartem
- V **Nastavení** lze změnit výstupní složku, zapnout/vypnout automatickou kontrolu aktualizací a případně vložit GitHub Token

---

## 🚀 Jak aplikaci používat na Windows (bez Pythonu a bez Gitu)

1. Otevřete sekci **Releases** v tomto repozitáři a stáhněte si **`Zpevnik.exe`** z vydání **Zpěvník (Latest)**.
2. Dvakrát klikněte na **`Zpevnik.exe`**.
3. Kdykoli vyjde nová verze ve větvi `main`, GitHub Actions automaticky vydá aktualizaci a v aplikaci stačí kliknout na **🔄 Aktualizace**.

### Pro vývojáře (spuštění ze zdrojového kódu)
Spusťte `start.bat` (automaticky vytvoří `.venv` a nainstaluje `requirements.txt`).