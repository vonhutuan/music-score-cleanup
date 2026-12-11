#!/usr/bin/env python3
"""Generate and validate grand-staff MusicXML 4.0 scores for Ferdinando Carulli's
Trois Walzes pour le Piano et Guitare, Op. 32 (Piano part).

Outputs:
  - Carulli_Op32_Piano_Waltz1_G_Major.musicxml
  - Carulli_Op32_Piano_Waltz2_D_Major.musicxml
  - Carulli_Op32_Piano_Waltz3_A_Major.musicxml
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple
from xml.dom import minidom

DIVISIONS = 4  # quarter = 4, dotted-8th = 3, 8th = 2, 16th = 1, half = 8, dotted-half = 12

KEY_ALTERS: Dict[int, Dict[str, int]] = {
    1: {"F": 1},
    2: {"F": 1, "C": 1},
    3: {"F": 1, "C": 1, "G": 1},
}

STEP_TO_TYPE = {
    1: ("16th", False),
    2: ("eighth", False),
    3: ("eighth", True),
    4: ("quarter", False),
    6: ("quarter", True),
    8: ("half", False),
    12: ("half", True),
}

ALTER_TO_ACCIDENTAL = {
    -1: "flat",
    0: "natural",
    1: "sharp",
}


@dataclass
class PitchSpec:
    step: str
    alter: int
    octave: int
    cautionary: bool = False


def parse_pitch(token: str) -> PitchSpec:
    """Parse pitch tokens like 'F#5', 'C♮5', 'G#4!', 'B4'.
    Trailing '!' marks an explicit cautionary accidental.
    """
    cautionary = token.endswith("!")
    if cautionary:
        token = token[:-1]
    step = token[0].upper()
    rest_s = token[1:]
    alter = 0
    if rest_s.startswith("#"):
        alter = 1
        rest_s = rest_s[1:]
    elif rest_s.startswith("♮"):
        alter = 0
        cautionary = True
        rest_s = rest_s[1:]
    elif rest_s.startswith("b"):
        alter = -1
        rest_s = rest_s[1:]
    octave = int(rest_s)
    return PitchSpec(step=step, alter=alter, octave=octave, cautionary=cautionary)


@dataclass
class NoteEvent:
    pitches: List[PitchSpec]  # empty for rest
    duration: int  # 0 for grace note
    is_grace: bool = False
    is_measure_rest: bool = False
    beam: Optional[str] = None
    slur_start: bool = False
    slur_stop: bool = False
    accent: bool = False
    trill: bool = False
    dynamic: Optional[str] = None
    hidden: bool = False
    stem: Optional[str] = None


def n(
    pitch: str,
    dur: int,
    *,
    beam: Optional[str] = None,
    slur_start: bool = False,
    slur_stop: bool = False,
    accent: bool = False,
    trill: bool = False,
    dynamic: Optional[str] = None,
    stem: Optional[str] = None,
) -> NoteEvent:
    return NoteEvent(
        pitches=[parse_pitch(pitch)],
        duration=dur,
        beam=beam,
        slur_start=slur_start,
        slur_stop=slur_stop,
        accent=accent,
        trill=trill,
        dynamic=dynamic,
        stem=stem,
    )


def chord(
    pitches: List[str],
    dur: int,
    *,
    dynamic: Optional[str] = None,
    stem: Optional[str] = None,
    slur_start: bool = False,
    slur_stop: bool = False,
) -> NoteEvent:
    return NoteEvent(
        pitches=[parse_pitch(p) for p in pitches],
        duration=dur,
        dynamic=dynamic,
        stem=stem,
        slur_start=slur_start,
        slur_stop=slur_stop,
    )


def rest(dur: int, *, hidden: bool = False) -> NoteEvent:
    return NoteEvent(pitches=[], duration=dur, hidden=hidden)


def wrest(dur: int = 12) -> NoteEvent:
    return NoteEvent(pitches=[], duration=dur, is_measure_rest=True)


def grace(pitch: str, *, slur_start: bool = False) -> NoteEvent:
    return NoteEvent(
        pitches=[parse_pitch(pitch)],
        duration=0,
        is_grace=True,
        slur_start=slur_start,
    )


def beamed(
    items: List[Tuple[str, int, dict]],
    *,
    slur_all: bool = False,
) -> List[NoteEvent]:
    """Build a beamed group from (pitch_str_or_list, dur, kwargs) tuples."""
    events: List[NoteEvent] = []
    total = len(items)
    for idx, (p, dur, kw) in enumerate(items):
        b = "begin" if idx == 0 else ("end" if idx == total - 1 else "continue")
        kw_copy = dict(kw)
        if slur_all and idx == 0:
            kw_copy["slur_start"] = True
        if slur_all and idx == total - 1:
            kw_copy["slur_stop"] = True
        pitches = [parse_pitch(x) for x in p] if isinstance(p, list) else [parse_pitch(p)]
        events.append(NoteEvent(pitches=pitches, duration=dur, beam=b, **kw_copy))
    return events


@dataclass
class MeasureSpec:
    rh: List[NoteEvent]
    lh: List[NoteEvent]
    expected_dur: int = 12
    rh2: Optional[List[NoteEvent]] = None
    lh2: Optional[List[NoteEvent]] = None
    implicit: bool = False
    left_repeat: bool = False
    right_repeat: bool = False
    right_final: bool = False
    right_double: bool = False
    new_system: bool = False
    new_page: bool = False


def m(
    rh: List[NoteEvent],
    lh: List[NoteEvent],
    *,
    dur: int = 12,
    rh2: Optional[List[NoteEvent]] = None,
    lh2: Optional[List[NoteEvent]] = None,
    implicit: bool = False,
    left_repeat: bool = False,
    right_repeat: bool = False,
    right_final: bool = False,
    right_double: bool = False,
    new_system: bool = False,
    new_page: bool = False,
) -> MeasureSpec:
    return MeasureSpec(
        rh=rh,
        lh=lh,
        expected_dur=dur,
        rh2=rh2,
        lh2=lh2,
        implicit=implicit,
        left_repeat=left_repeat,
        right_repeat=right_repeat,
        right_final=right_final,
        right_double=right_double,
        new_system=new_system,
        new_page=new_page,
    )


def apply_breaks(
    ms: List[MeasureSpec],
    *,
    system_starts: List[int],
    page_starts: List[int],
) -> List[MeasureSpec]:
    """Clone measures to avoid shared-instance aliasing, then mark system/page breaks."""
    ms = [replace(x) for x in ms]
    for idx in system_starts:
        ms[idx].new_system = True
    for idx in page_starts:
        ms[idx].new_page = True
        ms[idx].new_system = False
    return ms


# ---------------------------------------------------------------------------
# MusicXML Builder + Duration Validator
# ---------------------------------------------------------------------------

def _append_direction_dynamic(measure_el: ET.Element, dyn: str, voice: int, staff: int) -> None:
    # Place piano dynamics below staff 1 (between staves) when on RH, or below staff 2
    direction = ET.SubElement(measure_el, "direction", placement="below")
    dir_type = ET.SubElement(direction, "direction-type")
    dynamics = ET.SubElement(dir_type, "dynamics")
    ET.SubElement(dynamics, dyn)
    ET.SubElement(direction, "voice").text = str(voice)
    ET.SubElement(direction, "staff").text = str(staff)


def _emit_note_event(
    measure_el: ET.Element,
    ev: NoteEvent,
    *,
    voice: int,
    staff: int,
    key_fifths: int,
    bar_state: Dict[Tuple[int, str, int], int],
    default_stem: Optional[str],
) -> None:
    if ev.dynamic:
        _append_direction_dynamic(measure_el, ev.dynamic, voice=voice, staff=staff)

    if not ev.pitches:
        attrs = {"print-object": "no"} if ev.hidden else {}
        note_el = ET.SubElement(measure_el, "note", attrs)
        if ev.is_measure_rest:
            ET.SubElement(note_el, "rest", measure="yes")
        else:
            ET.SubElement(note_el, "rest")
        ET.SubElement(note_el, "duration").text = str(ev.duration)
        ET.SubElement(note_el, "voice").text = str(voice)
        if not ev.is_measure_rest:
            rtype, dotted = STEP_TO_TYPE[ev.duration]
            ET.SubElement(note_el, "type").text = rtype
            if dotted:
                ET.SubElement(note_el, "dot")
        ET.SubElement(note_el, "staff").text = str(staff)
        return

    key_map = KEY_ALTERS.get(key_fifths, {})

    for idx, p in enumerate(ev.pitches):
        note_el = ET.SubElement(measure_el, "note")
        if ev.is_grace:
            ET.SubElement(note_el, "grace", slash="yes")
        if idx > 0:
            ET.SubElement(note_el, "chord")

        pitch_el = ET.SubElement(note_el, "pitch")
        ET.SubElement(pitch_el, "step").text = p.step
        if p.alter != 0:
            ET.SubElement(pitch_el, "alter").text = str(p.alter)
        ET.SubElement(pitch_el, "octave").text = str(p.octave)

        if not ev.is_grace:
            ET.SubElement(note_el, "duration").text = str(ev.duration)

        ET.SubElement(note_el, "voice").text = str(voice)

        if ev.is_grace:
            ET.SubElement(note_el, "type").text = "eighth"
        else:
            ntype, dotted = STEP_TO_TYPE[ev.duration]
            ET.SubElement(note_el, "type").text = ntype
            if dotted:
                ET.SubElement(note_el, "dot")

        # Accidental emission tracked per (staff, step, octave)
        default_alter = key_map.get(p.step, 0)
        state_key = (staff, p.step, p.octave)
        active_alter = bar_state.get(state_key, default_alter)
        should_show_acc = p.alter != active_alter or (
            p.cautionary and state_key not in bar_state
        )
        if should_show_acc:
            ET.SubElement(note_el, "accidental").text = ALTER_TO_ACCIDENTAL[p.alter]
        bar_state[state_key] = p.alter

        if idx == 0:
            stem_val = ev.stem or default_stem
            if stem_val:
                ET.SubElement(note_el, "stem").text = stem_val

        ET.SubElement(note_el, "staff").text = str(staff)

        if idx == 0:
            if ev.beam and not ev.is_grace:
                ET.SubElement(note_el, "beam", number="1").text = ev.beam

            if ev.slur_start or ev.slur_stop or ev.accent or ev.trill:
                notations = ET.SubElement(note_el, "notations")
                if ev.slur_start:
                    ET.SubElement(notations, "slur", type="start", number="1")
                if ev.slur_stop:
                    ET.SubElement(notations, "slur", type="stop", number="1")
                if ev.accent:
                    arts = ET.SubElement(notations, "articulations")
                    ET.SubElement(arts, "accent")
                if ev.trill:
                    orns = ET.SubElement(notations, "ornaments")
                    ET.SubElement(orns, "trill-mark")


def build_piano_musicxml(
    *,
    title: str,
    subtitle: str,
    composer: str,
    key_fifths: int,
    measures: List[MeasureSpec],
    out_path: str,
) -> int:
    """Validate durations of every voice, construct grand-staff MusicXML 4.0, and write."""
    for idx, ms in enumerate(measures, 1):
        checks = [("RH v1", ms.rh), ("LH v5", ms.lh)]
        if ms.rh2 is not None:
            checks.append(("RH v2", ms.rh2))
        if ms.lh2 is not None:
            checks.append(("LH v6", ms.lh2))
        for label, evs in checks:
            total = sum(ev.duration for ev in evs if not ev.is_grace)
            if total != ms.expected_dur:
                raise ValueError(
                    f"{title} measure {idx} ({label}): duration {total} != expected {ms.expected_dur}"
                )

    root = ET.Element("score-partwise", version="4.0")

    work = ET.SubElement(root, "work")
    ET.SubElement(work, "work-title").text = title

    ident = ET.SubElement(root, "identification")
    ET.SubElement(ident, "creator", type="composer").text = composer
    encoding = ET.SubElement(ident, "encoding")
    ET.SubElement(encoding, "software").text = "Carulli Op.32 Piano MusicXML Generator"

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
    ).text = composer

    part_list = ET.SubElement(root, "part-list")
    sp = ET.SubElement(part_list, "score-part", id="P1")
    ET.SubElement(sp, "part-name", {"print-object": "no"}).text = "Piano"
    ET.SubElement(sp, "part-abbreviation", {"print-object": "no"}).text = "Pno."
    si = ET.SubElement(sp, "score-instrument", id="P1-I1")
    ET.SubElement(si, "instrument-name").text = "Piano"
    ET.SubElement(si, "instrument-sound").text = "keyboard.piano"
    mi = ET.SubElement(sp, "midi-instrument", id="P1-I1")
    ET.SubElement(mi, "midi-channel").text = "1"
    ET.SubElement(mi, "midi-program").text = "1"

    part = ET.SubElement(root, "part", id="P1")

    display_num = 0
    for idx, ms in enumerate(measures):
        m_attrs: Dict[str, str] = {}
        if ms.implicit:
            m_attrs["implicit"] = "yes"
            m_attrs["number"] = "0"
        else:
            display_num += 1
            m_attrs["number"] = str(display_num)

        m_el = ET.SubElement(part, "measure", m_attrs)

        if idx == 0:
            attrs = ET.SubElement(m_el, "attributes")
            ET.SubElement(attrs, "divisions").text = str(DIVISIONS)
            key_el = ET.SubElement(attrs, "key")
            ET.SubElement(key_el, "fifths").text = str(key_fifths)
            time_el = ET.SubElement(attrs, "time")
            ET.SubElement(time_el, "beats").text = "3"
            ET.SubElement(time_el, "beat-type").text = "4"
            ET.SubElement(attrs, "staves").text = "2"
            clef1 = ET.SubElement(attrs, "clef", number="1")
            ET.SubElement(clef1, "sign").text = "G"
            ET.SubElement(clef1, "line").text = "2"
            clef2 = ET.SubElement(attrs, "clef", number="2")
            ET.SubElement(clef2, "sign").text = "F"
            ET.SubElement(clef2, "line").text = "4"

        if ms.new_page:
            ET.SubElement(m_el, "print", {"new-page": "yes"})
        elif ms.new_system:
            ET.SubElement(m_el, "print", {"new-system": "yes"})

        if ms.left_repeat:
            bl = ET.SubElement(m_el, "barline", location="left")
            ET.SubElement(bl, "bar-style").text = "heavy-light"
            ET.SubElement(bl, "repeat", direction="forward")

        bar_state: Dict[Tuple[int, str, int], int] = {}

        rh_stem = "up" if ms.rh2 is not None else None
        for ev in ms.rh:
            _emit_note_event(
                m_el, ev, voice=1, staff=1, key_fifths=key_fifths, bar_state=bar_state, default_stem=rh_stem
            )

        if ms.rh2 is not None:
            bk = ET.SubElement(m_el, "backup")
            ET.SubElement(bk, "duration").text = str(ms.expected_dur)
            for ev in ms.rh2:
                _emit_note_event(
                    m_el, ev, voice=2, staff=1, key_fifths=key_fifths, bar_state=bar_state, default_stem="down"
                )

        bk_lh = ET.SubElement(m_el, "backup")
        ET.SubElement(bk_lh, "duration").text = str(ms.expected_dur)
        lh_stem = "up" if ms.lh2 is not None else None
        for ev in ms.lh:
            _emit_note_event(
                m_el, ev, voice=5, staff=2, key_fifths=key_fifths, bar_state=bar_state, default_stem=lh_stem
            )

        if ms.lh2 is not None:
            bk_lh2 = ET.SubElement(m_el, "backup")
            ET.SubElement(bk_lh2, "duration").text = str(ms.expected_dur)
            for ev in ms.lh2:
                _emit_note_event(
                    m_el, ev, voice=6, staff=2, key_fifths=key_fifths, bar_state=bar_state, default_stem="down"
                )

        if ms.right_repeat:
            bl = ET.SubElement(m_el, "barline", location="right")
            ET.SubElement(bl, "bar-style").text = "light-heavy"
            ET.SubElement(bl, "repeat", direction="backward")
        elif ms.right_final:
            bl = ET.SubElement(m_el, "barline", location="right")
            ET.SubElement(bl, "bar-style").text = "light-heavy"
        elif ms.right_double:
            bl = ET.SubElement(m_el, "barline", location="right")
            ET.SubElement(bl, "bar-style").text = "light-light"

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
    return len(measures)


# ===========================================================================
# WALTZ 1 PIANO — 1er Walze (G major, 1 sharp)
# ===========================================================================

def build_piano_waltz1() -> List[MeasureSpec]:
    def a_block(last_bar: MeasureSpec) -> List[MeasureSpec]:
        m1 = m([wrest()], [wrest()])
        m2 = m([rest(4), rest(4)] + beamed([("B5", 2, {"dynamic": "f"}), ("G5", 2, {})]), [wrest()])
        m3 = m(
            beamed([("F#5", 2, {}), ("G5", 2, {}), ("A5", 2, {}), ("B5", 2, {}), ("C6", 2, {}), ("D6", 2, {})], slur_all=True),
            [chord(["A3", "C4", "D4"], 4)] * 3,
        )
        m4 = m([n("B5", 4), n("G5", 4), rest(4)], [chord(["G3", "B3", "D4"], 4), chord(["G3", "B3", "D4"], 4), rest(4)])
        m5 = m([wrest()], [wrest()])
        m6 = m([rest(4), rest(4)] + beamed([("B5", 2, {"dynamic": "f"}), ("G5", 2, {})]), [wrest()])
        m7 = m(
            beamed([("F#5", 2, {}), ("G5", 2, {}), ("A5", 2, {}), ("B5", 2, {}), ("C6", 2, {}), ("A5", 2, {})], slur_all=True),
            [chord(["D3", "F#3", "A3", "C4"], 4)] * 3,
        )
        return [m1, m2, m3, m4, m5, m6, m7, last_bar]

    def b_first4(dyn: Optional[str] = None) -> List[MeasureSpec]:
        b1 = m(
            [rest(4), rest(4)] + beamed([("C#5", 2, {}), ("D5", 2, {})], slur_all=True),
            beamed([(["F#3", "A3"], 2, {"dynamic": dyn}), ("D4", 2, {}), (["F#3", "A3"], 2, {}), ("D4", 2, {}), (["F#3", "A3"], 2, {}), ("D4", 2, {})]),
        )
        b2 = m(
            beamed([("G5", 2, {"slur_start": True}), ("B5", 2, {})]) + [n("D5", 4, slur_stop=True), rest(4)],
            beamed([(["G3", "B3"], 2, {}), ("D4", 2, {}), (["G3", "B3"], 2, {}), ("D4", 2, {}), (["G3", "B3"], 2, {}), ("D4", 2, {})]),
        )
        b3 = m(
            [rest(4), rest(4)] + beamed([("C#5", 2, {}), ("D5", 2, {})], slur_all=True),
            beamed([(["F#3", "A3"], 2, {}), ("D4", 2, {}), (["F#3", "A3"], 2, {}), ("D4", 2, {}), (["F#3", "A3"], 2, {}), ("D4", 2, {})]),
        )
        b4 = m(
            beamed([("G5", 2, {"slur_start": True}), ("B5", 2, {})]) + [n("D5", 4, slur_stop=True), rest(4)],
            beamed([(["G3", "B3"], 2, {}), ("D4", 2, {})]) + [chord(["G3", "B3"], 4), rest(4)],
        )
        return [b1, b2, b3, b4]

    def b_block(last_bar: MeasureSpec, dyn: Optional[str] = "p") -> List[MeasureSpec]:
        return b_first4(dyn) + a_block(last_bar)[4:]

    def c_m1(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            beamed([("B5", 2, {"slur_start": True}), ("A5", 2, {}), ("G5", 2, {}), ("F#5", 2, {})]) + [n("E5", 4, slur_stop=True)],
            [n("E3", 4, dynamic=dyn), chord(["G3", "B3"], 4), chord(["G3", "B3"], 4)],
        )

    def c_m2() -> MeasureSpec:
        return m(
            beamed([("C6", 2, {"slur_start": True}), ("B5", 2, {}), ("A5", 2, {}), ("G5", 2, {})]) + [n("F#5", 4, slur_stop=True)],
            [n("E3", 4), chord(["A3", "C4"], 4), chord(["A3", "C4"], 4)],
        )

    def c_m3(dyn: Optional[str] = "f") -> MeasureSpec:
        return m(
            beamed([("D#5", 2, {"dynamic": dyn}), ("E5", 2, {}), ("F#5", 2, {}), ("G5", 2, {}), ("A5", 2, {}), ("F#5", 2, {})], slur_all=True),
            beamed([("B2", 2, {}), ("B3", 2, {}), ("B2", 2, {}), ("B3", 2, {}), ("B2", 2, {}), ("B3", 2, {})]),
        )

    def c_m4() -> MeasureSpec:
        return m(
            [grace("A5")] + beamed([("G5", 2, {"slur_start": True}), ("F#5", 2, {}), ("G5", 2, {}), ("A5", 2, {})]) + [n("B5", 4, slur_stop=True)],
            [chord(["E3", "G3", "B3"], 4)] * 3,
        )

    def c2_m1(dyn: Optional[str] = None) -> MeasureSpec:
        return m([wrest()], [n("D#3", 4, dynamic=dyn), n("B2", 4), n("D#3", 4)])

    def c2_m2() -> MeasureSpec:
        return m([wrest()], [n("E3", 4), n("G3", 4), n("B3", 4)])

    def d1_m1() -> MeasureSpec:
        return m(
            beamed([("C5", 3, {"trill": True}), ("B4", 1, {}), ("C5", 2, {}), ("G4", 2, {}), ("E5", 2, {}), ("C5", 2, {})]),
            [n("C3", 4), chord(["E3", "G3"], 4), chord(["E3", "G3"], 4)],
        )

    def d1_m2() -> MeasureSpec:
        return m(
            beamed([("A5", 3, {"trill": True}), ("G#5", 1, {}), ("A5", 2, {}), ("F♮5", 2, {}), ("C6", 2, {}), ("A5", 2, {})]),
            [n("C3", 4), chord(["F♮3", "A3"], 4), chord(["F3", "A3"], 4)],
        )

    def d1_m3() -> MeasureSpec:
        return m(
            beamed([("E5", 2, {}), ("G5", 2, {}), ("C5", 2, {}), ("E5", 2, {}), ("D5", 2, {}), ("C#5", 2, {})]),
            [n("C3", 4), chord(["E3", "G3"], 4), chord(["E3", "G3"], 4)],
        )

    def d1_m4() -> MeasureSpec:
        return m(
            beamed([("D5", 2, {}), ("C♮5", 2, {}), ("B4", 2, {}), ("A4", 2, {})]) + [n("G4", 4)],
            [n("G2", 4), chord(["B2", "D3", "G3"], 4), chord(["B2", "D3", "G3"], 4)],
        )

    def d1_m7() -> MeasureSpec:
        return m(
            beamed([("E5", 2, {}), ("G5", 2, {}), ("C5", 2, {}), ("E5", 2, {}), ("D5", 2, {}), ("B4", 2, {})]),
            [n("C3", 4), chord(["E3", "G3"], 4), chord(["G2", "B2", "D3", "F♮3"], 4)],
        )

    def d2_m1(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            [n("G5", 12, trill=True, slur_start=True)],
            [rest(8), rest(4)],  # LH rests first, moving into B3-G3 on beat 3
            rh2=beamed([("F♮4", 2, {"dynamic": dyn}), ("E4", 2, {}), ("D4", 2, {}), ("C4", 2, {})]) + [rest(4, hidden=True)],
        )

    def d2_m1_clean(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            [n("G5", 12, trill=True, slur_start=True)],
            [rest(8)] + beamed([("B3", 2, {}), ("G3", 2, {})]),
            rh2=beamed([("F♮4", 2, {"dynamic": dyn}), ("E4", 2, {}), ("D4", 2, {}), ("C4", 2, {})]) + [rest(4, hidden=True)],
        )

    def d2_m2_clean() -> MeasureSpec:
        return m(
            [n("G5", 12, trill=True, slur_stop=True)],
            [wrest()],
            rh2=beamed([("C4", 2, {}), ("D4", 2, {}), ("E4", 2, {}), ("F♮4", 2, {})]) + [n("G4", 4)],
        )

    def d2_m3() -> MeasureSpec:
        return m(
            beamed([("B4", 2, {"dynamic": "f"}), ("C5", 2, {}), ("D5", 2, {}), ("E5", 2, {}), ("F♮5", 2, {}), ("D5", 2, {})], slur_all=True),
            beamed([("G2", 2, {}), ("G3", 2, {}), ("G2", 2, {}), ("G3", 2, {}), ("G2", 2, {}), ("G3", 2, {})]),
        )

    def d2_m4() -> MeasureSpec:
        return m(
            [grace("F♮5")] + beamed([("E5", 2, {}), ("D5", 2, {}), ("E5", 2, {}), ("F♮5", 2, {})]) + [n("G5", 4)],
            [chord(["C3", "E3", "G3"], 4)] * 3,
        )

    a8_rep = m([n("G5", 4), rest(4)], [chord(["G3", "B3", "D4"], 4), rest(4)], dur=8, right_repeat=True)
    a8_full = m([n("G5", 4), rest(4), rest(4)], [chord(["G3", "B3", "D4"], 4), rest(4), rest(4)])
    a8_plain = m([n("G5", 4), rest(4)], [chord(["G3", "B3", "D4"], 4), rest(4)], dur=8)
    a8_final = m([n("G5", 4), rest(4), rest(4)], [chord(["G3", "B3", "D4"], 4), rest(4), rest(4)], right_final=True)

    ms: List[MeasureSpec] = []
    # 1. Section A (:||:) [0..8]
    ms.append(m([rest(4)], [rest(4)], dur=4, implicit=True))
    ms.extend(a_block(a8_rep))

    # 2. Section B (:||:) [9..17]
    ms.append(m([rest(4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend(b_block(a8_rep, dyn="p"))

    # 3. Section C1 (:||:) [18..26]
    ms.append(m([n("B5", 4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend([
        c_m1("p"), c_m2(), c_m3("f"), c_m4(),
        c_m1("p"), c_m2(), c_m3("f"),
        m([n("G5", 4), rest(4)], [chord(["E3", "G3", "B3"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # 4. Section C2 (:||) [27..35]
    ms.append(m([rest(4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend([
        c2_m1("p"), c2_m2(), c_m3("f"), c_m4(),
        c2_m1("p"), c2_m2(), c_m3("f"),
        m([n("G5", 4), rest(4)], [chord(["E3", "G3", "B3"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # 5. Return A + B [36..52]
    ms.append(m([rest(4)], [rest(4)], dur=4))
    ms.extend(a_block(a8_full))
    ms.extend(b_block(a8_plain, dyn="p"))

    # 6. Section D1 (C major, :||:) [53..61]
    ms.append(m([n("G4", 4, dynamic="f")], [rest(4)], dur=4, left_repeat=True))
    ms.extend([
        d1_m1(), d1_m2(), d1_m3(), d1_m4(),
        d1_m1(), d1_m2(), d1_m7(),
        m([n("C5", 4), rest(4)], [chord(["C3", "E3", "G3"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # 7. Section D2 (C major, :||) [62..70]
    ms.append(m([n("G4", 4, dynamic="mf")], [rest(4)], dur=4, left_repeat=True))
    ms.extend([
        d2_m1_clean(None), d2_m2_clean(), d2_m3(), d2_m4(),
        d2_m1_clean("mf"), d2_m2_clean(), d2_m3(),
        m([n("C5", 4), rest(4)], [chord(["C3", "E3", "G3"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # 8. Final Return A + B [71..87]
    ms.append(m([rest(4)], [rest(4)], dur=4))
    ms.extend(a_block(a8_full))
    ms.extend(b_block(a8_final, dyn="p"))

    return apply_breaks(
        ms,
        system_starts=[5, 9, 14, 18, 23, 32, 36, 41, 45, 49, 58, 62, 67, 76, 80, 84],
        page_starts=[27, 53, 71],
    )


# ===========================================================================
# WALTZ 2 PIANO — 2e Walze (D major, 2 sharps)
# ===========================================================================

def build_piano_waltz2() -> List[MeasureSpec]:
    def a_lh_bar(bass: List[str], ch: List[str]) -> MeasureSpec:
        return m(
            [wrest()],
            [rest(4), chord(ch, 4), chord(ch, 4)],
            lh2=[chord(bass, 4), rest(4, hidden=True), rest(4, hidden=True)],
        )

    def a_block(last_bar: MeasureSpec) -> List[MeasureSpec]:
        return [
            a_lh_bar(["D2", "D3"], ["F#3", "A3"]),
            a_lh_bar(["D2", "D3"], ["F#3", "A3"]),
            a_lh_bar(["D2", "D3"], ["F#3", "A3"]),
            a_lh_bar(["C#2", "C#3"], ["E3", "A3"]),
            a_lh_bar(["D2", "D3"], ["F#3", "A3"]),
            a_lh_bar(["D2", "D3"], ["F#3", "A3"]),
            m([rest(4), chord(["B3", "D4"], 4), chord(["B3", "D4"], 4)], [chord(["E2", "E3"], 4), rest(4), rest(4)]),
            last_bar,
        ]

    def b_block(last_bar: MeasureSpec) -> List[MeasureSpec]:
        b1 = m(
            [grace("A5")] + beamed([("G5", 2, {}), ("F#5", 2, {}), ("G5", 2, {}), ("E5", 2, {}), ("C#5", 2, {}), ("E5", 2, {})]),
            [n("A2", 4), chord(["G3", "A3"], 4), chord(["G3", "A3"], 4)],
        )
        b2 = m(
            [grace("E5")] + beamed([("D5", 2, {}), ("C#5", 2, {}), ("D5", 2, {}), ("F#5", 2, {}), ("A5", 2, {}), ("D6", 2, {})]),
            [n("D3", 4), chord(["F#3", "A3"], 4), chord(["F#3", "A3"], 4)],
        )
        b3 = m(
            beamed([("D6", 2, {}), ("C#6", 2, {})]) + [grace("C#6")] + beamed([("B5", 2, {}), ("A5", 2, {}), ("B5", 2, {}), ("C#6", 2, {})]),
            [n("A2", 4), chord(["E3", "G3"], 4), chord(["E3", "G3"], 4)],
        )
        b4 = m(
            beamed([("D6", 2, {}), ("C#6", 2, {}), ("B5", 2, {}), ("A5", 2, {}), ("G5", 2, {}), ("F#5", 2, {})]),
            [n("D3", 4), chord(["F#3", "A3"], 4), chord(["F#3", "A3"], 4)],
        )
        b6 = m(
            beamed([("D5", 2, {}), ("F#5", 2, {}), ("A5", 2, {}), ("D6", 2, {}), ("C#6", 2, {}), ("B5", 2, {})]),
            [n("D3", 4), chord(["F#3", "A3"], 4), chord(["F#3", "A3"], 4)],
        )
        b7 = m(
            beamed([("A5", 2, {}), ("G#5", 2, {}), ("G♮5", 2, {}), ("E5", 2, {}), ("C#5", 2, {}), ("E5", 2, {})]),
            [n("A2", 4), chord(["E3", "A3"], 4), chord(["E3", "A3"], 4)],
        )
        return [b1, b2, b3, b4, b1, b6, b7, last_bar]

    def c1_block() -> List[MeasureSpec]:
        return [
            m([rest(4), chord(["A3", "C#4"], 4, dynamic="p"), chord(["A3", "C#4"], 4)], [n("A3", 4), rest(4), rest(4)]),
            m([rest(4), chord(["B3", "D4", "E4"], 4), chord(["B3", "D4", "E4"], 4)], [n("G#3", 4), rest(4), rest(4)]),
            m([rest(4), chord(["A3", "C#4"], 4), chord(["A3", "C#4"], 4)], [n("A3", 4), rest(4), rest(4)]),
            m([rest(4), chord(["G#3", "B3", "E4"], 4), chord(["G#3", "B3", "E4"], 4)], [n("E3", 4), rest(4), rest(4)]),
            m([rest(4), chord(["A3", "E4"], 4), chord(["A#3", "E4"], 4)], [n("A2", 4), rest(4), rest(4)]),
            m([rest(4), chord(["B3", "D4"], 4), chord(["B3", "D4"], 4)], [n("B2", 4), rest(4), rest(4)]),
            m([rest(4), chord(["A3", "C#4"], 4), chord(["B3", "D4"], 4)], [n("E3", 4), rest(4), n("E2", 4)]),
            m([chord(["A3", "C#4"], 4), rest(4)], [n("A2", 4), rest(4)], dur=8, right_repeat=True),
        ]

    def c2_m1(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            beamed([("D5", 2, {"dynamic": dyn}), ("C#5", 2, {}), ("B4", 2, {}), ("A4", 2, {}), ("G#4", 2, {}), ("B4", 2, {})]),
            beamed([(["G#3", "B3"], 2, {}), ("E4", 2, {}), (["G#3", "B3"], 2, {}), ("E4", 2, {}), (["G#3", "B3"], 2, {}), ("E4", 2, {})]),
        )

    def c2_m2() -> MeasureSpec:
        return m(
            beamed([("A4", 2, {}), ("B4", 2, {}), ("C#5", 2, {}), ("D5", 2, {}), ("E5", 2, {}), ("A5", 2, {})]),
            beamed([(["A3", "C#4"], 2, {}), ("E4", 2, {}), (["A3", "C#4"], 2, {}), ("E4", 2, {}), (["A3", "C#4"], 2, {}), ("E4", 2, {})]),
        )

    def c2_m3() -> MeasureSpec:
        return m(
            beamed([("A5", 2, {}), ("G#5", 2, {})]) + [grace("A5")] + beamed([("F#5", 2, {}), ("E5", 2, {}), ("F#5", 2, {}), ("G#5", 2, {})]),
            beamed([("E3", 2, {}), ("E4", 2, {}), (["B3", "D4"], 2, {}), ("E4", 2, {}), (["B3", "D4"], 2, {}), ("E4", 2, {})]),
        )

    def c2_m4() -> MeasureSpec:
        return m(
            beamed([("A5", 3, {}), ("C#6", 1, {})]) + [n("E5", 4), n("E5", 4)],
            beamed([(["A3", "C#4"], 2, {}), ("E4", 2, {}), (["A3", "C#4"], 2, {}), ("E4", 2, {}), (["A3", "C#4"], 2, {}), ("E4", 2, {})]),
        )

    def d1_block() -> List[MeasureSpec]:
        d1 = m([rest(4), chord(["B3", "D4"], 4), chord(["B3", "D4"], 4)], [n("G3", 4), rest(4), rest(4)])
        d2 = m(
            [rest(4), n("D4", 4), n("D4", 4)],
            [rest(4), chord(["A3", "C♮4"], 4), chord(["A3", "C4"], 4)],
            lh2=[n("F#3", 4), rest(4, hidden=True), rest(4, hidden=True)],
        )
        d4 = m([rest(4), chord(["A3", "D4"], 4), chord(["A3", "D4"], 4)], [chord(["D3", "F#3"], 4), rest(4), rest(4)])
        d7 = m([rest(4), chord(["B3", "D4"], 4), chord(["A3", "C♮4"], 4)], [n("G3", 4), rest(4), chord(["D3", "F#3"], 4)])
        d8 = m([chord(["B3", "D4"], 4), rest(4)], [chord(["G2", "G3"], 4), rest(4)], dur=8, right_repeat=True)
        return [d1, d2, d1, d4, d1, d2, d7, d8]

    def d2_block() -> List[MeasureSpec]:
        m1 = m(
            beamed([("B5", 2, {}), ("B5", 1, {"slur_start": True}), ("C♮6", 1, {"slur_stop": True}), ("B5", 2, {}), ("C6", 2, {}), ("B5", 2, {}), ("A5", 2, {})]),
            [n("D#3", 4), chord(["F#3", "B3"], 4), chord(["F#3", "B3"], 4)],
        )
        m2 = m(
            beamed([("A5", 2, {"slur_start": True}), ("G5", 2, {}), ("F#5", 2, {}), ("G5", 2, {"slur_stop": True})]) + [n("E5", 4)],
            [n("E3", 4), chord(["G3", "B3"], 4), chord(["G3", "B3"], 4)],
        )
        m3 = m(
            beamed([("A5", 2, {}), ("A5", 1, {"slur_start": True}), ("B5", 1, {"slur_stop": True}), ("A5", 2, {}), ("B5", 2, {}), ("A5", 2, {}), ("G5", 2, {})]),
            [n("C#3", 4), chord(["E3", "A3"], 4), chord(["E3", "A3"], 4)],
        )
        m4 = m(
            beamed([("G5", 2, {"slur_start": True}), ("F#5", 2, {}), ("E5", 2, {}), ("F#5", 2, {"slur_stop": True})]) + [n("D5", 4)],
            [n("D3", 4), chord(["F#3", "A3"], 4), chord(["F#3", "A3"], 4)],
        )
        m5 = m(
            beamed([
                ("C♮6", 2, {"dynamic": "rf"}), ("C6", 1, {"slur_start": True}), ("B5", 1, {"slur_stop": True}),
                ("A5", 2, {}), ("A5", 1, {"slur_start": True}), ("G5", 1, {"slur_stop": True}),
                ("F#5", 2, {}), ("D5", 2, {}),
            ]),
            [n("F#3", 4), chord(["A3", "D4"], 4), chord(["A3", "D4"], 4)],
        )
        m6 = m(
            beamed([
                ("D6", 2, {}), ("D6", 1, {"slur_start": True}), ("C♮6", 1, {"slur_stop": True}),
                ("B5", 2, {}), ("B5", 1, {"slur_start": True}), ("A5", 1, {"slur_stop": True}),
                ("G5", 2, {}), ("E5", 2, {}),
            ]),
            [n("G3", 4), chord(["B3", "D4"], 4), chord(["B3", "D4"], 4)],
        )
        m7 = m(
            beamed([("E5", 2, {}), ("C♮6", 2, {})]) + beamed([("B5", 2, {}), ("G5", 2, {})]) + beamed([("A5", 2, {}), ("F#5", 2, {})]),
            [chord(["C♮3", "E3", "G3"], 4), chord(["D3", "G3", "B3"], 4), chord(["D3", "F#3", "A3"], 4)],
        )
        m8 = m([n("G5", 4), rest(4)], [chord(["G2", "B2", "D3", "G3"], 4), rest(4)], dur=8, right_repeat=True)
        return [m1, m2, m3, m4, m5, m6, m7, m8]

    a8_rep = m([chord(["A3", "C#4"], 4), rest(4)], [n("A2", 4), rest(4)], dur=8, right_repeat=True)
    a8_to_b = m([chord(["A3", "C#4"], 4), rest(4), n("A4", 4)], [n("A2", 4), rest(4), rest(4)])
    b8_rep = m([n("D5", 4), rest(4)], [chord(["D3", "F#3", "A3"], 4), rest(4)], dur=8, right_repeat=True)
    b8_plain = m([n("D5", 4), rest(4)], [chord(["D3", "F#3", "A3"], 4), rest(4)], dur=8)
    b8_final = m([n("D5", 4), rest(4), rest(4)], [chord(["D3", "F#3", "A3"], 4), rest(4), rest(4)], right_final=True)

    ms: List[MeasureSpec] = []
    # 1. Section A (:||:) [0..8]
    ms.append(m([rest(4)], [rest(4)], dur=4, implicit=True))
    ms.extend(a_block(a8_rep))

    # 2. Section B (:||:) [9..17]
    ms.append(m([n("A4", 4, dynamic="f")], [rest(4)], dur=4, left_repeat=True))
    ms.extend(b_block(b8_rep))

    # 3. Section C1 (:||:) [18..26]
    ms.append(m([rest(4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend(c1_block())

    # 4. Section C2 (:||) [27..35]
    ms.append(m([n("E5", 4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend([
        c2_m1("f"), c2_m2(), c2_m3(), c2_m4(),
        c2_m1(None), c2_m2(), c2_m3(),
        m([n("A5", 4), rest(4)], [chord(["A3", "C#4", "E4"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # 5. Return A + B [36..52]
    ms.append(m([rest(4)], [rest(4)], dur=4))
    ms.extend(a_block(a8_to_b))
    ms.extend(b_block(b8_plain))

    # 6. Section D1 (G major, :||:) [53..61]
    ms.append(m([rest(4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend(d1_block())

    # 7. Section D2 (G major, :||) [62..70]
    ms.append(m([n("B5", 4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend(d2_block())

    # 8. Final Return A + B [71..87]
    ms.append(m([rest(4)], [rest(4)], dur=4))
    a_fin = a_block(a8_to_b)
    a_fin[0].lh[1].dynamic = "p"
    ms.extend(a_fin)
    ms.extend(b_block(b8_final))

    return apply_breaks(
        ms,
        system_starts=[9, 14, 18, 27, 32, 45, 49, 53, 67, 71, 80, 84],
        page_starts=[36, 62],
    )


# ===========================================================================
# WALTZ 3 PIANO — 3e Walze (A major, 3 sharps)
# ===========================================================================

def build_piano_waltz3() -> List[MeasureSpec]:
    def a_pu(dyn: Optional[str] = None) -> List[NoteEvent]:
        return [grace("B4")] + beamed([("A4", 2, {"dynamic": dyn}), ("G#4", 2, {})])

    def a_block(last_bar: MeasureSpec) -> List[MeasureSpec]:
        a1 = m(
            beamed([("A4", 2, {}), ("C#5", 2, {})]) + [n("E5", 4, accent=True), grace("G#5")] + beamed([("F#5", 2, {}), ("E#5", 2, {})]),
            [chord(["A1", "A2"], 4, dynamic="f"), chord(["A3", "C#4", "E4"], 4, dynamic="p"), chord(["A3", "C#4", "E4"], 4)],
        )
        a2 = m(
            beamed([("F#5", 2, {}), ("A5", 2, {})]) + [n("C#6", 4, accent=True)] + beamed([("B5", 2, {}), ("A5", 2, {})]),
            [chord(["A3", "C#4", "E4"], 4)] * 3,
        )
        a3 = m(
            beamed([("G#5", 2, {}), ("B5", 2, {})], slur_all=True)
            + beamed([("E5", 2, {}), ("G#5", 2, {})], slur_all=True)
            + beamed([("D5", 2, {}), ("F#5", 2, {})], slur_all=True),
            [chord(["B3", "D4", "E4"], 4)] * 3,
        )
        a4 = m(
            [n("E5", 4, slur_start=True), n("C#5", 4, slur_stop=True), grace("B4")] + beamed([("A4", 2, {}), ("G#4", 2, {})]),
            [chord(["A3", "C#4", "E4"], 4)] * 3,
        )
        a7 = m(
            beamed([("G#5", 2, {}), ("F#5", 2, {}), ("E5", 2, {}), ("D#5", 2, {}), ("D♮5", 2, {}), ("B4", 2, {})], slur_all=True),
            [chord(["E3", "G#3", "B3", "E4"], 4)] * 3,
        )
        return [a1, a2, a3, a4, a1, a2, a7, last_bar]

    def b_block() -> List[MeasureSpec]:
        b1 = m([rest(4), chord(["G#3", "D4"], 4, dynamic="p"), chord(["G#3", "D4"], 4)], [chord(["E2", "E3"], 4), rest(4), rest(4)])
        b2 = m([rest(4), chord(["A3", "C#4"], 4), chord(["A3", "C#4"], 4)], [chord(["E2", "E3"], 4), rest(4), rest(4)])
        b3 = m([rest(4), chord(["G#3", "D4"], 4), chord(["G#3", "D4"], 4)], [chord(["E2", "E3"], 4), rest(4), rest(4)])
        b7 = m(
            [wrest()],
            [rest(4), chord(["F#3", "A3"], 4), chord(["F#3", "A3"], 4)],
            lh2=[chord(["B1", "B2"], 4), rest(4, hidden=True), rest(4, hidden=True)],
        )
        b8 = m(
            [rest(4), rest(4)] + a_pu(),
            [chord(["E2", "E3", "G#3"], 4), rest(4), rest(4)],
        )
        return [b1, b2, b3, b2, b3, b2, b7, b8]

    def c1_block() -> List[MeasureSpec]:
        c1 = m([rest(4), chord(["G#3", "B3", "E4"], 4, dynamic="p"), chord(["G#3", "B3", "E4"], 4)], [chord(["E2", "E3"], 4), rest(4), rest(4)])
        c2 = m(
            [rest(4), n("D#4", 4), n("D#4", 4)],
            [rest(4), chord(["F#3", "B3"], 4), chord(["F#3", "B3"], 4)],
            lh2=[chord(["B1", "B2"], 4), rest(4, hidden=True), rest(4, hidden=True)],
        )
        c3 = m([rest(4), chord(["G#3", "B3", "E4"], 4), chord(["G#3", "B3", "E4"], 4)], [chord(["E2", "E3"], 4), rest(4), rest(4)])
        c4 = m(
            [wrest()],
            [chord(["D#3", "F#3", "B3"], 4), chord(["D#3", "F#3", "B3"], 4), rest(4)],
            lh2=[chord(["B1", "B2"], 4), chord(["B1", "B2"], 4), rest(4, hidden=True)],
        )
        c7 = m(
            [rest(4), chord(["G#3", "B3", "E4"], 4), n("D#4", 4)],
            [rest(4), rest(4), chord(["F#3", "B3"], 4)],
            lh2=[chord(["E2", "E3"], 4), rest(4, hidden=True), chord(["B1", "B2"], 4)],
        )
        c8 = m([chord(["G#3", "B3", "E4"], 4), rest(4)], [chord(["E2", "E3"], 4), rest(4)], dur=8, right_repeat=True)
        return [c1, c2, c3, c4, c3, c2, c7, c8]

    def c2_pu() -> List[NoteEvent]:
        return [grace("D#5")] + beamed([("C#5", 2, {}), ("B4", 2, {})])

    def c2_first8() -> List[MeasureSpec]:
        m1 = m(
            beamed([("A5", 2, {"dynamic": "f"}), ("F#5", 2, {}), ("D#5", 2, {}), ("C#5", 2, {}), ("B4", 2, {}), ("C#5", 2, {})]),
            [chord(["D#3", "F#3", "B3"], 4)] * 3,
        )
        m2 = m(
            beamed([("B4", 2, {}), ("E5", 2, {}), ("G#4", 2, {}), ("B4", 2, {}), ("E5", 2, {}), ("G#5", 2, {})]),
            [chord(["E3", "G#3", "B3"], 4)] * 3,
        )
        m3 = m(
            beamed([("F#5", 2, {}), ("A5", 2, {})], slur_all=True)
            + beamed([("D#5", 2, {}), ("F#5", 2, {})], slur_all=True)
            + beamed([("A4", 2, {}), ("D#5", 2, {})]),
            [chord(["F#3", "A3", "B3"], 4), chord(["F#3", "A3", "B3"], 4), chord(["D#3", "A3", "B3"], 4)],
        )
        m4 = m(
            beamed([("G#4", 2, {}), ("B4", 2, {})]) + [n("E4", 4)] + c2_pu(),
            [chord(["E3", "G#3", "B3"], 4)] * 3,
        )
        m5 = m(
            beamed([("A5", 2, {}), ("F#5", 2, {}), ("D#5", 2, {}), ("C#5", 2, {}), ("B4", 2, {}), ("C#5", 2, {})]),
            [chord(["D#3", "F#3", "B3"], 4)] * 3,
        )
        m7 = m(
            [n("F#5", 4)] + beamed([("D#5", 2, {}), ("C#5", 2, {}), ("B4", 2, {}), ("A#4", 2, {})]),
            [chord(["F#3", "A#3", "C#4", "E4"], 4)] * 3,
        )
        m8 = m([n("B4", 4), rest(4), rest(4)], [chord(["D#3", "F#3", "B3"], 4), rest(4), rest(4)])
        return [m1, m2, m3, m4, m5, m2, m7, m8]

    def d1_block() -> List[MeasureSpec]:
        d1 = m(
            [wrest()],
            [rest(4), chord(["F#3", "A3"], 4), chord(["F#3", "A3"], 4)],
            lh2=[chord(["D2", "D3"], 4), rest(4, hidden=True), rest(4, hidden=True)],
        )
        d1_p = m(
            [wrest()],
            [rest(4), chord(["F#3", "A3"], 4, dynamic="p"), chord(["F#3", "A3"], 4)],
            lh2=[chord(["D2", "D3"], 4), rest(4, hidden=True), rest(4, hidden=True)],
        )
        d3 = m(
            [wrest()],
            [rest(4), chord(["G♮3", "C#4"], 4), chord(["G3", "C#4"], 4)],
            lh2=[n("A2", 4), rest(4, hidden=True), rest(4, hidden=True)],
        )
        d4 = m(
            [rest(4), n("D4", 4), n("D4", 4)],
            [rest(4), n("F#3", 4), n("F#3", 4)],
            lh2=[chord(["D2", "D3"], 4), rest(4, hidden=True), rest(4, hidden=True)],
        )
        d8 = m([n("D4", 4), rest(4)], [chord(["D2", "D3", "F#3"], 4), rest(4)], dur=8, right_repeat=True)
        return [d1_p, d1, d3, d4, d1, d1, d3, d8]

    def d2_first8() -> List[MeasureSpec]:
        m1 = m(
            [rest(4), chord(["F#5", "A#5", "C#6", "F#6"], 4, dynamic="f"), rest(4)],
            [chord(["F#2", "F#3"], 4, dynamic="f"), rest(4), rest(4)],
        )
        m2 = m(
            [rest(4), chord(["F#5", "B5", "D6", "F#6"], 4), rest(4)],
            [chord(["F#2", "F#3"], 4), rest(4), rest(4)],
        )
        m3 = m(
            [rest(4), chord(["A#3", "C#4"], 4, dynamic="p"), chord(["A#3", "C#4"], 4)],
            [chord(["F#2", "F#3"], 4), rest(4), rest(4)],
        )
        m4 = m(
            [chord(["B3", "D4"], 4), chord(["B3", "D4"], 4), rest(4)],
            [n("B2", 4), n("B2", 4), rest(4)],
        )
        m7 = m(
            [wrest()],
            [rest(4), chord(["E#3", "B3"], 4, dynamic="rf"), chord(["E#3", "B3"], 4)],
            lh2=[n("G♮2", 12)],
        )
        m8 = m(
            [wrest()],
            [chord(["F#3", "A#3"], 4), rest(4), rest(4)],
            lh2=[n("F#2", 4), rest(4, hidden=True), rest(4, hidden=True)],
        )
        return [m1, m2, m3, m4, m1, m2, m7, m8]

    a8_rep = m([n("A4", 4), rest(4)], [chord(["A3", "C#4", "E4"], 4), rest(4)], dur=8, right_repeat=True)
    a8_plain = m([n("A4", 4), rest(4)], [chord(["A3", "C#4", "E4"], 4), rest(4)], dur=8)
    a8_full = m([n("A4", 4), rest(4), rest(4)], [chord(["A3", "C#4", "E4"], 4), rest(4), rest(4)])
    a8_final = m([n("A4", 4), rest(4), rest(4)], [chord(["A3", "C#4", "E4"], 4), rest(4), rest(4)], right_final=True)

    ms: List[MeasureSpec] = []
    # 1. Section A (:||:) [0..8]
    ms.append(m(a_pu("p"), [rest(4)], dur=4, implicit=True))
    ms.extend(a_block(a8_rep))

    # 2. Section B + A (:||:) [9..25]
    ms.append(m([rest(4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend(b_block())
    ms.extend(a_block(a8_rep))

    # 3. Section C1 (E major, :||:) [26..34]
    ms.append(m([rest(4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend(c1_block())

    # 4. Section C2 (16 bars, :||) [35..51]
    ms.append(m(c2_pu(), [rest(4)], dur=4, left_repeat=True))
    ms.extend(c2_first8())
    ms.extend(c1_block())

    # 5. Return A + B + A (no repeats) [52..76]
    ms.append(m(a_pu("p"), [rest(4)], dur=4))
    ms.extend(a_block(a8_full))
    ms.extend(b_block())
    ms.extend(a_block(a8_plain))

    # 6. Section D1 (D major, :||:) [77..85]
    ms.append(m([rest(4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend(d1_block())

    # 7. Section D2 (16 bars, :||) [86..102]
    ms.append(m([rest(4)], [rest(4)], dur=4, left_repeat=True))
    ms.extend(d2_first8())
    ms.extend(d1_block())

    # 8. Final Return A + B + A [103..127]
    ms.append(m(a_pu("mf"), [rest(4)], dur=4))
    ms.extend(a_block(a8_full))
    ms.extend(b_block())
    ms.extend(a_block(a8_final))

    return apply_breaks(
        ms,
        system_starts=[5, 9, 18, 22, 35, 40, 44, 57, 61, 69, 73, 86, 91, 95, 108, 112, 120, 124],
        page_starts=[26, 52, 77, 103],
    )


def main() -> None:
    out_dir = os.path.dirname(os.path.abspath(__file__))
    subtitle = "Trois Walzes pour le Piano et Guitare, Op. 32 — Piano"
    composer = "Ferdinando Carulli"

    specs = [
        ("1er Walze", 1, build_piano_waltz1(), os.path.join(out_dir, "Carulli_Op32_Piano_Waltz1_G_Major.musicxml")),
        ("2e Walze", 2, build_piano_waltz2(), os.path.join(out_dir, "Carulli_Op32_Piano_Waltz2_D_Major.musicxml")),
        ("3e Walze", 3, build_piano_waltz3(), os.path.join(out_dir, "Carulli_Op32_Piano_Waltz3_A_Major.musicxml")),
    ]

    for title, fifths, measures, path in specs:
        count = build_piano_musicxml(
            title=title,
            subtitle=subtitle,
            composer=composer,
            key_fifths=fifths,
            measures=measures,
            out_path=path,
        )
        ET.parse(path)
        print(f"Generated {os.path.basename(path)}: {count} measures (valid XML & beat sums)")


if __name__ == "__main__":
    main()
