#!/usr/bin/env python3
"""Render one or more MusicXML files into a clean A4 PDF booklet with an
optional classical title page using Verovio and headless Google Chrome,
plus optional 2x retina PNG previews for visual QA.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import tempfile
from typing import Any, Dict, List, Optional

import verovio

DEFAULT_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Engrave MusicXML score(s) into a clean A4 PDF via Verovio and headless Chrome."
    )
    parser.add_argument("--config", help="Optional JSON manifest describing title page, movements, and options")
    parser.add_argument("--title", default="Score Collection", help="Main title on cover page")
    parser.add_argument("--subtitle", default="", help="Italic subtitle under main title")
    parser.add_argument("--composer", default="", help="Composer name (uppercase header on cover)")
    parser.add_argument("--opus", default="", help="Opus / catalog line")
    parser.add_argument("--part", default="", help="Instrument / part badge (e.g. GUITARE)")
    parser.add_argument("--source-note", default="", help="Attribution note at bottom of cover page")
    parser.add_argument(
        "--movements",
        nargs="+",
        default=[],
        metavar="SPEC",
        help="Movement entries as 'Label|Key|path.musicxml' or just 'path.musicxml'",
    )
    parser.add_argument("--out", default="score_booklet.pdf", help="Output PDF path")
    parser.add_argument("--scale", type=int, default=92, help="Verovio scale percentage (default: 92)")
    parser.add_argument("--spacing-system", type=int, default=6, help="Verovio spacingSystem (default: 6)")
    parser.add_argument("--page-margin-top", type=int, default=110, help="Verovio pageMarginTop (default: 110)")
    parser.add_argument("--page-margin-bottom", type=int, default=115, help="Verovio pageMarginBottom (default: 115)")
    parser.add_argument("--page-margin-left", type=int, default=100, help="Verovio pageMarginLeft (default: 100)")
    parser.add_argument("--page-margin-right", type=int, default=100, help="Verovio pageMarginRight (default: 100)")
    parser.add_argument("--bottom-margin-header", type=float, default=None, help="Verovio bottomMarginHeader in MEI units")
    parser.add_argument("--spacing-staff", type=int, default=None, help="Verovio spacingStaff")
    parser.add_argument("--spacing-brace-group", type=int, default=None, help="Verovio spacingBraceGroup")
    parser.add_argument(
        "--justify-vertically",
        action="store_true",
        help="Enable Verovio justifyVertically to distribute systems evenly across the page height",
    )
    parser.add_argument("--justification-max-vertical", type=float, default=None, help="Verovio justificationMaxVertical")
    parser.add_argument("--justification-system", type=float, default=None, help="Verovio justificationSystem")
    parser.add_argument("--justification-staff", type=float, default=None, help="Verovio justificationStaff")
    parser.add_argument("--justification-brace-group", type=float, default=None, help="Verovio justificationBraceGroup")
    parser.add_argument(
        "--min-last-justification",
        type=float,
        default=None,
        help="Verovio minLastJustification (0.0-1.0); lower values justify shorter final systems",
    )
    parser.add_argument(
        "--breaks",
        default="encoded",
        choices=["encoded", "auto", "line", "none", "smart"],
        help="Verovio breaks mode (default: encoded)",
    )
    parser.add_argument(
        "--system-max-per-page",
        type=int,
        default=0,
        help="Optional Verovio systemMaxPerPage (0 = unlimited, useful with --breaks auto)",
    )
    parser.add_argument("--no-title-page", action="store_true", help="Omit the cover page")
    parser.add_argument(
        "--inline-title",
        action="store_true",
        help="Render the title header inline at the top of the first music page instead of a separate cover page",
    )
    parser.add_argument(
        "--inline-title-offset-mm",
        type=float,
        default=25.0,
        help="Vertical offset (mm) to shift the first music page SVG below the inline title header (default: 25.0)",
    )
    parser.add_argument("--previews-dir", default=None, help="Directory to save 2x retina A4 PNG previews")
    parser.add_argument("--html-out", default=None, help="Optional path to keep generated booklet HTML")
    parser.add_argument("--chrome-bin", default=DEFAULT_CHROME, help="Path to Chrome/Chromium binary")
    parser.add_argument(
        "--skip-chrome",
        action="store_true",
        help="Run Verovio SVG/HTML layout without invoking Chrome (dry run)",
    )
    return parser.parse_args()


def _parse_movement_spec(spec: Any, base_dir: str) -> Dict[str, str]:
    if isinstance(spec, dict):
        xml_path = spec["file"]
        if not os.path.isabs(xml_path):
            xml_path = os.path.join(base_dir, xml_path)
        return {
            "label": spec.get("label", ""),
            "key": spec.get("key", ""),
            "file": xml_path,
        }
    parts = str(spec).split("|")
    if len(parts) == 3:
        label, key, xml_path = parts
    elif len(parts) == 2:
        label, xml_path = parts
        key = ""
    else:
        label, key, xml_path = "", "", parts[0]
    if not os.path.isabs(xml_path):
        xml_path = os.path.join(base_dir, xml_path)
    return {"label": label.strip(), "key": key.strip(), "file": xml_path.strip()}


def load_settings(args: argparse.Namespace) -> Dict[str, Any]:
    cfg: Dict[str, Any] = {
        "title": args.title,
        "subtitle": args.subtitle,
        "composer": args.composer,
        "opus": args.opus,
        "part": args.part,
        "source_note": args.source_note,
        "out": args.out,
        "scale": args.scale,
        "spacing_system": args.spacing_system,
        "page_margin_top": args.page_margin_top,
        "page_margin_bottom": args.page_margin_bottom,
        "page_margin_left": args.page_margin_left,
        "page_margin_right": args.page_margin_right,
        "bottom_margin_header": args.bottom_margin_header,
        "spacing_staff": args.spacing_staff,
        "spacing_brace_group": args.spacing_brace_group,
        "justify_vertically": args.justify_vertically,
        "justification_max_vertical": args.justification_max_vertical,
        "justification_system": args.justification_system,
        "justification_staff": args.justification_staff,
        "justification_brace_group": args.justification_brace_group,
        "min_last_justification": args.min_last_justification,
        "breaks": args.breaks,
        "system_max_per_page": args.system_max_per_page,
        "no_title_page": args.no_title_page,
        "inline_title": args.inline_title,
        "inline_title_offset_mm": args.inline_title_offset_mm,
        "movements": [],
    }
    base_dir = os.getcwd()
    if args.config:
        cfg_path = os.path.abspath(args.config)
        base_dir = os.path.dirname(cfg_path)
        with open(cfg_path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        for k, v in loaded.items():
            if k != "movements":
                cfg[k] = v
        cfg["movements"] = [_parse_movement_spec(m, base_dir) for m in loaded.get("movements", [])]
        if not os.path.isabs(cfg["out"]):
            cfg["out"] = os.path.join(base_dir, cfg["out"])

    if args.movements:
        cfg["movements"] = [_parse_movement_spec(m, os.getcwd()) for m in args.movements]
    if args.inline_title:
        cfg["inline_title"] = True
    if args.no_title_page:
        cfg["no_title_page"] = True
    if args.out != "score_booklet.pdf":
        cfg["out"] = os.path.abspath(args.out)

    if not cfg["movements"]:
        raise ValueError("No movements specified. Provide --config or --movements.")
    return cfg


def render_musicxml_svgs(
    xml_path: str, cfg: Dict[str, Any], is_first_movement: bool = False
) -> List[tuple[str, float]]:
    opts: Dict[str, Any] = {
        "pageWidth": 2100,
        "pageHeight": 2970,
        "breaks": cfg["breaks"],
        "scale": int(cfg["scale"]),
        "scaleToPageSize": True,
        "pageMarginTop": int(cfg["page_margin_top"]),
        "pageMarginBottom": int(cfg["page_margin_bottom"]),
        "pageMarginLeft": int(cfg["page_margin_left"]),
        "pageMarginRight": int(cfg["page_margin_right"]),
        "spacingSystem": int(cfg["spacing_system"]),
        "font": "Leipzig",
        "footer": "none",
    }
    optional_opts = [
        ("bottom_margin_header", "bottomMarginHeader", float),
        ("spacing_staff", "spacingStaff", int),
        ("spacing_brace_group", "spacingBraceGroup", int),
        ("justification_max_vertical", "justificationMaxVertical", float),
        ("justification_system", "justificationSystem", float),
        ("justification_staff", "justificationStaff", float),
        ("justification_brace_group", "justificationBraceGroup", float),
        ("min_last_justification", "minLastJustification", float),
    ]
    for cfg_key, verovio_key, caster in optional_opts:
        if cfg.get(cfg_key) is not None:
            opts[verovio_key] = caster(cfg[cfg_key])
    if cfg.get("justify_vertically"):
        opts["justifyVertically"] = True
    if int(cfg.get("system_max_per_page", 0)) > 0:
        opts["systemMaxPerPage"] = int(cfg["system_max_per_page"])
    if cfg.get("inline_title"):
        opts["header"] = "none"

    tk = verovio.toolkit()
    tk.setOptions(opts)
    tk.loadFile(xml_path)
    log = tk.getLog().strip()
    if log:
        print(f"  [Verovio log] {os.path.basename(xml_path)}: {log}")
    pages = tk.getPageCount()
    results: List[tuple[str, float]] = []
    for p in range(1, pages + 1):
        svg = tk.renderToSVG(p)
        sys_n = svg.count('class="system"')
        print(f"  {os.path.basename(xml_path)} page {p}/{pages}: {sys_n} systems")
        results.append((svg, 297.0))

    if cfg.get("inline_title") and is_first_movement and results:
        offset_mm = float(cfg.get("inline_title_offset_mm", 25.0))
        p1_height_units = 2970 - int(round(offset_mm * 10))
        if p1_height_units > 1000:
            opts_p1 = dict(opts)
            opts_p1["pageHeight"] = p1_height_units
            tk_p1 = verovio.toolkit()
            tk_p1.setOptions(opts_p1)
            tk_p1.loadFile(xml_path)
            log_p1 = tk_p1.getLog().strip()
            if log_p1:
                print(f"  [Verovio log p1] {os.path.basename(xml_path)}: {log_p1}")
            svg_p1 = tk_p1.renderToSVG(1)
            orig_sys_n = results[0][0].count('class="system"')
            p1_sys_n = svg_p1.count('class="system"')
            if not log_p1 and p1_sys_n == orig_sys_n:
                results[0] = (svg_p1, 297.0 - offset_mm)
                print(
                    f"  {os.path.basename(xml_path)} page 1 (inline header height {297.0 - offset_mm:g}mm): "
                    f"{p1_sys_n} systems (exact fit)"
                )
            else:
                print(
                    f"  {os.path.basename(xml_path)} page 1: kept 297mm SVG "
                    f"(reduced height gave {p1_sys_n} vs {orig_sys_n} systems)"
                )
    return results


def make_title_page_html(cfg: Dict[str, Any]) -> str:
    rows = []
    for mv in cfg["movements"]:
        if mv["label"] or mv["key"]:
            rows.append(
                f'<tr><td class="num">{mv["label"]}</td>'
                f'<td class="key">{html.escape(mv["key"])}</td></tr>'
            )
    table_html = f'<table class="contents-table">{"".join(rows)}</table>' if rows else ""
    composer_html = (
        f'<div class="composer">{html.escape(cfg["composer"]).upper()}</div><div class="rule"></div>'
        if cfg["composer"]
        else ""
    )
    subtitle_html = f'<div class="subtitle">{html.escape(cfg["subtitle"])}</div>' if cfg["subtitle"] else ""
    opus_html = f'<div class="opus">{html.escape(cfg["opus"])}</div>' if cfg["opus"] else ""
    part_html = f'<div class="part-badge">{html.escape(cfg["part"]).upper()}</div>' if cfg["part"] else ""
    rule_short = '<div class="rule short"></div>' if rows else ""
    source_html = f'<div class="source-note">{cfg["source_note"]}</div>' if cfg["source_note"] else ""

    return f"""
    <section class="page title-page">
      <div class="title-frame">
        {composer_html}
        <h1 class="main-title">{html.escape(cfg["title"])}</h1>
        {subtitle_html}
        {opus_html}
        {part_html}
        {rule_short}
        {table_html}
        {source_html}
      </div>
    </section>
    """


def make_inline_title_header_html(cfg: Dict[str, Any]) -> str:
    subtitle_html = (
        f'<div class="inline-subtitle">{html.escape(cfg["subtitle"])}</div>'
        if cfg["subtitle"]
        else ""
    )
    opus_html = (
        f'<div class="inline-opus">{html.escape(cfg["opus"])}</div>'
        if cfg["opus"]
        else ""
    )
    meta_html = ""
    if cfg["part"] or cfg["composer"]:
        part_html = (
            f'<div class="inline-part">{html.escape(cfg["part"])}</div>'
            if cfg["part"]
            else "<div></div>"
        )
        composer_html = (
            f'<div class="inline-composer">{html.escape(cfg["composer"])}</div>'
            if cfg["composer"]
            else "<div></div>"
        )
        meta_html = f'<div class="inline-meta-row">{part_html}{composer_html}</div>'
    return f"""
    <header class="inline-title-header">
      <h1 class="inline-main-title">{html.escape(cfg["title"])}</h1>
      {subtitle_html}
      {opus_html}
      {meta_html}
    </header>
    """


def make_inline_source_note_html(cfg: Dict[str, Any]) -> str:
    if not cfg["source_note"]:
        return ""
    return f'<div class="inline-source-note">{cfg["source_note"]}</div>'


def wrap_html(pages_html: List[str], doc_title: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{html.escape(doc_title)}</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 0;
  }}
  * {{
    box-sizing: border-box;
  }}
  html, body {{
    margin: 0;
    padding: 0;
    background: #ffffff;
    font-family: "Georgia", "Times New Roman", serif;
    color: #111111;
  }}
  .page {{
    width: 210mm;
    height: 297mm;
    position: relative;
    page-break-after: always;
    break-after: page;
    overflow: hidden;
    background: #ffffff;
  }}
  .page:last-child {{
    page-break-after: auto;
    break-after: auto;
  }}
  .title-page {{
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 24mm;
  }}
  .title-frame {{
    width: 100%;
    height: 100%;
    border: 1.2pt solid #222222;
    outline: 0.4pt solid #666666;
    outline-offset: -4mm;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 20mm 16mm;
  }}
  .composer {{
    font-size: 15pt;
    letter-spacing: 0.24em;
    font-weight: 600;
    margin-bottom: 8mm;
  }}
  .rule {{
    width: 65mm;
    height: 0.75pt;
    background: #222222;
    margin: 0 auto 10mm auto;
  }}
  .rule.short {{
    width: 36mm;
    margin: 10mm auto 10mm auto;
  }}
  .main-title {{
    font-size: 36pt;
    font-weight: normal;
    letter-spacing: 0.04em;
    margin: 0 0 4mm 0;
  }}
  .subtitle {{
    font-size: 16pt;
    font-style: italic;
    margin-bottom: 5mm;
  }}
  .opus {{
    font-size: 14pt;
    letter-spacing: 0.12em;
    margin-bottom: 12mm;
  }}
  .part-badge {{
    font-size: 14pt;
    letter-spacing: 0.32em;
    font-weight: 600;
    padding: 2.5mm 9mm;
    border-top: 0.8pt solid #222;
    border-bottom: 0.8pt solid #222;
  }}
  .contents-table {{
    border-collapse: collapse;
    margin: 4mm auto 16mm auto;
    font-size: 11.5pt;
  }}
  .contents-table td {{
    padding: 2.2mm 5mm;
  }}
  .contents-table .num {{
    text-align: right;
    font-weight: 600;
  }}
  .contents-table .key {{
    text-align: left;
    font-style: italic;
    color: #333333;
  }}
  .source-note {{
    position: absolute;
    bottom: 34mm;
    left: 24mm;
    right: 24mm;
    font-size: 9pt;
    line-height: 1.5;
    color: #555555;
  }}
  .music-page svg {{
    width: 210mm;
    height: 297mm;
    display: block;
  }}
  .music-page.has-inline-title svg {{
    width: 210mm;
    height: var(--inline-svg-height, 297mm);
    margin-top: var(--inline-offset, 25mm);
    display: block;
  }}
  .inline-title-header {{
    position: absolute;
    top: 16mm;
    left: 10mm;
    right: 10mm;
    text-align: center;
    z-index: 2;
  }}
  .inline-main-title {{
    font-size: 26pt;
    font-weight: normal;
    letter-spacing: 0.04em;
    margin: 0 0 1.5mm 0;
    line-height: 1.15;
  }}
  .inline-subtitle {{
    font-size: 12pt;
    font-style: italic;
    color: #222222;
    margin: 0 0 1mm 0;
  }}
  .inline-opus {{
    font-size: 10.5pt;
    letter-spacing: 0.08em;
    color: #333333;
    margin: 0 0 1mm 0;
  }}
  .inline-meta-row {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-top: 2.5mm;
    font-size: 10.5pt;
    color: #111111;
  }}
  .inline-part {{
    font-style: italic;
  }}
  .inline-composer {{
    letter-spacing: 0.02em;
  }}
  .inline-source-note {{
    position: absolute;
    bottom: 9mm;
    left: 12mm;
    right: 12mm;
    text-align: center;
    font-size: 7.8pt;
    line-height: 1.45;
    color: #555555;
    z-index: 2;
  }}
  .page-num {{
    position: absolute;
    bottom: 9mm;
    left: 0;
    right: 0;
    text-align: center;
    font-size: 10pt;
    color: #222222;
  }}
</style>
</head>
<body>
{''.join(pages_html)}
</body>
</html>
"""


def main() -> None:
    args = parse_args()
    cfg = load_settings(args)

    pages_html: List[str] = []
    page_counter = 0
    use_inline_title = bool(cfg.get("inline_title"))
    if not cfg["no_title_page"] and not use_inline_title:
        pages_html.append(make_title_page_html(cfg))
        page_counter += 1

    is_first_music_page = True
    offset_mm = float(cfg.get("inline_title_offset_mm", 25.0))
    for mv_idx, mv in enumerate(cfg["movements"]):
        svg_items = render_musicxml_svgs(mv["file"], cfg, is_first_movement=(mv_idx == 0))
        for svg, svg_height_mm in svg_items:
            page_counter += 1
            if use_inline_title and is_first_music_page:
                header_html = make_inline_title_header_html(cfg)
                source_note_html = make_inline_source_note_html(cfg)
                pages_html.append(
                    f'<section class="page music-page has-inline-title" '
                    f'style="--inline-offset: {offset_mm:g}mm; --inline-svg-height: {svg_height_mm:g}mm;">'
                    f"{header_html}{svg}{source_note_html}</section>"
                )
            else:
                pages_html.append(
                    f'<section class="page music-page">{svg}<div class="page-num">{page_counter}</div></section>'
                )
            is_first_music_page = False

    full_html = wrap_html(pages_html, cfg["title"])
    print(f"Prepared {page_counter} page(s) total")

    with tempfile.TemporaryDirectory() as tmpdir:
        html_path = args.html_out or os.path.join(tmpdir, "booklet.html")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(full_html)

        if args.skip_chrome:
            print("Skipped Chrome PDF/PNG export (--skip-chrome)")
            return

        os.makedirs(os.path.dirname(os.path.abspath(cfg["out"])), exist_ok=True)
        subprocess.run(
            [
                args.chrome_bin,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={cfg['out']}",
                f"file://{os.path.abspath(html_path)}",
            ],
            check=True,
        )
        print(f"Wrote PDF: {cfg['out']} ({page_counter} pages)")

        if args.previews_dir:
            os.makedirs(args.previews_dir, exist_ok=True)
            for idx, p_html in enumerate(pages_html, 1):
                p_html_path = os.path.join(tmpdir, f"page_{idx}.html")
                p_png_path = os.path.join(args.previews_dir, f"page_{idx}.png")
                with open(p_html_path, "w", encoding="utf-8") as f:
                    f.write(wrap_html([p_html], f"{cfg['title']} - Page {idx}"))
                subprocess.run(
                    [
                        args.chrome_bin,
                        "--headless=new",
                        "--disable-gpu",
                        "--hide-scrollbars",
                        "--window-size=794,1123",
                        "--force-device-scale-factor=2",
                        f"--screenshot={p_png_path}",
                        f"file://{p_html_path}",
                    ],
                    check=True,
                )
            print(f"Rendered {len(pages_html)} 2x A4 PNG preview(s) to {args.previews_dir}")


if __name__ == "__main__":
    main()
