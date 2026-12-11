---
name: music-score-cleanup
description: >-
  Transcribes scanned or faded sheet music PDFs into clean, editable MusicXML 4.0
  scores and engraves publication-grade A4 PDFs with Verovio and headless Chrome.
  Use when a user uploads a scanned score to clean up or typeset, asks for
  phrasing-adapted bar/system density, wants multiple single-instrument parts
  merged into a synchronized full score, or needs Verovio vertical/horizontal
  page layout fixes.
---

# Music Score Cleanup

Turn ugly or faded sheet music scans into **editable MusicXML 4.0** files (compatible with MuseScore, Dorico, Finale, Sibelius, and Guitar Pro) and **typeset A4 PDF booklets**.

## Prerequisites

- **Python 3.10+** with `verovio`, `pypdf`, and `pillow`:
  ```bash
  pip install verovio pypdf pillow
  ```
- **Google Chrome** or Chromium (`/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`, or pass `--chrome-bin`).

## Workflow

### Stage 1 — High-Resolution Strip & Zoom Extraction

Full-page PDF thumbnails hide ledger lines, small accidentals, and slashed grace notes. Extract raw embedded scan pages as autocontrasted overlapping horizontal strips using [extract_scan_strips.py](./scripts/extract_scan_strips.py):

```bash
python3 ./scripts/extract_scan_strips.py /path/to/scan.pdf \
  --pages 3 4 5 6 \
  --out-dir /tmp/scan_strips \
  --bands 4
```

- Inspect every `p{page}_s{band}.png` strip visually before transcribing.
- For dense chords, small accidentals, or fingerings, re-run with `--zoom PAGE X0 Y0 X1 Y1 NAME`.

### Stage 2 — Transcribe to Validated MusicXML 4.0

Build a deterministic Python generator (avoid manual hand-edited XML for multi-page pieces) that validates measure durations before emitting `.musicxml`. Follow the detailed conventions in [MusicXML 4.0 Guide](./references/musicxml-guide.md):

- Choose `<divisions>` cleanly (`4` for 16ths, `12` when mixing 16ths and triplets).
- Assert every measure's `<voice>1</voice>` and `<voice>2</voice>` duration sums match expected bar beats (accounting for pickups and split repeat bars).
- Hide left-margin `<part-name print-object="no">` on solo parts; keep them visible on multi-instrument full scores.
- Put bass lines in `<voice>2</voice>` with hidden `<note print-object="no"><rest/>` spacers split across `(8, 4, 2, 1)`.
- Omit `<duration>` completely on `<grace slash="yes"/>` notes and track per-measure accidental state explicitly.

### Stage 3 — Phrasing-Adapted Breaks & Multi-Part Merging

Adapt bar density to musical phrasing and encode `<print new-system="yes"/>` / `<print new-page="yes"/>` directly in the MusicXML (see [Engraving & Layout Presets](./references/engraving-presets.md) for solo vs ensemble densities).

When combining two or more synchronized solo parts (e.g., Guitar + Piano) into a full score, use [combine_parts.py](./scripts/combine_parts.py):

```bash
python3 ./scripts/combine_parts.py \
  --parts "Guitare|Guit.|guitar.musicxml" "Piano|Pno.|piano.musicxml" \
  --title "1er Walze" \
  --subtitle "Trois Walzes, Op. 32" \
  --composer "Ferdinando Carulli" \
  --bars-per-system 4 \
  --systems-per-page 4 \
  --out duet_full_score.musicxml
```

- `combine_parts.py` verifies identical measure counts, beat durations, and repeat/final barlines across all parts before writing MusicXML 4.0.
- Use `--system-starts` and `--page-starts` instead of `--bars-per-system` when phrasing requires custom break indices.

### Stage 4 — Engrave A4 PDF & 2× PNG Previews

Render one or more movements into an A4 PDF booklet (with optional cover page and 2× retina PNG previews for visual QA) using [render_booklet.py](./scripts/render_booklet.py):

```bash
python3 ./scripts/render_booklet.py \
  --config booklet.json \
  --previews-dir /tmp/previews
```

- Always validate layout first with `--skip-chrome` to verify system counts per page and zero Verovio warnings.
- For multi-staff scores or booklets with cramped headers, blank bottom margins, or compressed final systems, apply the calibrated presets (`--justify-vertically`, `--page-margin-top`, `--page-margin-bottom`, `--bottom-margin-header`, `--min-last-justification`) documented in [Engraving & Layout Presets](./references/engraving-presets.md).

### Stage 5 — Visual & Structural QA Checklist

Verify all checks before delivering the final score:

1. Every `.musicxml` parses with `xml.etree.ElementTree.parse` and passes beat-sum assertions.
2. `render_booklet.py --skip-chrome` reports zero `[Verovio log]` warnings/errors.
3. Every `page_*.png` preview is visually inspected:
   - Balanced title page border, margins, and attribution.
   - Appropriate part labels (hidden on solo parts, visible on full scores).
   - Generous header clearance, balanced vertical fill, and uncramped closing systems.
   - No clipped staves, colliding noteheads, stray `voice 2` rests, or text overlapping page numbers.
   - Repeat barlines, slurs, grace notes, dynamics, and accidentals match the scan.
4. Final PDF page count and byte size confirmed with `pypdf`.
