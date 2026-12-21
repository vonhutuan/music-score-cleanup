# Engraving Layout & Verovio Presets

## Phrasing-Adapted Bar Density

Good engraving adapts measures per system to musical phrasing and visual density instead of forcing a rigid bar count on every line:

- **Solo Guitar**:
  - **4 bars per system** for dense passages (8th/16th-note runs, slashed grace notes, high ledger lines, two-voice counterpoint = one 4-bar half-phrase per line).
  - **6–8 bars per system** for sparse accompaniment passages (simple quarter-note bass-and-chord periods = one full 8-bar period per line).
- **Solo Piano (Grand Staff) & Multi-Staff Chamber Scores**:
  - **4 bars per system** (occasionally 5–6 for sparse sections on solo piano) to preserve clean horizontal spacing without compressing 16th-note beams or colliding ledger chords.
- **Repeat & Page-Turn Hygiene**:
  - Align repeat barlines (`:||:`, `:||`) with system endings instead of stranding a 1-beat pickup after `||:` at the far right end of a line or page.
  - Encode breaks directly into `.musicxml` via `<print new-system="yes"/>` and `<print new-page="yes"/>`, and pass `--breaks encoded` to `render_booklet.py`.
  - Keep short 1–2 page movements on facing pages without unnecessary mid-movement page turns where possible.

---

## Calibrated Verovio Presets (A4 Portrait, `210mm × 297mm`)

All presets assume `pageWidth: 2100`, `pageHeight: 2970`, `scaleToPageSize: true`, `font: "Leipzig"`, and `breaks: "encoded"`.

### 1. Solo Single-Staff Part (e.g., Classical Guitar)

```json
{
  "scale": 92,
  "spacing_system": 6,
  "breaks": "encoded"
}
```

### 2. Solo Grand-Staff Part (e.g., Piano, Inline Page 1 Title)

```json
{
  "inline_title": true,
  "inline_title_offset_mm": 25,
  "scale": 80,
  "spacing_system": 8,
  "spacing_staff": 11,
  "page_margin_top": 260,
  "page_margin_bottom": 290,
  "page_margin_left": 100,
  "page_margin_right": 100,
  "justify_vertically": true,
  "justification_max_vertical": 0.85,
  "justification_system": 1.0,
  "justification_staff": 0.15,
  "justification_brace_group": 0.15,
  "min_last_justification": 0.4,
  "breaks": "encoded"
}
```

> **Notes**:
> - `page_margin_top: 260` and `page_margin_bottom: 290` with `justification_max_vertical: 0.85` produce symmetric `~20–21mm` top / `~23–24mm` bottom music margins on Pages 2–N (and clean clearance above the bottom page number or Page 1 copyright note).
> - Keep `justification_brace_group` and `justification_staff` low (`~0.15` vs. `justification_system: 1.0`) so extra vertical space expands between systems instead of pulling RH treble and LH bass staves apart.
> - For sparse final pages (e.g., 1–2 systems on the last page), lower `justification_max_vertical` (e.g., `0.20–0.35`) so the closing systems stay naturally proportioned rather than over-stretching.

### 3. Multi-Staff Full Score (e.g., Guitar + Piano, 4 systems/page)

Fixes three common full-score layout flaws in Verovio defaults: cramped title/header clearance (`bottomMarginHeader` default `2.0`), large empty whitespace at the bottom of 4-system pages (`justifyVertically: false`), and compressed 4-bar closing systems (`minLastJustification` default `0.8`):

```json
{
  "scale": 84,
  "spacing_system": 12,
  "spacing_staff": 13,
  "spacing_brace_group": 11,
  "page_margin_top": 195,
  "page_margin_bottom": 240,
  "page_margin_left": 115,
  "page_margin_right": 115,
  "bottom_margin_header": 10.0,
  "justify_vertically": true,
  "justification_max_vertical": 0.20,
  "justification_system": 2.5,
  "justification_staff": 0.4,
  "justification_brace_group": 0.2,
  "min_last_justification": 0.4,
  "breaks": "encoded"
}
```

> **Note**: Keep `justification_max_vertical` around `0.20` and `page_margin_bottom` around `235–245` so 4-system pages fill evenly without touching the `.page-num` footer at `bottom: 9mm`, while a partial 2-system closing page stays naturally proportioned instead of stretching down the whole page.

---

## Common Engraving Pitfalls

| Issue | Cause | Fix |
| :--- | :--- | :--- |
| Verovio `--scale` doesn't change staff size on the page | `scaleToPageSize` defaults to `False`, scaling only SVG canvas pixels | Keep `scaleToPageSize=True` (already enabled in `render_booklet.py`) |
| Chrome PNG screenshots show blank right/bottom margins | Chrome `--window-size` uses 96 DPI CSS pixels (`210mm × 297mm` = `794 × 1123`), not `1240 × 1754` | Use `--window-size=794,1123 --force-device-scale-factor=2` (configured in `render_booklet.py`) |
| Page looks cramped under movement header with blank space at the bottom | Default `pageMarginTop` (`110`), `bottomMarginHeader` (`2.0`), and `justifyVertically=False` pack systems upward | Enable `--justify-vertically`, raise `--page-margin-top` (`~195`), `--page-margin-bottom` (`~240`), `--bottom-margin-header` (`~10.0`), and set `--justification-max-vertical 0.20` |
| Uneven top/bottom margins (cramped top, huge bottom void) | Low `page_margin_top` (`≤150`) + capped `justification_max_vertical` (`0.20`) on 4–5 system pages | Raise `page_margin_top` (`~250–260`), `page_margin_bottom` (`~280–290`), and `justification_max_vertical` (`~0.85`), and use `inline_title` reduced-height Page 1 rendering (`render_booklet.py --inline-title`) |
| RH/LH grand staves pulled far apart under vertical justification | Default Verovio `justificationBraceGroup` / `justificationStaff` weights stretch inside braces equally with inter-system gaps | Set `justification_system: 1.0`, `justification_staff: 0.15`, `justification_brace_group: 0.15` |
| Tiny duplicate Verovio title above inline HTML header | Verovio's default `header: "auto"` draws `<work-title>` / `<creator>` on Page 1 | Handled automatically when `--inline-title` / `"inline_title": true` is enabled (`header: "none"` in `render_booklet.py`) |
| Last line of a movement stops early and bars look cramped | Verovio's default `minLastJustification` (`0.8`) leaves closing systems under 80% natural width unjustified | Pass `--min-last-justification 0.4` so 4-bar closing systems justify cleanly to the right margin |
| Headless Chrome fails in restricted sandboxes | macOS Mach/display container IPC blocked | Run Chrome step unsandboxed cleanly or pass `--skip-chrome` for dry-run geometry checks |
| `KeyError: 10` on hidden `voice 2` spacer rests | Remaining duration (`10`) is not a single standard rhythmic value | Decompose remaining rests across `(8, 4, 2, 1)` |
| Verovio / MuseScore rejects grace notes | `<duration>` emitted inside a `<grace/>` note | Omit `<duration>` completely on grace notes |
