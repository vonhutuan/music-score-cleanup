# Music Score Cleanup

An Antigravity / Agent skill and Python + Verovio engraving toolkit for turning messy or faded scanned sheet music PDFs into **clean, editable MusicXML 4.0 scores** and **publication-quality engraved A4 PDFs**.

---

## Install as an Agent Skill

Install directly from GitHub:

```bash
npx skills add vonhutuan/music-score-cleanup
```

Or copy the skill folder into your global agent skills directory:

```bash
cp -R .agents/skills/music-score-cleanup ~/.agents/skills/music-score-cleanup
```

---

## Repository Layout

| Path | Purpose |
| :--- | :--- |
| [`.agents/skills/music-score-cleanup/SKILL.md`](.agents/skills/music-score-cleanup/SKILL.md) | Main skill runbook covering the 5-stage transcription & engraving workflow |
| [`.agents/skills/music-score-cleanup/scripts/extract_scan_strips.py`](.agents/skills/music-score-cleanup/scripts/extract_scan_strips.py) | Extracts full-resolution raster PDF pages into autocontrasted horizontal strips & zoom crops |
| [`.agents/skills/music-score-cleanup/scripts/combine_parts.py`](.agents/skills/music-score-cleanup/scripts/combine_parts.py) | Validates alignment and merges 2+ single-part MusicXML 4.0 files into a full score |
| [`.agents/skills/music-score-cleanup/scripts/render_booklet.py`](.agents/skills/music-score-cleanup/scripts/render_booklet.py) | Engraves MusicXML files via Verovio + headless Chrome into A4 PDF booklets and 2× PNG previews |
| [`.agents/skills/music-score-cleanup/references/musicxml-guide.md`](.agents/skills/music-score-cleanup/references/musicxml-guide.md) | MusicXML 4.0 rules (`<divisions>`, beat validation, grace notes, hidden `voice 2` spacers, repeats) |
| [`.agents/skills/music-score-cleanup/references/engraving-presets.md`](.agents/skills/music-score-cleanup/references/engraving-presets.md) | Phrasing-adapted bar densities, calibrated Verovio presets, and troubleshooting table |
| [`examples/carulli-op32/`](examples/carulli-op32/) | Worked example: Carulli *Trois Walzes, Op. 32* (Guitar part, Piano part, and 19-page Duet Full Score) |

---

## Quick Start

### 1. Prerequisites

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install verovio pypdf pillow
```

Requires **Google Chrome** or Chromium (default macOS path `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`, or pass `--chrome-bin`).

### 2. Extract High-Resolution Scan Strips

```bash
python3 .agents/skills/music-score-cleanup/scripts/extract_scan_strips.py /path/to/scan.pdf \
  --pages 3 4 5 6 \
  --out-dir /tmp/scan_strips \
  --bands 4
```

### 3. Merge Synchronized Solo Parts (Optional)

```bash
python3 .agents/skills/music-score-cleanup/scripts/combine_parts.py \
  --parts "Guitare|Guit.|examples/carulli-op32/Carulli_Op32_Waltz1_G_Major.musicxml" \
          "Piano|Pno.|examples/carulli-op32/Carulli_Op32_Piano_Waltz1_G_Major.musicxml" \
  --title "1er Walze" \
  --subtitle "Trois Walzes, Op. 32" \
  --composer "Ferdinando Carulli" \
  --bars-per-system 4 \
  --systems-per-page 4 \
  --out /tmp/duet_waltz1.musicxml
```

### 4. Render an Engraved A4 PDF Booklet

Re-render the Carulli Op. 32 Duet Full Score example:

```bash
python3 .agents/skills/music-score-cleanup/scripts/render_booklet.py \
  --config examples/carulli-op32/carulli_op32_duet_booklet.json \
  --previews-dir /tmp/duet_previews
```

---

## Worked Example: Carulli Op. 32 (`examples/carulli-op32/`)

Transcribed from 19th-century engraved parts (Carli, Paris — Hudleston Collection, Royal Irish Academy of Music, Plate 363):

- **Solo Guitar**: [`Carulli_Op32_Trois_Walzes_Guitare.pdf`](examples/carulli-op32/Carulli_Op32_Trois_Walzes_Guitare.pdf) — phrasing-adapted density (4 bars dense / 8 bars sparse), hidden solo-part left-margin labels ([`carulli_op32_booklet.json`](examples/carulli-op32/carulli_op32_booklet.json)).
- **Solo Piano**: [`Carulli_Op32_Trois_Walzes_Piano.pdf`](examples/carulli-op32/Carulli_Op32_Trois_Walzes_Piano.pdf) — grand staff with hidden solo-part labels ([`carulli_op32_piano_booklet.json`](examples/carulli-op32/carulli_op32_piano_booklet.json)).
- **Combined Duet Full Score**: [`Carulli_Op32_Trois_Walzes_Duet_Full_Score.pdf`](examples/carulli-op32/Carulli_Op32_Trois_Walzes_Duet_Full_Score.pdf) — 19-page synchronized 3-staff score (`Guitare` + `Piano`) with balanced vertical justification and full-width closing systems ([`carulli_op32_duet_booklet.json`](examples/carulli-op32/carulli_op32_duet_booklet.json)).
