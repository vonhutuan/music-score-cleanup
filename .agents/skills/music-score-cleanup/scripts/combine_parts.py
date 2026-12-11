#!/usr/bin/env python3
"""Combine two or more synchronized single-part MusicXML 4.0 files into one
multi-part full score with validated measure alignment and synchronized breaks.
"""

from __future__ import annotations

import argparse
import copy
import os
import xml.etree.ElementTree as ET
from fractions import Fraction
from typing import Dict, List, Optional, Sequence, Tuple
from xml.dom import minidom


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Merge synchronized MusicXML 4.0 parts into a single multi-part full score."
    )
    parser.add_argument(
        "--parts",
        nargs="+",
        required=True,
        metavar="SPEC",
        help="Input parts as 'Name|Abbrev|path.musicxml', 'Name|path.musicxml', or 'path.musicxml'",
    )
    parser.add_argument("--title", required=True, help="Work / movement title")
    parser.add_argument("--subtitle", default="", help="Optional subtitle credit on page 1")
    parser.add_argument("--composer", default="", help="Optional composer name")
    parser.add_argument("--out", required=True, help="Output MusicXML path")
    parser.add_argument(
        "--system-starts",
        type=int,
        nargs="*",
        default=[],
        help="0-indexed measure indices that begin a new system (<print new-system='yes'/>)",
    )
    parser.add_argument(
        "--page-starts",
        type=int,
        nargs="*",
        default=[],
        help="0-indexed measure indices that begin a new page (<print new-page='yes'/>)",
    )
    parser.add_argument(
        "--bars-per-system",
        type=int,
        default=0,
        help="Auto-generate system breaks every N measures when --system-starts is omitted",
    )
    parser.add_argument(
        "--systems-per-page",
        type=int,
        default=4,
        help="Used with --bars-per-system to promote every K-th system to a page break (default: 4)",
    )
    return parser.parse_args()


def _parse_part_spec(spec: str) -> Tuple[Optional[str], Optional[str], str]:
    tokens = [t.strip() for t in spec.split("|")]
    if len(tokens) == 3:
        return tokens[0] or None, tokens[1] or None, tokens[2]
    if len(tokens) == 2:
        return tokens[0] or None, None, tokens[1]
    if len(tokens) == 1:
        return None, None, tokens[0]
    raise ValueError(f"Invalid --parts specification: {spec!r}")


def _measure_signature(
    measure_el: ET.Element, active_div: int
) -> Tuple[Tuple[Optional[str], Fraction, bool, bool, bool], int]:
    """Return ((number, voice-1 quarter-note beats, left_rep, right_rep, right_fin), active_div)."""
    div_text = measure_el.findtext("attributes/divisions")
    if div_text:
        active_div = int(div_text)
    v1_dur = sum(
        int(note.findtext("duration") or 0)
        for note in measure_el.findall("note")
        if (note.findtext("voice") or "1") == "1"
        and note.find("chord") is None
        and note.find("grace") is None
    )
    beats = Fraction(v1_dur, active_div) if active_div > 0 else Fraction(v1_dur, 1)
    barlines = measure_el.findall("barline")
    left_rep = any(b.get("location") == "left" and b.find("repeat") is not None for b in barlines)
    right_rep = any(b.get("location") == "right" and b.find("repeat") is not None for b in barlines)
    right_fin = any(
        b.get("location") == "right"
        and b.findtext("bar-style") == "light-heavy"
        and b.find("repeat") is None
        for b in barlines
    )
    return (measure_el.get("number"), beats, left_rep, right_rep, right_fin), active_div


def _apply_synchronized_breaks(
    part_el: ET.Element,
    *,
    system_starts: Sequence[int],
    page_starts: Sequence[int],
) -> None:
    """Strip existing <print> elements and apply synchronized system/page breaks."""
    sys_set = set(system_starts)
    page_set = set(page_starts)
    for idx, m_el in enumerate(part_el.findall("measure")):
        for pr in list(m_el.findall("print")):
            m_el.remove(pr)
        tag_attrs: Optional[Dict[str, str]] = None
        if idx in page_set:
            tag_attrs = {"new-page": "yes"}
        elif idx in sys_set:
            tag_attrs = {"new-system": "yes"}
        if tag_attrs is not None:
            pr_el = ET.Element("print", tag_attrs)
            insert_pos = 0
            for child_i, child in enumerate(list(m_el)):
                if child.tag == "attributes":
                    insert_pos = child_i + 1
                    break
            m_el.insert(insert_pos, pr_el)


def _rewrite_score_part(
    src_score_part: Optional[ET.Element],
    new_part_id: str,
    name_override: Optional[str],
    abbrev_override: Optional[str],
    midi_channel: int,
) -> Tuple[ET.Element, Dict[str, str]]:
    """Clone <score-part> with clean IDs and visible left-margin labels for full scores."""
    inst_id_map: Dict[str, str] = {}
    if src_score_part is None:
        sp = ET.Element("score-part", id=new_part_id)
        ET.SubElement(sp, "part-name").text = name_override or new_part_id
        ET.SubElement(sp, "part-abbreviation").text = abbrev_override or (name_override or new_part_id)
        return sp, inst_id_map

    sp = copy.deepcopy(src_score_part)
    sp.set("id", new_part_id)

    pn = sp.find("part-name")
    if pn is None:
        pn = ET.Element("part-name")
        sp.insert(0, pn)
    pn.attrib.pop("print-object", None)
    if name_override:
        pn.text = name_override
    elif not (pn.text or "").strip():
        pn.text = new_part_id

    pa = sp.find("part-abbreviation")
    if pa is None:
        pa = ET.Element("part-abbreviation")
        idx = list(sp).index(pn) + 1
        sp.insert(idx, pa)
    pa.attrib.pop("print-object", None)
    if abbrev_override:
        pa.text = abbrev_override
    elif not (pa.text or "").strip():
        pa.text = pn.text

    for i_idx, si in enumerate(sp.findall("score-instrument"), 1):
        old_id = si.get("id")
        new_id = f"{new_part_id}-I{i_idx}"
        if old_id:
            inst_id_map[old_id] = new_id
        si.set("id", new_id)

    for m_idx, mi in enumerate(sp.findall("midi-instrument"), 1):
        old_id = mi.get("id")
        if old_id and old_id in inst_id_map:
            mi.set("id", inst_id_map[old_id])
        else:
            mi.set("id", f"{new_part_id}-I{m_idx}")
        ch = mi.find("midi-channel")
        if ch is None:
            ch = ET.Element("midi-channel")
            mi.insert(0, ch)
        ch.text = str(midi_channel)

    return sp, inst_id_map


def _derive_breaks(
    measure_count: int,
    system_starts: Sequence[int],
    page_starts: Sequence[int],
    bars_per_system: int,
    systems_per_page: int,
) -> Tuple[List[int], List[int]]:
    if system_starts or page_starts or bars_per_system <= 0:
        return list(system_starts), list(page_starts)

    sys_breaks: List[int] = []
    page_breaks: List[int] = []
    all_breaks = list(range(bars_per_system, measure_count, bars_per_system))
    for i, m_idx in enumerate(all_breaks, 1):
        if systems_per_page > 0 and i % systems_per_page == 0:
            page_breaks.append(m_idx)
        else:
            sys_breaks.append(m_idx)
    return sys_breaks, page_breaks


def combine_parts(
    *,
    part_specs: Sequence[str],
    title: str,
    subtitle: str,
    composer: str,
    out_path: str,
    system_starts: Sequence[int],
    page_starts: Sequence[int],
    bars_per_system: int,
    systems_per_page: int,
) -> int:
    if len(part_specs) < 2:
        raise ValueError("Provide at least 2 parts to combine.")

    loaded = []
    for spec in part_specs:
        name_ovr, abbrev_ovr, xml_path = _parse_part_spec(spec)
        root = ET.parse(xml_path).getroot()
        part_el = root.find("part")
        if part_el is None:
            raise ValueError(f"Missing <part> in {xml_path}")
        src_pid = part_el.get("id")
        score_part_el = None
        for sp in root.findall("part-list/score-part"):
            if src_pid is None or sp.get("id") == src_pid:
                score_part_el = sp
                break
        loaded.append((name_ovr, abbrev_ovr, xml_path, score_part_el, part_el))

    ref_measures = loaded[0][4].findall("measure")
    measure_count = len(ref_measures)
    ref_sigs = []
    ref_div = 1
    for m_el in ref_measures:
        sig, ref_div = _measure_signature(m_el, ref_div)
        ref_sigs.append(sig)

    for p_idx, (_, _, xml_path, _, part_el) in enumerate(loaded[1:], 2):
        measures = part_el.findall("measure")
        if len(measures) != measure_count:
            raise ValueError(
                f"Part {p_idx} ({xml_path}) has {len(measures)} measures; Part 1 has {measure_count}."
            )
        cur_div = 1
        for m_idx, m_el in enumerate(measures):
            sig, cur_div = _measure_signature(m_el, cur_div)
            if sig != ref_sigs[m_idx]:
                raise ValueError(
                    f"Measure index {m_idx} mismatch between Part 1 {ref_sigs[m_idx]} "
                    f"and Part {p_idx} ({xml_path}) {sig}"
                )

    sys_breaks, page_breaks = _derive_breaks(
        measure_count, system_starts, page_starts, bars_per_system, systems_per_page
    )

    out_root = ET.Element("score-partwise", version="4.0")
    work = ET.SubElement(out_root, "work")
    ET.SubElement(work, "work-title").text = title

    ident = ET.SubElement(out_root, "identification")
    if composer:
        ET.SubElement(ident, "creator", type="composer").text = composer
    encoding = ET.SubElement(ident, "encoding")
    ET.SubElement(encoding, "software").text = "music-score-cleanup combine_parts.py"

    credit_t = ET.SubElement(out_root, "credit", page="1")
    ET.SubElement(credit_t, "credit-type").text = "title"
    ET.SubElement(
        credit_t,
        "credit-words",
        **{"default-x": "1050", "default-y": "2840", "font-size": "22", "justify": "center", "valign": "top"},
    ).text = title

    if subtitle:
        credit_s = ET.SubElement(out_root, "credit", page="1")
        ET.SubElement(credit_s, "credit-type").text = "subtitle"
        ET.SubElement(
            credit_s,
            "credit-words",
            **{"default-x": "1050", "default-y": "2785", "font-size": "12", "justify": "center", "valign": "top"},
        ).text = subtitle

    if composer:
        credit_c = ET.SubElement(out_root, "credit", page="1")
        ET.SubElement(credit_c, "credit-type").text = "composer"
        ET.SubElement(
            credit_c,
            "credit-words",
            **{"default-x": "1990", "default-y": "2785", "font-size": "11", "justify": "right", "valign": "top"},
        ).text = composer

    part_list = ET.SubElement(out_root, "part-list")
    combined_parts: List[ET.Element] = []

    for idx, (name_ovr, abbrev_ovr, _, src_sp, src_part) in enumerate(loaded, 1):
        new_pid = f"P{idx}"
        midi_ch = idx if idx < 10 else idx + 1  # skip GM percussion channel 10
        sp_el, inst_map = _rewrite_score_part(src_sp, new_pid, name_ovr, abbrev_ovr, midi_ch)
        part_list.append(sp_el)

        new_part = copy.deepcopy(src_part)
        new_part.set("id", new_pid)
        for inst_ref in new_part.findall(".//instrument"):
            old_ref = inst_ref.get("id")
            if old_ref and old_ref in inst_map:
                inst_ref.set("id", inst_map[old_ref])
        _apply_synchronized_breaks(new_part, system_starts=sys_breaks, page_starts=page_breaks)
        combined_parts.append(new_part)

    for p_el in combined_parts:
        out_root.append(p_el)

    raw_xml = ET.tostring(out_root, encoding="unicode")
    parsed = minidom.parseString(raw_xml)
    pretty_lines = [line for line in parsed.toprettyxml(indent="  ").splitlines() if line.strip()]
    body = "\n".join(pretty_lines[1:])
    final_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">\n'
        + body
        + "\n"
    )

    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(final_xml)
    ET.parse(out_path)
    return measure_count


def main() -> None:
    args = parse_args()
    count = combine_parts(
        part_specs=args.parts,
        title=args.title,
        subtitle=args.subtitle,
        composer=args.composer,
        out_path=args.out,
        system_starts=args.system_starts,
        page_starts=args.page_starts,
        bars_per_system=args.bars_per_system,
        systems_per_page=args.systems_per_page,
    )
    print(f"Combined {len(args.parts)} parts into {args.out}: {count} synchronized measures (valid XML)")


if __name__ == "__main__":
    main()
