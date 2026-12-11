#!/usr/bin/env python3
"""Combine the synchronized Guitar and Piano MusicXML 4.0 scores for
Ferdinando Carulli's Trois Walzes pour le Piano et Guitare, Op. 32
into 2-part (3-staff) full duet scores.

Outputs:
  - Carulli_Op32_Duet_Waltz1_G_Major.musicxml
  - Carulli_Op32_Duet_Waltz2_D_Major.musicxml
  - Carulli_Op32_Duet_Waltz3_A_Major.musicxml
"""

from __future__ import annotations

import copy
import os
import xml.etree.ElementTree as ET
from typing import Dict, List, Tuple
from xml.dom import minidom


def _measure_signature(measure_el: ET.Element) -> Tuple[str | None, int, bool, bool, bool]:
    """Extract (number, voice-1 duration, left_repeat, right_repeat, right_final) for alignment checks."""
    v1_dur = sum(
        int(note.findtext("duration") or 0)
        for note in measure_el.findall("note")
        if note.findtext("voice") == "1"
        and note.find("chord") is None
        and note.find("grace") is None
    )
    barlines = measure_el.findall("barline")
    left_rep = any(b.get("location") == "left" and b.find("repeat") is not None for b in barlines)
    right_rep = any(b.get("location") == "right" and b.find("repeat") is not None for b in barlines)
    right_fin = any(
        b.get("location") == "right"
        and b.findtext("bar-style") == "light-heavy"
        and b.find("repeat") is None
        for b in barlines
    )
    return (measure_el.get("number"), v1_dur, left_rep, right_rep, right_fin)


def _apply_synchronized_breaks(
    part_el: ET.Element,
    *,
    system_starts: List[int],
    page_starts: List[int],
) -> None:
    """Strip existing <print> elements and apply synchronized system/page breaks."""
    sys_set = set(system_starts)
    page_set = set(page_starts)
    measures = part_el.findall("measure")
    for idx, m_el in enumerate(measures):
        for pr in list(m_el.findall("print")):
            m_el.remove(pr)
        tag_attrs: Dict[str, str] | None = None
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


def combine_pair(
    *,
    title: str,
    guitar_path: str,
    piano_path: str,
    out_path: str,
    system_starts: List[int],
    page_starts: List[int],
) -> int:
    """Validate Guitar/Piano alignment, merge into a 2-part MusicXML 4.0 score, and write."""
    g_root = ET.parse(guitar_path).getroot()
    p_root = ET.parse(piano_path).getroot()

    g_part = g_root.find("part")
    p_part = p_root.find("part")
    if g_part is None or p_part is None:
        raise ValueError(f"Missing <part> in {guitar_path} or {piano_path}")

    g_measures = g_part.findall("measure")
    p_measures = p_part.findall("measure")
    if len(g_measures) != len(p_measures):
        raise ValueError(f"{title}: Guitar ({len(g_measures)}) != Piano ({len(p_measures)})")

    for idx, (gm, pm) in enumerate(zip(g_measures, p_measures)):
        gsig = _measure_signature(gm)
        psig = _measure_signature(pm)
        if gsig != psig:
            raise ValueError(f"{title} measure index {idx}: Guitar {gsig} != Piano {psig}")

    root = ET.Element("score-partwise", version="4.0")

    work = ET.SubElement(root, "work")
    ET.SubElement(work, "work-title").text = title

    ident = ET.SubElement(root, "identification")
    ET.SubElement(ident, "creator", type="composer").text = "Ferdinando Carulli"
    encoding = ET.SubElement(ident, "encoding")
    ET.SubElement(encoding, "software").text = "Carulli Op.32 Duet Score Combiner"

    subtitle = "Trois Walzes pour le Piano et Guitare, Op. 32 — Partition (Guitare & Piano)"
    credit_t = ET.SubElement(root, "credit", page="1")
    ET.SubElement(credit_t, "credit-type").text = "title"
    ET.SubElement(
        credit_t,
        "credit-words",
        **{"default-x": "1050", "default-y": "2840", "font-size": "22", "justify": "center", "valign": "top"},
    ).text = title

    credit_s = ET.SubElement(root, "credit", page="1")
    ET.SubElement(credit_s, "credit-type").text = "subtitle"
    ET.SubElement(
        credit_s,
        "credit-words",
        **{"default-x": "1050", "default-y": "2785", "font-size": "12", "justify": "center", "valign": "top"},
    ).text = subtitle

    credit_c = ET.SubElement(root, "credit", page="1")
    ET.SubElement(credit_c, "credit-type").text = "composer"
    ET.SubElement(
        credit_c,
        "credit-words",
        **{"default-x": "1990", "default-y": "2785", "font-size": "11", "justify": "right", "valign": "top"},
    ).text = "Ferdinando Carulli"

    part_list = ET.SubElement(root, "part-list")

    # P1: Guitare (visible labels for multi-instrument chamber score)
    sp1 = ET.SubElement(part_list, "score-part", id="P1")
    ET.SubElement(sp1, "part-name").text = "Guitare"
    ET.SubElement(sp1, "part-abbreviation").text = "Guit."
    si1 = ET.SubElement(sp1, "score-instrument", id="P1-I1")
    ET.SubElement(si1, "instrument-name").text = "Classical Guitar"
    ET.SubElement(si1, "instrument-sound").text = "pluck.guitar.nylon-string"
    mi1 = ET.SubElement(sp1, "midi-instrument", id="P1-I1")
    ET.SubElement(mi1, "midi-channel").text = "1"
    ET.SubElement(mi1, "midi-program").text = "25"

    # P2: Piano (visible labels for multi-instrument chamber score)
    sp2 = ET.SubElement(part_list, "score-part", id="P2")
    ET.SubElement(sp2, "part-name").text = "Piano"
    ET.SubElement(sp2, "part-abbreviation").text = "Pno."
    si2 = ET.SubElement(sp2, "score-instrument", id="P2-I1")
    ET.SubElement(si2, "instrument-name").text = "Piano"
    ET.SubElement(si2, "instrument-sound").text = "keyboard.piano"
    mi2 = ET.SubElement(sp2, "midi-instrument", id="P2-I1")
    ET.SubElement(mi2, "midi-channel").text = "2"
    ET.SubElement(mi2, "midi-program").text = "1"

    new_g_part = copy.deepcopy(g_part)
    new_g_part.set("id", "P1")
    _apply_synchronized_breaks(new_g_part, system_starts=system_starts, page_starts=page_starts)

    new_p_part = copy.deepcopy(p_part)
    new_p_part.set("id", "P2")
    _apply_synchronized_breaks(new_p_part, system_starts=system_starts, page_starts=page_starts)

    root.append(new_g_part)
    root.append(new_p_part)

    raw_xml = ET.tostring(root, encoding="unicode")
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
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(final_xml)
    return len(g_measures)


def main() -> None:
    ws = os.path.dirname(os.path.abspath(__file__))

    specs = [
        {
            "title": "1er Walze",
            "guitar": "Carulli_Op32_Waltz1_G_Major.musicxml",
            "piano": "Carulli_Op32_Piano_Waltz1_G_Major.musicxml",
            "out": "Carulli_Op32_Duet_Waltz1_G_Major.musicxml",
            "page_starts": [18, 36, 53, 71],
            "system_starts": [5, 9, 14, 23, 27, 32, 41, 45, 49, 58, 62, 67, 76, 80, 84],
        },
        {
            "title": "2e Walze",
            "guitar": "Carulli_Op32_Waltz2_D_Major.musicxml",
            "piano": "Carulli_Op32_Piano_Waltz2_D_Major.musicxml",
            "out": "Carulli_Op32_Duet_Waltz2_D_Major.musicxml",
            "page_starts": [18, 36, 53, 71],
            "system_starts": [5, 9, 14, 23, 27, 32, 41, 45, 49, 58, 62, 67, 76, 80, 84],
        },
        {
            "title": "3e Walze",
            "guitar": "Carulli_Op32_Waltz3_A_Major.musicxml",
            "piano": "Carulli_Op32_Piano_Waltz3_A_Major.musicxml",
            "out": "Carulli_Op32_Duet_Waltz3_A_Major.musicxml",
            "page_starts": [18, 35, 52, 69, 86, 103, 120],
            "system_starts": [5, 9, 14, 22, 26, 31, 40, 44, 48, 57, 61, 65, 73, 77, 82, 91, 95, 99, 108, 112, 116, 124],
        },
    ]

    for sp in specs:
        out_path = os.path.join(ws, sp["out"])
        count = combine_pair(
            title=sp["title"],
            guitar_path=os.path.join(ws, sp["guitar"]),
            piano_path=os.path.join(ws, sp["piano"]),
            out_path=out_path,
            system_starts=sp["system_starts"],
            page_starts=sp["page_starts"],
        )
        ET.parse(out_path)
        print(f"Generated {sp['out']}: {count} measures (valid XML & 100% synchronized)")


if __name__ == "__main__":
    main()
