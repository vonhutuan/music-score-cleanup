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
- Because 1× system strips have only ~4 px per diatonic step (and faded or broken ledger lines can drift visually by ±1 step), generate 4× locally-calibrated pitch-labeled grids for dense chords, ledger-line passages, and ambiguous bars with [audit_pitch_grid.py](./scripts/audit_pitch_grid.py):
  ```bash
  python3 ./scripts/audit_pitch_grid.py grid /tmp/scan_strips/p1_s3.png \
    --fifths 2 --x-range 10 410 --scale 4 \
    --out /tmp/scan_grids/m6.png
  ```
  Pass `--x-range X0 X1` to calibrate the 5-line progression locally (canceling scan tilt), `--fifths INT` to label key-signature accidentals accurately, and `--ascii-box X0 Y0 X1 Y1` to dump a row-labeled pixel map for dense or ledger-line chords.
- **Never rely on full-system (3–5 bar) grids to verify ledger-line notes (≥2 ledger lines) or dense 3+ note chords** — scan tilt and compression hide ±1-step shifts. Always calibrate one bar at a time (`--x-range` scoped to that bar) and use `--ascii-box` whenever ledger lines are faint or stacked.
- If band overlap includes an adjacent system's staff at the top or bottom of a strip, narrow `--ty-frac` / `--by-frac` so the 5-line fitter locks onto the target system.
- For fingerings or tiny accidentals, also re-run `extract_scan_strips.py` with `--zoom PAGE X0 Y0 X1 Y1 NAME`.

### Stage 2 — Transcribe to Validated MusicXML 4.0

Build a deterministic Python generator (avoid manual hand-edited XML for multi-page pieces) that validates measure durations before emitting `.musicxml`. Follow the detailed conventions in [MusicXML 4.0 Guide](./references/musicxml-guide.md):

- Choose `<divisions>` cleanly (`4` for 16ths, `12` when mixing 16ths and triplets).
- Assert every measure's `<voice>1</voice>` and `<voice>2</voice>` duration sums match expected bar beats (accounting for pickups and split repeat bars).
- Hide left-margin `<part-name print-object="no">` on solo parts; keep them visible on multi-instrument full scores.
- Put bass lines in `<voice>2</voice>` with hidden `<note print-object="no"><rest/>` spacers split across `(8, 4, 2, 1)`.
- When adding `<voice>2</voice>` on a staff, Verovio defaults voice 1 to stems-up and voice 2 to stems-down. Explicitly set `<stem>` and `slur placement` whenever the scan uses non-default stem or slur directions.
- Omit `<duration>` completely on `<grace slash="yes"/>` notes and track per-measure accidental state explicitly.
- **Per-voice slur numbering (`1`–`6`)**: assign distinct part-wide `<slur number="1..6">` channels per voice (e.g., RH v1=`1`/`2`, RH v2=`3`/`2`, LH v5=`4`/`5`, LH v6–7=`6`/`5`) so concurrent slurs across voices/staves never cross-pair in strict MusicXML viewers (OSMD, MuseScore, Dorico), and pair intentional cross-voice slurs explicitly on a shared channel.
- **Single-note vs. bracketed `8va` / `8va bassa`**: check whether the octave marking on the scan has a dashed continuation bracket. When italic `8va bassa` / `8va` sits under/over a single note with no bracket, scope `<octave-shift>` start and stop strictly around that single note and leave preceding unshifted notes at their written octave.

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

Render one or more movements into an A4 PDF booklet (with either an inline Page 1 title header or a separate cover page, plus 2× retina PNG previews for visual QA) using [render_booklet.py](./scripts/render_booklet.py):

```bash
python3 ./scripts/render_booklet.py \
  --config booklet.json \
  --previews-dir /tmp/previews
```

- **Choosing inline Page 1 header vs. separate cover page** (auto-detect unless the user specifies a preference):
  - **Inline Page 1 header (`"inline_title": true` / `--inline-title`, tunable `--inline-title-offset-mm`, default `25.0`)**: default for single standalone pieces or single movements (e.g., solo piano piece, song arrangement, short etude) whose original scan puts the title directly on Page 1. `render_booklet.py` automatically suppresses Verovio's default running header (`header: "none"`), runs a reduced-height Page 1 SVG (`297mm - offset_mm`) so Verovio justifies Page 1's systems evenly down to the bottom margin, places `source_note` at the bottom of Page 1, and omits page number `1` (numbering pages `2..N`).
  - **Separate cover page (`"inline_title": false`, default)**: use for multi-movement collections or booklets (2+ movements needing a contents table), multi-part full scores / ensemble booklets, or scans that already include a dedicated cover page.
  - **Ambiguous cases**: ask the user only when genuinely ambiguous (e.g., a long 10+ page single-movement work with no scan cover), and always honor an explicit user preference.
- Always validate layout first with `--skip-chrome` to verify system counts per page and zero Verovio warnings.
- For balanced top/bottom margins, natural grand-staff pairing, or cramped headers and closing systems, apply the calibrated presets (`--page-margin-top`, `--page-margin-bottom`, `--bottom-margin-header`, `--justify-vertically`, `--justification-max-vertical`, `--justification-system`, `--justification-staff`, `--justification-brace-group`, `--min-last-justification`) documented in [Engraving & Layout Presets](./references/engraving-presets.md).

### Stage 5 — Visual & Structural QA Checklist

Verify all checks before delivering the final score:

1. Every `.musicxml` parses with `xml.etree.ElementTree.parse`, passes beat-sum assertions, and passes a part-wide slur audit (`0` concurrent same-number slur collisions across voices/staves, `0` unmatched stops / unclosed slurs, all `number` attributes in `1`–`6`).
2. `render_booklet.py --skip-chrome` reports zero `[Verovio log]` warnings/errors.
3. Run the harmonic cross-check to catch ±1-step pitch misreads before visual sign-off:
   ```bash
   python3 ./scripts/audit_pitch_grid.py harmony score.musicxml --flagged-only
   ```
   **Mandatory proof gate**: Never dismiss a flagged bar as an "intentional passing/color tone" from memory or a 1×/full-system thumbnail. Verify every flagged bar on a per-bar 4× locally-calibrated grid (plus `--ascii-box` if on ledger lines) before accepting it.
4. Verify dense chords, multi-ledger-line passages (≥2 ledger lines), and cadential bars with per-bar 4× locally-calibrated grids (`audit_pitch_grid.py grid --x-range ... --scale 4`) and `--ascii-box` where ambiguous.
5. **Twin-bar propagation**: Whenever a pitch, chord, or articulation error is fixed in any measure, immediately inspect and apply the same check to every repeated, cloned, or transposed parallel measure in the score (e.g., matching chorus bars, codas, or modulated sections).
6. Every `page_*.png` preview is visually inspected:
   - Balanced title page border, margins, and attribution — **or** inline Page 1 title header with crisp clearance above System 1 and discreet bottom attribution.
   - Symmetric top and bottom vertical margins on every page (typically `~18–21mm` top ink vs. `~23–25mm` bottom music ink, with comfortable clearance above page numbers or Page 1 attribution) and naturally paired RH/LH grand staves rather than stretched intra-system gaps.
   - Appropriate part labels (hidden on solo parts, visible on full scores).
   - Generous header clearance, balanced vertical fill, and uncramped closing systems.
   - No clipped staves, colliding noteheads, stray `voice 2` rests, or text overlapping page numbers.
   - Repeat barlines, slurs, grace notes, dynamics, and accidentals match the scan.
7. Final PDF page count and byte size confirmed with `pypdf`.
