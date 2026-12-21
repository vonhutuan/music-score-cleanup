#!/usr/bin/env python3
"""Calibrated pitch-grid zoom generator and MusicXML harmonic auditor.

Subcommands:
  grid     Fit exact 5-line staff coordinates on a scanned score strip (optionally
           cropped to a local x-range to cancel scan tilt), render a zoomed nearest-
           neighbor PNG with labeled lines/spaces (red=staff lines, blue=spaces/ledgers),
           and optionally print an ASCII pixel map for ambiguous ledger-line chords.
  harmony  Parse a MusicXML score and summarize active LH/RH pitches per half-bar
           or beat, flagging dissonant intervals (minor 2nds, tritones) against the
           lowest bass note for cross-checking against the scan.
"""

from __future__ import annotations

import argparse
import os
import sys
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw

SHARP_ORDER = ("F", "C", "G", "D", "A", "E", "B")
FLAT_ORDER = ("B", "E", "A", "D", "G", "C", "F")
DIATONIC = ("C", "D", "E", "F", "G", "A", "B")
NOTE_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def key_accidentals(fifths: int) -> Dict[str, str]:
    """Return letter -> accidental symbol ('#', 'b', or '') for a key signature."""
    if not -7 <= fifths <= 7:
        raise ValueError(f"fifths must be in -7..7, got {fifths}")
    acc: Dict[str, str] = {l: "" for l in DIATONIC}
    if fifths > 0:
        for l in SHARP_ORDER[:fifths]:
            acc[l] = "#"
    elif fifths < 0:
        for l in FLAT_ORDER[:-fifths]:
            acc[l] = "b"
    return acc


def pitch_sequence_from(top_letter: str, top_oct: int, count: int, acc_map: Dict[str, str]) -> List[str]:
    """Generate `count` descending diatonic pitch labels starting from (top_letter, top_oct)."""
    idx = DIATONIC.index(top_letter)
    octv = top_oct
    out: List[str] = []
    for _ in range(count):
        letter = DIATONIC[idx]
        out.append(f"{letter}{acc_map[letter]}{octv}")
        idx -= 1
        if idx < 0:
            idx = 6
            octv -= 1
    return out


def find_staff_lines(
    im_gray: Image.Image,
    y0: int,
    y1: int,
    x0: int,
    x1: int,
    sp_min: float = 6.0,
    sp_max: float = 12.0,
    dark_threshold: int = 215,
) -> Tuple[List[float], float]:
    """Fit the uniform 5-line arithmetic progression maximizing horizontal dark-pixel coverage.

    Scoring by coverage fraction (columns darker than `dark_threshold`) prevents thick
    partial-width beams or chord clusters from outscoring faint full-width staff lines.
    """
    px = im_gray.load()
    width = max(1, x1 - x0)
    step_x = 1 if width <= 600 else 2
    xs = list(range(x0, x1, step_x))
    n_xs = len(xs)
    row_cov: Dict[int, float] = {
        y: sum(1 for x in xs if px[x, y] < dark_threshold) / n_xs for y in range(y0, y1)
    }
    row_means: Dict[int, float] = {
        y: sum(px[x, y] for x in xs) / n_xs for y in range(y0, y1)
    }

    best: Optional[Tuple[float, float, List[float], float]] = None
    y_limit = max(y0 + 1, y1 - int(sp_min * 4) - 1)
    sp_steps = int(round((sp_max - sp_min) / 0.05))
    for ys_4 in range(y0 * 4, y_limit * 4):
        y_start = ys_4 / 4.0
        for s_i in range(sp_steps + 1):
            sp = sp_min + s_i * 0.05
            ys = [y_start + k * sp for k in range(5)]
            if int(round(ys[-1])) >= y1:
                continue
            cov_score = sum(row_cov[int(round(y))] for y in ys)
            neg_mean = -sum(row_means[int(round(y))] for y in ys)
            if best is None or (cov_score, neg_mean) > (best[0], best[1]):
                best = (cov_score, neg_mean, ys, sp)

    if best is None:
        raise RuntimeError(f"Could not detect 5 staff lines in y=[{y0}, {y1}), x=[{x0}, {x1})")
    avg_cov = best[0] / 5.0
    if avg_cov < 0.45:
        print(
            f"[warn] Low 5-line average coverage ({avg_cov:.2%}) in y=[{y0}, {y1}), "
            f"x=[{x0}, {x1}); adjust --ty-frac/--by-frac to avoid adjacent systems.",
            file=sys.stderr,
        )
    return best[2], best[3]


def draw_staff_grid(
    draw: ImageDraw.ImageDraw,
    width: int,
    height: int,
    ys_l5_to_l1: Sequence[float],
    sp: float,
    cy0: int,
    scale: int,
    top_label: Tuple[str, int],
    l5_offset: int,
    total_steps: int,
    acc_map: Dict[str, str],
) -> List[Tuple[float, str]]:
    """Overlay red staff lines and light-blue spaces/ledgers with left/right labels."""
    names = pitch_sequence_from(top_label[0], top_label[1], total_steps, acc_map)
    positions: List[Tuple[float, str]] = []
    for i, pname in enumerate(names):
        y_src = ys_l5_to_l1[0] + (i - l5_offset) * 0.5 * sp
        positions.append((y_src, pname))
        y = (y_src - cy0) * scale
        if 0 <= y < height:
            is_line = i in (l5_offset, l5_offset + 2, l5_offset + 4, l5_offset + 6, l5_offset + 8)
            line_col = (255, 0, 0) if is_line else (140, 200, 255)
            text_col = (200, 0, 0) if is_line else (0, 80, 200)
            draw.line([(0, y), (width, y)], fill=line_col, width=1)
            draw.text((3, y - 5), pname, fill=text_col)
            draw.text((max(3, width - 36), y - 5), pname, fill=text_col)
    return positions


def print_ascii_box(
    im_gray: Image.Image,
    box: Tuple[int, int, int, int],
    pitch_positions: Sequence[Tuple[float, str]],
    threshold_dark: int = 130,
    threshold_mid: int = 200,
) -> None:
    """Print an ASCII pixel map of (x0, y0, x1, y1) labeled with nearest diatonic pitch."""
    x0, y0, x1, y1 = box
    w, h = im_gray.size
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(w, x1), min(h, y1)
    px = im_gray.load()
    pmap: Dict[int, str] = {}
    for y_src, pname in pitch_positions:
        ry = int(round(y_src))
        if y0 <= ry < y1:
            pmap[ry] = pname
    print(f"\nASCII map x=[{x0},{x1}), y=[{y0},{y1}):")
    for y in range(y0, y1):
        row = "".join(
            "#" if px[x, y] < threshold_dark else ("." if px[x, y] < threshold_mid else " ")
            for x in range(x0, x1)
        )
        lbl = pmap.get(y, "")
        print(f"y={y:4d} {lbl:4s} |{row}|")


def cmd_grid(args: argparse.Namespace) -> None:
    im_rgb = Image.open(args.image_path).convert("RGB")
    im_gray = im_rgb.convert("L")
    w, h = im_gray.size

    if args.x_range:
        x0, x1 = max(0, args.x_range[0]), min(w, args.x_range[1])
    else:
        x0, x1 = 0, w
    cx0 = max(x0, 40) if (x1 - x0) > 120 else x0
    cx1 = min(x1, w - 20) if (x1 - x0) > 120 else x1
    acc_map = key_accidentals(args.fifths)

    ty0, ty1 = int(h * args.ty_frac[0]), int(h * args.ty_frac[1])
    by0, by1 = int(h * args.by_frac[0]), int(h * args.by_frac[1])

    tys: Optional[List[float]] = None
    tsp = 8.0
    bys: Optional[List[float]] = None
    bsp = 8.0

    if args.clef in ("grand", "treble"):
        tys, tsp = find_staff_lines(im_gray, ty0, ty1, cx0, cx1, args.sp_min, args.sp_max)
        print(f"Treble L5..L1: {[round(y, 2) for y in tys]}  sp={tsp:.2f}px")
    if args.clef in ("grand", "bass"):
        bys, bsp = find_staff_lines(im_gray, by0, by1, cx0, cx1, args.sp_min, args.sp_max)
        print(f"Bass   L5..L1: {[round(y, 2) for y in bys]}  sp={bsp:.2f}px")

    if tys is not None and bys is not None:
        cy0 = max(0, int(tys[0] - 6.0 * tsp))
        cy1 = min(h, int(bys[-1] + 5.5 * bsp))
    elif tys is not None:
        cy0 = max(0, int(tys[0] - 6.0 * tsp))
        cy1 = min(h, int(tys[-1] + 6.0 * tsp))
    else:
        assert bys is not None
        cy0 = max(0, int(bys[0] - 6.0 * bsp))
        cy1 = min(h, int(bys[-1] + 5.5 * bsp))

    crop = im_rgb.crop((x0, cy0, x1, cy1))
    big = crop.resize((crop.width * args.scale, crop.height * args.scale), Image.NEAREST)
    draw = ImageDraw.Draw(big)

    all_positions: List[Tuple[float, str]] = []
    if tys is not None:
        # C6 is 4 half-steps above treble L5 (F5)
        all_positions.extend(
            draw_staff_grid(
                draw, big.width, big.height, tys, tsp, cy0, args.scale,
                top_label=("C", 6), l5_offset=4, total_steps=18, acc_map=acc_map,
            )
        )
    if bys is not None:
        # A4 is 7 half-steps above bass L5 (A3)
        all_positions.extend(
            draw_staff_grid(
                draw, big.width, big.height, bys, bsp, cy0, args.scale,
                top_label=("A", 4), l5_offset=7, total_steps=23, acc_map=acc_map,
            )
        )

    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    big.save(args.out)
    print(f"Saved calibrated {args.scale}x pitch grid: {args.out} ({big.width}x{big.height})")

    if args.ascii_box:
        bx0, by0_a, bx1, by1_a = args.ascii_box
        # Pick treble or bass pitch coordinates based on box vertical midpoint
        mid_y = (by0_a + by1_a) / 2.0
        if tys is not None and bys is not None:
            use_treble = abs(mid_y - tys[2]) <= abs(mid_y - bys[2])
        else:
            use_treble = tys is not None
        if use_treble and tys is not None:
            pos = [
                (tys[0] + (i - 4) * 0.5 * tsp, nm)
                for i, nm in enumerate(pitch_sequence_from("C", 6, 18, acc_map))
            ]
        else:
            assert bys is not None
            pos = [
                (bys[0] + (i - 7) * 0.5 * bsp, nm)
                for i, nm in enumerate(pitch_sequence_from("A", 4, 23, acc_map))
            ]
        print_ascii_box(im_gray, (bx0, by0_a, bx1, by1_a), pos)


def cmd_harmony(args: argparse.Namespace) -> None:
    tree = ET.parse(args.musicxml_path)
    root = tree.getroot()
    divisions = 1
    beats = 4
    beat_type = 4
    flagged_count = 0

    for m in root.findall(".//measure"):
        mnum = m.attrib.get("number", "?")
        attr = m.find("attributes")
        if attr is not None:
            div_txt = attr.findtext("divisions")
            if div_txt:
                divisions = int(div_txt)
            time_el = attr.find("time")
            if time_el is not None:
                b_txt = time_el.findtext("beats")
                bt_txt = time_el.findtext("beat-type")
                if b_txt and bt_txt:
                    beats = int(b_txt)
                    beat_type = int(bt_txt)

        bar_ticks = int(round(divisions * beats * (4.0 / beat_type)))
        if args.window == "half":
            win_len = max(1, bar_ticks // 2)
            windows = [(0, win_len), (win_len, bar_ticks)] if bar_ticks > divisions else [(0, bar_ticks)]
        else:
            win_len = max(1, divisions)
            windows = [(i * win_len, min(bar_ticks, (i + 1) * win_len)) for i in range(max(1, (bar_ticks + win_len - 1) // win_len))]

        t = 0
        last_start = 0
        events: List[Tuple[int, int, str, int, int]] = []  # (start, staff, name, pc, midi)
        for child in m:
            if child.tag == "backup":
                t -= int(child.findtext("duration") or 0)
            elif child.tag == "forward":
                t += int(child.findtext("duration") or 0)
            elif child.tag == "note":
                if child.find("grace") is not None:
                    continue
                dur = int(child.findtext("duration") or 0)
                is_chord = child.find("chord") is not None
                start = last_start if is_chord else t
                if not is_chord:
                    last_start = t
                    t += dur
                pitch = child.find("pitch")
                if pitch is not None:
                    step = pitch.findtext("step") or "C"
                    alter = int(pitch.findtext("alter") or 0)
                    octv = int(pitch.findtext("octave") or 4)
                    pc = (NOTE_PC[step] + alter) % 12
                    midi = (octv + 1) * 12 + NOTE_PC[step] + alter
                    acc = {1: "#", -1: "b", 0: ""}.get(alter, "")
                    staff = int(child.findtext("staff") or 1)
                    events.append((start, staff, f"{step}{acc}{octv}", pc, midi))

        parts: List[str] = []
        bar_has_flag = False
        for wi, (lo, hi) in enumerate(windows, 1):
            lh = sorted(set((e[4], e[2], e[3]) for e in events if e[1] == 2 and lo <= e[0] < hi))
            rh = sorted(set((e[4], e[2], e[3]) for e in events if e[1] == 1 and lo <= e[0] < hi))
            clashes: List[str] = []
            if lh:
                bass_pc = lh[0][2]
                for _, nm, pc in rh:
                    iv = (pc - bass_pc) % 12
                    if iv in (1, 6):
                        clashes.append(f"{nm}(iv={iv})")
            if clashes:
                bar_has_flag = True
            lh_s = ",".join(x[1] for x in lh)
            rh_s = ",".join(x[1] for x in rh)
            tag = f" !{clashes}" if clashes else ""
            prefix = f"H{wi}" if args.window == "half" else f"B{wi}"
            parts.append(f"{prefix} LH:[{lh_s}] RH:[{rh_s}]{tag}")

        if bar_has_flag:
            flagged_count += 1
        if not args.flagged_only or bar_has_flag:
            print(f"m.{str(mnum):>3s} | " + " | ".join(parts))

    print(f"\nSummary: {flagged_count} measure(s) flagged with minor-2nd (iv=1) or tritone (iv=6) RH-over-bass intervals.")


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Calibrated pitch-grid zoom generator and MusicXML harmonic auditor."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_grid = sub.add_parser("grid", help="Render a zoomed image with fitted 5-line pitch labels.")
    p_grid.add_argument("image_path", help="Path to a scanned system strip PNG.")
    p_grid.add_argument("--out", required=True, help="Output PNG path.")
    p_grid.add_argument("--clef", choices=("grand", "treble", "bass"), default="grand")
    p_grid.add_argument("--fifths", type=int, default=0, help="Key signature fifths (-7..7, default 0).")
    p_grid.add_argument("--scale", type=int, default=4, help="Nearest-neighbor zoom factor (default 4).")
    p_grid.add_argument("--x-range", type=int, nargs=2, metavar=("X0", "X1"), default=None, help="Optional pixel crop and local staff calibration range.")
    p_grid.add_argument("--ty-frac", type=float, nargs=2, default=[0.05, 0.48], metavar=("Y0", "Y1"), help="Normalized vertical search range for treble staff.")
    p_grid.add_argument("--by-frac", type=float, nargs=2, default=[0.48, 0.92], metavar=("Y0", "Y1"), help="Normalized vertical search range for bass staff.")
    p_grid.add_argument("--sp-min", type=float, default=6.0, help="Min staff-line spacing in px.")
    p_grid.add_argument("--sp-max", type=float, default=12.0, help="Max staff-line spacing in px.")
    p_grid.add_argument("--ascii-box", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"), default=None, help="Optional pixel box to dump as labeled ASCII map.")

    p_harm = sub.add_parser("harmony", help="Audit MusicXML RH/LH harmony for dissonant intervals.")
    p_harm.add_argument("musicxml_path", help="Path to the generated .musicxml file.")
    p_harm.add_argument("--window", choices=("half", "beat"), default="half")
    p_harm.add_argument("--flagged-only", action="store_true", help="Only print measures with iv=1 or iv=6 clashes.")

    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = parse_args(argv)
    if args.command == "grid":
        cmd_grid(args)
    elif args.command == "harmony":
        cmd_harmony(args)
    else:
        sys.exit(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main()
