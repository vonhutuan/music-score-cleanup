#!/usr/bin/env python3
"""Extract high-resolution scanned score pages from a PDF into autocontrasted
overlapping horizontal strips and optional targeted zoom crops for accurate
note-by-note transcription.
"""

from __future__ import annotations

import argparse
import os
from typing import List, Optional, Sequence, Tuple

from PIL import Image, ImageOps
from pypdf import PdfReader


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Slice scanned PDF music pages into high-res overlapping strips and zoom crops."
    )
    parser.add_argument("pdf_path", help="Path to the scanned score PDF")
    parser.add_argument(
        "--pages",
        type=int,
        nargs="+",
        default=None,
        help="1-indexed page numbers to extract (default: all pages)",
    )
    parser.add_argument(
        "--out-dir",
        default="strips",
        help="Directory to write extracted strip PNGs (default: ./strips)",
    )
    parser.add_argument(
        "--bands",
        type=int,
        default=4,
        help="Number of overlapping horizontal bands per page (default: 4)",
    )
    parser.add_argument(
        "--x-margin",
        type=float,
        nargs=2,
        default=[0.08, 0.93],
        metavar=("X0", "X1"),
        help="Normalized horizontal crop bounds (default: 0.08 0.93)",
    )
    parser.add_argument(
        "--y-margin",
        type=float,
        nargs=2,
        default=[0.08, 0.91],
        metavar=("Y0", "Y1"),
        help="Normalized vertical crop bounds (default: 0.08 0.91)",
    )
    parser.add_argument(
        "--overlap",
        type=float,
        default=0.03,
        help="Normalized vertical overlap added between adjacent bands (default: 0.03)",
    )
    parser.add_argument(
        "--zoom",
        action="append",
        nargs=6,
        default=[],
        metavar=("PAGE", "X0", "Y0", "X1", "Y1", "NAME"),
        help="Optional zoom crop: 1-indexed page, normalized box x0 y0 x1 y1, output filename",
    )
    return parser.parse_args()


def _page_image(page) -> Optional[Image.Image]:
    """Return the largest embedded raster image on a PDF page, if present."""
    images = list(page.images)
    if not images:
        return None
    best = max(images, key=lambda im: im.image.size[0] * im.image.size[1])
    return best.image


def _compute_bands(y0: float, y1: float, bands: int, overlap: float) -> List[Tuple[float, float]]:
    if bands < 1:
        raise ValueError("--bands must be >= 1")
    span = (y1 - y0) / bands
    result: List[Tuple[float, float]] = []
    for i in range(bands):
        a = max(0.0, y0 + i * span - (overlap / 2.0 if i > 0 else 0.0))
        b = min(1.0, y0 + (i + 1) * span + (overlap / 2.0 if i < bands - 1 else 0.0))
        result.append((a, b))
    return result


def main() -> None:
    args = parse_args()
    reader = PdfReader(args.pdf_path)
    total_pages = len(reader.pages)
    target_pages: Sequence[int] = args.pages if args.pages else list(range(1, total_pages + 1))

    print(f"PDF: {args.pdf_path} ({total_pages} pages)")
    for idx, p in enumerate(reader.pages, 1):
        imgs = list(p.images)
        res = [(im.name, im.image.size) for im in imgs]
        print(f"  Page {idx}: {len(imgs)} embedded image(s) {res}")

    os.makedirs(args.out_dir, exist_ok=True)
    x0_frac, x1_frac = args.x_margin
    y0_frac, y1_frac = args.y_margin
    bands = _compute_bands(y0_frac, y1_frac, args.bands, args.overlap)

    saved_strips = 0
    for pno in target_pages:
        if not 1 <= pno <= total_pages:
            raise ValueError(f"Page {pno} out of range (1..{total_pages})")
        im = _page_image(reader.pages[pno - 1])
        if im is None:
            print(f"  [skip] Page {pno} has no embedded raster image")
            continue
        w, h = im.size
        x0, x1 = int(w * x0_frac), int(w * x1_frac)
        for bi, (ya, yb) in enumerate(bands, 1):
            crop = im.crop((x0, int(h * ya), x1, int(h * yb)))
            crop = ImageOps.autocontrast(crop, cutoff=1)
            out_path = os.path.join(args.out_dir, f"p{pno}_s{bi}.png")
            crop.save(out_path)
            saved_strips += 1

    print(f"Saved {saved_strips} strip PNG(s) to {args.out_dir}")

    if args.zoom:
        zoom_dir = os.path.join(args.out_dir, "zooms")
        os.makedirs(zoom_dir, exist_ok=True)
        for p_str, zx0_s, zy0_s, zx1_s, zy1_s, name in args.zoom:
            pno = int(p_str)
            im = _page_image(reader.pages[pno - 1])
            if im is None:
                print(f"  [skip zoom] Page {pno} has no embedded raster image")
                continue
            w, h = im.size
            crop = im.crop(
                (
                    int(w * float(zx0_s)),
                    int(h * float(zy0_s)),
                    int(w * float(zx1_s)),
                    int(h * float(zy1_s)),
                )
            )
            crop = ImageOps.autocontrast(crop, cutoff=1)
            out_name = name if name.lower().endswith(".png") else f"{name}.png"
            out_path = os.path.join(zoom_dir, out_name)
            crop.save(out_path)
            print(f"Saved zoom crop: {out_path}")


if __name__ == "__main__":
    main()
