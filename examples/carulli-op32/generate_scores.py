#!/usr/bin/env python3
"""Generate and validate MusicXML 4.0 scores for Ferdinando Carulli's
Trois Walzes pour le Piano et Guitare, Op. 32 (Guitare part).

Outputs:
  - Carulli_Op32_Waltz1_G_Major.musicxml
  - Carulli_Op32_Waltz2_D_Major.musicxml
  - Carulli_Op32_Waltz3_A_Major.musicxml
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from xml.dom import minidom

DIVISIONS = 4  # quarter = 4, dotted-8th = 3, 8th = 2, 16th = 1, half = 8

# Key signature accidentals by fifths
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
    rest = token[1:]
    alter = 0
    if rest.startswith("#"):
        alter = 1
        rest = rest[1:]
    elif rest.startswith("♮"):
        alter = 0
        cautionary = True  # explicit natural token forces natural display if needed
        rest = rest[1:]
    elif rest.startswith("b"):
        alter = -1
        rest = rest[1:]
    octave = int(rest)
    return PitchSpec(step=step, alter=alter, octave=octave, cautionary=cautionary)


@dataclass
class NoteEvent:
    pitches: List[PitchSpec]  # empty for rest
    duration: int  # 0 for grace note
    voice: int = 1
    is_grace: bool = False
    beam: Optional[str] = None  # 'begin', 'continue', 'end'
    slur_start: bool = False
    slur_stop: bool = False
    accent: bool = False
    fingering: Optional[str] = None
    dynamic: Optional[str] = None
    hidden: bool = False
    stem: Optional[str] = None  # 'up' or 'down'


def n(
    pitch: str,
    dur: int,
    *,
    voice: int = 1,
    beam: Optional[str] = None,
    slur_start: bool = False,
    slur_stop: bool = False,
    accent: bool = False,
    fingering: Optional[str] = None,
    dynamic: Optional[str] = None,
    stem: Optional[str] = None,
) -> NoteEvent:
    return NoteEvent(
        pitches=[parse_pitch(pitch)],
        duration=dur,
        voice=voice,
        beam=beam,
        slur_start=slur_start,
        slur_stop=slur_stop,
        accent=accent,
        fingering=fingering,
        dynamic=dynamic,
        stem=stem,
    )


def chord(
    pitches: List[str],
    dur: int,
    *,
    voice: int = 1,
    dynamic: Optional[str] = None,
    stem: Optional[str] = None,
) -> NoteEvent:
    return NoteEvent(
        pitches=[parse_pitch(p) for p in pitches],
        duration=dur,
        voice=voice,
        dynamic=dynamic,
        stem=stem,
    )


def rest(dur: int, *, voice: int = 1, hidden: bool = False) -> NoteEvent:
    return NoteEvent(pitches=[], duration=dur, voice=voice, hidden=hidden)


def grace(pitch: str, *, voice: int = 1, slur_start: bool = False) -> NoteEvent:
    return NoteEvent(
        pitches=[parse_pitch(pitch)],
        duration=0,
        voice=voice,
        is_grace=True,
        slur_start=slur_start,
    )


def beamed(
    items: List[Tuple[str, int, dict]],
    *,
    voice: int = 1,
    slur_all: bool = False,
) -> List[NoteEvent]:
    """Build a beamed group from (pitch_str, dur, kwargs) tuples."""
    events: List[NoteEvent] = []
    total = len(items)
    for idx, (p, dur, kw) in enumerate(items):
        b = "begin" if idx == 0 else ("end" if idx == total - 1 else "continue")
        kw_copy = dict(kw)
        if slur_all and idx == 0:
            kw_copy["slur_start"] = True
        if slur_all and idx == total - 1:
            kw_copy["slur_stop"] = True
        events.append(n(p, dur, voice=voice, beam=b, **kw_copy))
    return events


@dataclass
class MeasureSpec:
    v1: List[NoteEvent]
    expected_dur: int = 12
    v2: Optional[List[NoteEvent]] = None
    implicit: bool = False
    left_repeat: bool = False
    right_repeat: bool = False
    right_final: bool = False
    right_double: bool = False
    dynamic: Optional[str] = None
    new_system: bool = False
    new_page: bool = False


def m(
    v1: List[NoteEvent],
    *,
    dur: int = 12,
    v2: Optional[List[NoteEvent]] = None,
    implicit: bool = False,
    left_repeat: bool = False,
    right_repeat: bool = False,
    right_final: bool = False,
    right_double: bool = False,
    dynamic: Optional[str] = None,
    new_system: bool = False,
    new_page: bool = False,
) -> MeasureSpec:
    return MeasureSpec(
        v1=v1,
        expected_dur=dur,
        v2=v2,
        implicit=implicit,
        left_repeat=left_repeat,
        right_repeat=right_repeat,
        right_final=right_final,
        right_double=right_double,
        dynamic=dynamic,
        new_system=new_system,
        new_page=new_page,
    )


def apply_breaks(
    ms: List[MeasureSpec],
    *,
    system_starts: List[int],
    page_starts: List[int],
) -> List[MeasureSpec]:
    """Mark explicit system and page breaks on measure indices."""
    for idx in system_starts:
        ms[idx].new_system = True
    for idx in page_starts:
        ms[idx].new_page = True
        ms[idx].new_system = False
    return ms


def v2_bass(pitch: str, dur: int = 4, total: int = 12) -> List[NoteEvent]:
    """Single bass note on beat 1 in voice 2, padded with hidden spacer rests."""
    evs = [n(pitch, dur, voice=2, stem="down")]
    rem = total - dur
    for d in (8, 4, 2, 1):
        while rem >= d:
            evs.append(rest(d, voice=2, hidden=True))
            rem -= d
    return evs


# ---------------------------------------------------------------------------
# MusicXML Builder + Duration Validator
# ---------------------------------------------------------------------------

def _append_direction_dynamic(measure_el: ET.Element, dyn: str, voice: int = 1) -> None:
    direction = ET.SubElement(measure_el, "direction", placement="below")
    dir_type = ET.SubElement(direction, "direction-type")
    dynamics = ET.SubElement(dir_type, "dynamics")
    ET.SubElement(dynamics, dyn)
    ET.SubElement(direction, "voice").text = str(voice)


def _emit_note_event(
    measure_el: ET.Element,
    ev: NoteEvent,
    key_fifths: int,
    bar_state: Dict[Tuple[str, int], int],
    has_two_voices: bool,
) -> None:
    if ev.dynamic:
        _append_direction_dynamic(measure_el, ev.dynamic, voice=ev.voice)

    if not ev.pitches:
        attrs = {"print-object": "no"} if ev.hidden else {}
        note_el = ET.SubElement(measure_el, "note", attrs)
        ET.SubElement(note_el, "rest")
        ET.SubElement(note_el, "duration").text = str(ev.duration)
        ET.SubElement(note_el, "voice").text = str(ev.voice)
        rtype, dotted = STEP_TO_TYPE[ev.duration]
        ET.SubElement(note_el, "type").text = rtype
        if dotted:
            ET.SubElement(note_el, "dot")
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

        ET.SubElement(note_el, "voice").text = str(ev.voice)

        if ev.is_grace:
            ET.SubElement(note_el, "type").text = "eighth"
        else:
            ntype, dotted = STEP_TO_TYPE[ev.duration]
            ET.SubElement(note_el, "type").text = ntype
            if dotted:
                ET.SubElement(note_el, "dot")

        # Accidental emission tracked per (step, octave)
        default_alter = key_map.get(p.step, 0)
        active_alter = bar_state.get((p.step, p.octave), default_alter)
        should_show_acc = p.alter != active_alter or (
            p.cautionary and (p.step, p.octave) not in bar_state
        )

        if should_show_acc:
            ET.SubElement(note_el, "accidental").text = ALTER_TO_ACCIDENTAL[p.alter]
        bar_state[(p.step, p.octave)] = p.alter

        if idx == 0:
            if ev.stem:
                ET.SubElement(note_el, "stem").text = ev.stem
            elif has_two_voices:
                ET.SubElement(note_el, "stem").text = "up" if ev.voice == 1 else "down"

            if ev.beam and not ev.is_grace:
                b_el = ET.SubElement(note_el, "beam", number="1")
                b_el.text = ev.beam

            if ev.slur_start or ev.slur_stop or ev.accent or ev.fingering:
                notations = ET.SubElement(note_el, "notations")
                if ev.slur_start:
                    ET.SubElement(notations, "slur", type="start", number="1")
                if ev.slur_stop:
                    ET.SubElement(notations, "slur", type="stop", number="1")
                if ev.accent:
                    arts = ET.SubElement(notations, "articulations")
                    ET.SubElement(arts, "accent")
                if ev.fingering:
                    tech = ET.SubElement(notations, "technical")
                    ET.SubElement(tech, "fingering").text = ev.fingering


def build_musicxml(
    *,
    title: str,
    subtitle: str,
    composer: str,
    key_fifths: int,
    measures: List[MeasureSpec],
    out_path: str,
) -> int:
    """Validate measure durations, construct MusicXML 4.0 tree, and write to out_path."""
    # 1. Validate durations strictly
    for idx, ms in enumerate(measures, 1):
        v1_sum = sum(ev.duration for ev in ms.v1 if not ev.is_grace)
        if v1_sum != ms.expected_dur:
            raise ValueError(
                f"{title} measure {idx}: Voice 1 duration {v1_sum} != expected {ms.expected_dur}"
            )
        if ms.v2 is not None:
            v2_sum = sum(ev.duration for ev in ms.v2 if not ev.is_grace)
            if v2_sum != ms.expected_dur:
                raise ValueError(
                    f"{title} measure {idx}: Voice 2 duration {v2_sum} != expected {ms.expected_dur}"
                )

    root = ET.Element("score-partwise", version="4.0")

    work = ET.SubElement(root, "work")
    ET.SubElement(work, "work-title").text = title

    ident = ET.SubElement(root, "identification")
    creator = ET.SubElement(ident, "creator", type="composer")
    creator.text = composer
    encoding = ET.SubElement(ident, "encoding")
    ET.SubElement(encoding, "software").text = "Carulli Op.32 MusicXML Generator"

    # Credits for clean display in MuseScore/Verovio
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
    ET.SubElement(sp, "part-name", {"print-object": "no"}).text = "Guitare"
    ET.SubElement(sp, "part-abbreviation", {"print-object": "no"}).text = "Guit."
    si = ET.SubElement(sp, "score-instrument", id="P1-I1")
    ET.SubElement(si, "instrument-name").text = "Classical Guitar"
    ET.SubElement(si, "instrument-sound").text = "pluck.guitar.nylon-string"
    mi = ET.SubElement(sp, "midi-instrument", id="P1-I1")
    ET.SubElement(mi, "midi-channel").text = "1"
    ET.SubElement(mi, "midi-program").text = "25"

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
            clef_el = ET.SubElement(attrs, "clef")
            ET.SubElement(clef_el, "sign").text = "G"
            ET.SubElement(clef_el, "line").text = "2"
            trans = ET.SubElement(attrs, "transpose")
            ET.SubElement(trans, "diatonic").text = "0"
            ET.SubElement(trans, "chromatic").text = "0"
            ET.SubElement(trans, "octave-change").text = "-1"

        if ms.new_page:
            ET.SubElement(m_el, "print", {"new-page": "yes"})
        elif ms.new_system:
            ET.SubElement(m_el, "print", {"new-system": "yes"})

        if ms.left_repeat:
            bl = ET.SubElement(m_el, "barline", location="left")
            ET.SubElement(bl, "bar-style").text = "heavy-light"
            ET.SubElement(bl, "repeat", direction="forward")

        if ms.dynamic:
            _append_direction_dynamic(m_el, ms.dynamic, voice=1)

        has_two = ms.v2 is not None
        bar_state: Dict[Tuple[str, int], int] = {}

        for ev in ms.v1:
            _emit_note_event(m_el, ev, key_fifths, bar_state, has_two)

        if ms.v2 is not None:
            bk = ET.SubElement(m_el, "backup")
            ET.SubElement(bk, "duration").text = str(ms.expected_dur)
            for ev in ms.v2:
                _emit_note_event(m_el, ev, key_fifths, bar_state, True)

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
    # Replace default header with MusicXML 4.0 DOCTYPE header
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
# WALTZ 1 — 1er Walze (G major, 1 sharp)
# ===========================================================================

def build_waltz1() -> List[MeasureSpec]:
    def pickup_a(dyn: Optional[str] = None) -> List[NoteEvent]:
        return beamed([("C#5", 2, {"dynamic": dyn}), ("D5", 2, {})], slur_all=True)

    def a1() -> MeasureSpec:
        return m(
            beamed([("F#5", 2, {}), ("G5", 2, {})], slur_all=True)
            + beamed([("A#5", 2, {}), ("B5", 2, {})], slur_all=True)
            + beamed([("F#5", 2, {}), ("G5", 2, {})], slur_all=True)
        )

    def a2() -> MeasureSpec:
        return m([n("D5", 8), rest(4)])

    def a3() -> MeasureSpec:
        c = ["D4", "A4", "C5", "F#5"]
        return m([chord(c, 4, dynamic="f"), chord(c, 4), chord(c, 4)])

    def a4(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            [chord(["G4", "B4", "G5"], 4), n("G3", 2), rest(2)] + pickup_a(dyn)
        )

    def a8_rep(**kw) -> MeasureSpec:
        return m([chord(["G3", "B3", "D4", "G4", "B4", "G5"], 4), rest(4)], dur=8, **kw)

    def a8_link(dyn: Optional[str] = None) -> MeasureSpec:
        return m([chord(["G3", "B3", "D4", "G4", "B4", "G5"], 4), rest(4)] + pickup_a(dyn))

    def b1() -> MeasureSpec:
        return m(
            beamed([("C♮5", 2, {}), ("A4", 2, {})])
            + [n("D4", 4), chord(["A4", "C5"], 4)]
        )

    def b2() -> MeasureSpec:
        return m(
            [chord(["G4", "B4"], 4), n("G3", 4)]
            + beamed([("C#5", 2, {}), ("D5", 2, {})], slur_all=True)
        )

    def b4(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            [chord(["G4", "B4"], 4), n("G3", 2), rest(2)] + pickup_a(dyn)
        )

    def c_arp1(dyn: Optional[str] = None) -> MeasureSpec:
        return m([n("G3", 4, dynamic=dyn), n("B3", 4), n("E4", 4)])

    def c_arp2() -> MeasureSpec:
        return m([n("A3", 4), n("C4", 4), n("E4", 4)])

    def c_run_bass(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            beamed([("B4", 2, {"dynamic": dyn}), ("C#5", 2, {}), ("D#5", 2, {}), ("E5", 2, {}), ("F#5", 2, {}), ("B4", 2, {})]),
            v2=v2_bass("B3", 4, 12),
        )

    def c_run_solo(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            beamed([("B4", 2, {"dynamic": dyn}), ("C#5", 2, {}), ("D#5", 2, {}), ("E5", 2, {}), ("F#5", 2, {}), ("B4", 2, {})])
        )

    def c_cad() -> MeasureSpec:
        return m(
            [grace("F#5")]
            + beamed([("E5", 2, {}), ("D#5", 2, {}), ("E5", 2, {}), ("F#5", 2, {})])
            + [n("G5", 4)],
            v2=v2_bass("E3", 4, 12),
        )

    def c2_m1(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            beamed([("F#4", 2, {"dynamic": dyn}), ("A4", 2, {}), ("D4", 2, {}), ("A4", 2, {}), ("F#4", 2, {}), ("A4", 2, {})]),
            v2=[
                n("F#4", 2, voice=2, stem="down"),
                rest(2, voice=2, hidden=True),
                n("D4", 2, voice=2, stem="down"),
                rest(2, voice=2, hidden=True),
                n("F#4", 2, voice=2, stem="down"),
                rest(2, voice=2, hidden=True),
            ],
        )

    def c2_m2() -> MeasureSpec:
        return m(
            beamed([
                ("E4", 2, {}),
                ("G4", 2, {}),
                ("B4", 2, {}),
                ("G4", 2, {}),
                ("E5", 2, {"slur_start": True}),
                ("B4", 2, {"slur_stop": True}),
            ]),
            v2=v2_bass("E4", 2, 12),
        )

    def d2_m1(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            beamed([("D5", 2, {"dynamic": dyn}), ("C5", 2, {}), ("B4", 2, {}), ("A4", 2, {}), ("G4", 2, {}), ("F♮4", 2, {})])
        )

    def d2_m2() -> MeasureSpec:
        return m(
            beamed([("E4", 2, {}), ("G4", 2, {}), ("C5", 2, {}), ("D5", 2, {})])
            + [n("E5", 4)]
        )

    def d2_m3(dyn: Optional[str] = None) -> MeasureSpec:
        return m(
            beamed([("G4", 2, {"dynamic": dyn}), ("A4", 2, {}), ("B4", 2, {}), ("C5", 2, {}), ("D5", 2, {}), ("B4", 2, {})]),
            v2=v2_bass("G3", 4, 12),
        )

    def d2_m4() -> MeasureSpec:
        return m(
            [grace("D5")]
            + beamed([("C5", 2, {}), ("B4", 2, {}), ("C5", 2, {}), ("G4", 2, {})])
            + [n("E4", 4)],
            v2=v2_bass("C4", 4, 12),
        )

    ms: List[MeasureSpec] = []
    # Section A (:||:)
    ms.append(m(pickup_a("p"), dur=4, implicit=True))
    ms.extend([a1(), a2(), a3(), a4("p"), a1(), a2(), a3(), a8_rep(right_repeat=True)])

    # Section B (:||:)
    ms.append(m(pickup_a("p"), dur=4, left_repeat=True))
    ms.extend([b1(), b2(), b1(), b4(None), a1(), a2(), a3(), a8_rep(right_repeat=True)])

    # Section C1 (:||:)
    ms.append(m([rest(4)], dur=4, left_repeat=True))
    ms.extend([
        c_arp1("p"), c_arp2(), c_run_bass("f"), c_cad(),
        c_arp1("p"), c_arp2(), c_run_bass(None),
        m([chord(["E3", "G4", "B4", "E5"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # Section C2 (:||)
    ms.append(m([n("B4", 4, dynamic="mf")], dur=4, left_repeat=True))
    ms.extend([
        c2_m1(), c2_m2(), c_run_solo("f"), c_cad(),
        c2_m1("mf"), c2_m2(), c_run_solo("f"),
        m([chord(["E3", "G4", "B4", "E5"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # Return A + B (no repeats)
    ms.append(m(pickup_a("p"), dur=4))
    ms.extend([a1(), a2(), a3(), a4("p"), a1(), a2(), a3(), a8_link("p")])
    ms.extend([b1(), b2(), b1(), b4("mf"), a1(), a2(), a3(), a8_rep()])

    # Section D1 (C major, :||:)
    ms.append(m([rest(4)], dur=4, left_repeat=True))
    ms.extend([
        m([n("C4", 4, dynamic="f"), n("E4", 4), n("G4", 4)]),
        m([n("F♮4", 4), n("A4", 4), n("C5", 4)]),
        m([n("C4", 4), n("E4", 4), n("G4", 4)]),
        m([n("B3", 4), n("D4", 4), n("G3", 4)]),
        m([n("C4", 4), n("E4", 4), n("G4", 4)]),
        m([n("F♮4", 4), n("A4", 4), n("C5", 4)]),
        m([n("C4", 4), n("E4", 4), chord(["G3", "G4"], 4)]),
        m([chord(["C4", "E4", "G4", "C5"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # Section D2 (C major, :||)
    ms.append(m([rest(4)], dur=4, left_repeat=True))
    ms.extend([
        d2_m1("mf"), d2_m2(), d2_m3("f"), d2_m4(),
        d2_m1("mf"), d2_m2(), d2_m3("f"),
        m([chord(["C4", "E4", "G4", "C5"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # Final Return A + B
    ms.append(m(pickup_a("mf"), dur=4))
    ms.extend([a1(), a2(), a3(), a4("mf"), a1(), a2(), a3(), a8_link("p")])
    ms.extend([
        b1(), b2(), b1(), b4("p"), a1(), a2(), a3(),
        m([chord(["G3", "B3", "D4", "G4", "B4", "G5"], 4), rest(4), rest(4)], right_final=True),
    ])
    return apply_breaks(
        ms,
        system_starts=[5, 9, 14, 18, 23, 27, 32, 36, 41, 49, 53, 62, 67, 71, 76, 80, 84],
        page_starts=[45],
    )


# ===========================================================================
# WALTZ 2 — 2e Walze (D major, 2 sharps)
# ===========================================================================

def build_waltz2() -> List[MeasureSpec]:
    def a1() -> MeasureSpec:
        return m(
            [grace("B5")] + beamed([("A5", 3, {}), ("G#5", 1, {})]) + [n("A5", 4), n("D6", 4)],
            v2=v2_bass("D4", 4, 12),
        )

    def a2() -> MeasureSpec:
        return m(
            [grace("G5")] + beamed([("F#5", 3, {}), ("E5", 1, {})]) + [n("F#5", 4), n("A5", 4)],
            v2=v2_bass("D4", 4, 12),
        )

    def a3() -> MeasureSpec:
        return m(
            [grace("E5")] + beamed([("D5", 3, {}), ("C#5", 1, {})]) + [n("D5", 4), n("F#5", 4)],
            v2=v2_bass("D4", 4, 12),
        )

    def a4() -> MeasureSpec:
        return m(
            [grace("F#5")] + beamed([("E5", 2, {}), ("D#5", 2, {}), ("E5", 2, {}), ("F#5", 2, {}), ("G5", 2, {}), ("G#5", 2, {})]),
            v2=v2_bass("A3", 4, 12),
        )

    def a7() -> MeasureSpec:
        return m(
            [grace("A5")] + beamed([("G#5", 2, {}), ("F#5", 2, {}), ("G#5", 2, {}), ("E5", 2, {}), ("F#5", 2, {}), ("G#5", 2, {})]),
            v2=v2_bass("E3", 4, 12),
        )

    def a8_rep() -> MeasureSpec:
        return m([chord(["A3", "C#5", "A5"], 4), rest(4)], dur=8, right_repeat=True)

    def a8_full() -> MeasureSpec:
        return m([chord(["A3", "C#5", "A5"], 4), rest(4), rest(4)])

    def b_block(last_bar: MeasureSpec) -> List[MeasureSpec]:
        return [
            m([n("A3", 4, dynamic="f"), n("A4", 4), n("G♮4", 4)]),
            m([n("F#4", 4), n("A4", 4), n("D5", 4)]),
            m([n("G4", 4), n("E4", 4), n("A4", 4)]),
            m([n("F#4", 4), n("A4", 4), n("D5", 4)]),
            m([n("A3", 4), n("A4", 4), n("G4", 4)]),
            m([n("F#4", 4), n("A4", 4), n("D5", 4)]),
            m([n("E4", 4), n("C#4", 4), n("A3", 4)]),
            last_bar,
        ]

    # C1 & C2 helpers
    c1_bars = [
        m(beamed([("E6", 3, {}), ("C#6", 1, {})]) + [n("A5", 4), n("A5", 4)], v2=v2_bass("A3", 4, 12)),
        m(beamed([("B5", 3, {}), ("G#5", 1, {})]) + [n("E5", 4), n("E5", 4)], v2=v2_bass("E3", 4, 12)),
        m(
            [grace("B5")]
            + beamed([("A5", 3, {}), ("G#5", 1, {}), ("A5", 3, {}), ("B5", 1, {}), ("C#6", 3, {}), ("D6", 1, {})]),
            v2=v2_bass("A3", 4, 12),
        ),
        m([n("A#5", 4), n("B5", 4), n("E5", 4)], v2=v2_bass("E3", 4, 12)),
        m(beamed([("E6", 3, {}), ("C#6", 1, {})]) + [n("A5", 4), n("G♮5", 4)], v2=v2_bass("A3", 4, 12)),
        m(
            beamed([("F#5", 3, {}), ("G#5", 1, {}), ("A5", 3, {}), ("B5", 1, {}), ("C#6", 3, {}), ("A5", 1, {})]),
            v2=v2_bass("D4", 4, 12),
        ),
        m(
            beamed([("C#6", 3, {}), ("B5", 1, {}), ("A5", 3, {}), ("C#6", 1, {}), ("B5", 3, {}), ("G#5", 1, {})]),
            v2=[n("E3", 4, voice=2, stem="down"), rest(4, voice=2, hidden=True), n("E3", 4, voice=2, stem="down")],
        ),
        m([chord(["A3", "A5"], 4), rest(4)], dur=8, right_repeat=True),
    ]

    def c2_m1() -> MeasureSpec:
        return m(
            beamed([("B4", 2, {}), ("A4", 2, {}), ("G#4", 2, {}), ("F#4", 2, {}), ("E4", 2, {}), ("D4", 2, {})]),
            v2=v2_bass("E3", 4, 12),
        )

    def c2_m2() -> MeasureSpec:
        return m(beamed([("C#4", 2, {}), ("E4", 2, {}), ("A4", 2, {}), ("B4", 2, {})]) + [n("C#5", 4)])

    def c2_m3() -> MeasureSpec:
        return m([chord(["E3", "B4", "D5"], 4), chord(["B4", "D5"], 4), chord(["B4", "D5"], 4)])

    def c2_m4() -> MeasureSpec:
        return m([chord(["A3", "A4", "C#5"], 4), chord(["A4", "C#5"], 4), chord(["A4", "C#5"], 4)])

    # D1 helpers
    def d1_m1() -> MeasureSpec:
        return m(
            beamed([("D6", 2, {}), ("B5", 2, {}), ("G5", 2, {}), ("A5", 2, {}), ("B5", 2, {}), ("G5", 2, {})]),
            v2=v2_bass("G4", 4, 12),
        )

    def d1_m2() -> MeasureSpec:
        return m(
            beamed([("C♮6", 2, {}), ("B5", 2, {}), ("A5", 2, {}), ("G5", 2, {}), ("F#5", 2, {}), ("D5", 2, {})]),
            v2=v2_bass("D4", 4, 12),
        )

    def d1_m3() -> MeasureSpec:
        return m(
            [grace("A5")] + beamed([("G5", 2, {}), ("F#5", 2, {}), ("G5", 2, {}), ("A5", 2, {}), ("B5", 2, {}), ("G5", 2, {})]),
            v2=v2_bass("G4", 4, 12),
        )

    def d1_m4() -> MeasureSpec:
        return m(
            beamed([("A5", 2, {}), ("G#5", 2, {}), ("A5", 2, {}), ("B5", 2, {}), ("A5", 2, {}), ("D5", 2, {})]),
            v2=v2_bass("D4", 4, 12),
        )

    def d1_m7() -> MeasureSpec:
        return m(
            beamed([("D6", 2, {}), ("B5", 2, {}), ("G5", 2, {}), ("B5", 2, {}), ("A5", 2, {}), ("F#5", 2, {})]),
            v2=[n("G4", 4, voice=2, stem="down"), rest(4, voice=2, hidden=True), n("D4", 4, voice=2, stem="down")],
        )

    ms: List[MeasureSpec] = []
    # Section A (:||:)
    ms.append(m([n("A4", 4, dynamic="mf")], dur=4, implicit=True))
    ms.extend([a1(), a2(), a3(), a4(), a1(), a2(), a7(), a8_rep()])

    # Section B (:||:)
    ms.append(m([rest(4)], dur=4, left_repeat=True))
    ms.extend(b_block(m([chord(["D4", "F#4", "A4"], 4), rest(4)], dur=8, right_repeat=True)))

    # Section C1 (:||:)
    ms.append(m([n("E5", 4, dynamic="mf")], dur=4, left_repeat=True))
    ms.extend(c1_bars)

    # Section C2 (:||)
    ms.append(m([n("E5", 4)], dur=4, left_repeat=True))
    ms.extend([
        c2_m1(), c2_m2(), c2_m3(), c2_m4(),
        c2_m1(), c2_m2(), c2_m3(),
        m([chord(["A3", "A4", "C#5"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # Return A + B (no repeats)
    ms.append(m([n("A4", 4)], dur=4))
    ms.extend([a1(), a2(), a3(), a4(), a1(), a2(), a7(), a8_full()])
    ms.extend(b_block(m([chord(["D4", "F#4", "A4"], 4), rest(4)], dur=8)))

    # Section D1 (G major, :||:)
    ms.append(m([n("D5", 4, dynamic="mf")], dur=4, left_repeat=True))
    ms.extend([
        d1_m1(), d1_m2(), d1_m3(), d1_m4(),
        d1_m1(), d1_m2(), d1_m7(),
        m([chord(["G4", "G5"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # Section D2 (G major, :||)
    ms.append(m([rest(4)], dur=4, left_repeat=True))
    ms.extend([
        m([n("B3", 4, dynamic="f"), n("D#4", 4), n("B3", 4)]),
        m([n("E4", 4), n("G4", 4), n("B4", 4)]),
        m([n("A3", 4), n("C#4!", 4), n("A3", 4)]),
        m([n("D4", 4), n("F#4", 4), n("A4", 4)]),
        m([n("D4", 4), chord(["A4", "C♮5"], 4), chord(["A4", "C5"], 4)]),
        m([n("G3", 4), chord(["G4", "B4"], 4), chord(["G4", "B4"], 4)]),
        m([chord(["C♮4", "G4", "C5", "E5"], 4), chord(["D4", "G4", "B4", "G5"], 4), chord(["D4", "A4", "C5", "F#5"], 4)]),
        m([chord(["G3", "G4", "B4", "G5"], 4), rest(4)], dur=8, right_repeat=True),
    ])

    # Final Return A + B
    ms.append(m([n("A4", 4, dynamic="mf")], dur=4))
    ms.extend([a1(), a2(), a3(), a4(), a1(), a2(), a7(), a8_full()])
    ms.extend(b_block(m([chord(["D4", "F#4", "A4"], 4), rest(4), rest(4)], right_final=True)))
    return apply_breaks(
        ms,
        system_starts=[5, 9, 18, 23, 27, 32, 41, 45, 53, 58, 62, 71, 76, 80],
        page_starts=[36],
    )


# ===========================================================================
# WALTZ 3 — 3e Walze (A major, 3 sharps)
# ===========================================================================

def build_waltz3() -> List[MeasureSpec]:
    def a_block(last_bar: MeasureSpec) -> List[MeasureSpec]:
        return [
            m([n("A3", 4, dynamic="p"), chord(["E4", "C#5"], 4), chord(["E4", "C#5"], 4)]),
            m([n("A3", 4), chord(["E4", "C#5"], 4), chord(["E4", "C#5"], 4)]),
            m([n("E3", 4), chord(["G#4", "D5"], 4), chord(["G#4", "D5"], 4)]),
            m([n("A3", 4), chord(["A4", "C#5"], 4), chord(["A4", "C#5"], 4)]),
            m([n("A3", 4), chord(["E4", "C#5"], 4), chord(["E4", "C#5"], 4)]),
            m([n("A3", 4), chord(["E4", "C#5"], 4), chord(["E4", "C#5"], 4)]),
            m([n("E3", 4), chord(["G#4", "B4"], 4), chord(["G#4", "B4"], 4)]),
            last_bar,
        ]

    def b_pickup_events(dyn: Optional[str] = None) -> List[NoteEvent]:
        return [grace("G#5")] + beamed([("F#5", 2, {"dynamic": dyn}), ("E5", 2, {})])

    def b_block() -> List[MeasureSpec]:
        b1 = m(
            beamed([("E5", 2, {}), ("G#5", 2, {})])
            + [n("B5", 4, accent=True)]
            + beamed([("C#6", 2, {}), ("B5", 2, {})]),
            v2=v2_bass("E3", 4, 12),
        )
        b2 = m(
            beamed([("A5", 2, {}), ("C#6", 2, {})])
            + [n("E6", 4, accent=True)]
            + beamed([("D6", 2, {}), ("C#6", 2, {})]),
            v2=v2_bass("A3", 4, 12),
        )
        b3 = m(
            beamed([("B5", 2, {}), ("A#5", 2, {}), ("B5", 2, {}), ("C#6", 2, {}), ("D6", 2, {}), ("E6", 2, {})]),
            v2=v2_bass("E3", 4, 12),
        )
        b4 = m(
            [n("D6", 4), n("C#6", 4), grace("G#5")] + beamed([("F#5", 2, {}), ("E5", 2, {})]),
            v2=v2_bass("A3", 4, 12),
        )
        b7 = m(beamed([("B5", 2, {}), ("A5", 2, {}), ("G#5", 2, {}), ("F#5", 2, {}), ("E5", 2, {}), ("D#5", 2, {})]))
        b8 = m([chord(["E3", "E5"], 4), rest(4), rest(4)])
        return [b1, b2,
                m(
                    beamed([("B5", 2, {}), ("A#5", 2, {}), ("B5", 2, {}), ("C#6", 2, {}), ("D6", 2, {}), ("E6", 2, {})]),
                    v2=v2_bass("E3", 4, 12),
                ),
                b4,
                m(
                    beamed([("E5", 2, {}), ("G#5", 2, {})])
                    + [n("B5", 4, accent=True)]
                    + beamed([("C#6", 2, {}), ("B5", 2, {})]),
                    v2=v2_bass("E3", 4, 12),
                ),
                m(
                    beamed([("A5", 2, {}), ("C#6", 2, {})])
                    + [n("E6", 4, accent=True)]
                    + beamed([("D6", 2, {}), ("C#6", 2, {})]),
                    v2=v2_bass("A3", 4, 12),
                ),
                b7, b8]

    def c1_7bars() -> List[MeasureSpec]:
        c1 = m(beamed([("B4", 2, {}), ("G#4", 2, {}), ("E5", 2, {}), ("B4", 2, {}), ("G#5", 2, {}), ("E5", 2, {})]))
        c2 = m(beamed([("D#5", 2, {}), ("F#5", 2, {})]) + [n("B5", 4, accent=True)] + beamed([("A5", 2, {}), ("F#5", 2, {})]))
        c3 = m(beamed([("E5", 2, {}), ("G#5", 2, {})]) + [n("B5", 4, accent=True)] + beamed([("A5", 2, {}), ("G#5", 2, {})]))
        c4 = m(beamed([("F#5", 2, {}), ("D#5", 2, {})]) + [n("B4", 4)] + beamed([("E4", 2, {}), ("G#4", 2, {})]))
        c7 = m(
            beamed([("G#5", 2, {}), ("B5", 2, {})])
            + beamed([("E5", 2, {}), ("G#5", 2, {})])
            + beamed([("F#5", 2, {}), ("D#5", 2, {})])
        )
        return [
            c1, c2, c3, c4,
            m(beamed([("B4", 2, {}), ("G#4", 2, {}), ("E5", 2, {}), ("B4", 2, {}), ("G#5", 2, {}), ("E5", 2, {})])),
            m(beamed([("D#5", 2, {}), ("F#5", 2, {})]) + [n("B5", 4, accent=True)] + beamed([("A5", 2, {}), ("F#5", 2, {})])),
            c7,
        ]

    def c1_end() -> MeasureSpec:
        return m([chord(["E4", "G#4", "B4", "E5"], 4), rest(4)], dur=8, right_repeat=True)

    def d1_pu(dyn: Optional[str] = None) -> List[NoteEvent]:
        return [grace("F#5")] + beamed([("E5", 2, {"dynamic": dyn}), ("D5", 2, {})])

    def d1_m1() -> MeasureSpec:
        return m(
            beamed([("D5", 2, {}), ("E5", 2, {}), ("F#5", 2, {}), ("G♮5", 2, {}), ("G#5", 2, {}), ("A5", 2, {})]),
            v2=v2_bass("D4", 4, 12),
        )

    def d1_m2() -> MeasureSpec:
        return m(
            beamed([
                ("B5", 2, {"slur_start": True}),
                ("A5", 2, {"slur_stop": True}),
                ("G♮5", 2, {}),
                ("F#5", 2, {}),
            ])
            + [grace("F#5")]
            + beamed([("E5", 2, {}), ("D#5", 2, {})]),
            v2=v2_bass("D4", 4, 12),
        )

    def d1_m3() -> MeasureSpec:
        return m(
            [grace("F#5")]
            + beamed([("E5", 2, {}), ("D#5", 2, {}), ("E5", 2, {}), ("F#5", 2, {}), ("G♮5", 2, {}), ("A5", 2, {})]),
            v2=v2_bass("A3", 4, 12),
        )

    def d1_m4_d2() -> MeasureSpec:
        """Variant in D2 return (p6 sys 3 m.4): G♮5 F#5 E#5 F#5 gr(F#5) E5 D5."""
        return m(
            beamed([
                ("G♮5", 2, {"slur_start": True}),
                ("F#5", 2, {"slur_stop": True}),
                ("E#5", 2, {}),
                ("F#5", 2, {}),
            ])
            + [grace("F#5")]
            + beamed([("E5", 2, {}), ("D5", 2, {})]),
            v2=v2_bass("D4", 4, 12),
        )

    def d1_m7() -> MeasureSpec:
        return m(
            [grace("F#5")]
            + beamed([("E5", 2, {}), ("D#5", 2, {}), ("E5", 2, {}), ("F#5", 2, {}), ("G♮5", 2, {}), ("E5", 2, {})]),
            v2=v2_bass("A3", 4, 12),
        )

    def d1_end() -> MeasureSpec:
        return m([chord(["D4", "D5"], 4), rest(4)], dur=8, right_repeat=True)

    ms: List[MeasureSpec] = []
    # 1. Section A (:||:)
    ms.append(m([rest(4)], dur=4, implicit=True))
    ms.extend(a_block(m([chord(["A3", "A4", "C#5"], 4), rest(4)], dur=8, right_repeat=True)))

    # 2. Section B + A (:||:)
    ms.append(m(b_pickup_events("mf"), dur=4, left_repeat=True))
    ms.extend(b_block())
    ms.extend(a_block(m([chord(["A3", "A4", "C#5"], 4), rest(4)], dur=8, right_repeat=True)))

    # 3. Section C1 (E major, :||:)
    ms.append(m(beamed([("E4", 2, {"dynamic": "f"}), ("G#4", 2, {})]), dur=4, left_repeat=True))
    ms.extend(c1_7bars())
    ms.append(c1_end())

    # 4. Section C2 (16 bars, :||)
    ms.append(m([rest(4)], dur=4, left_repeat=True))
    ms.extend([
        m([n("B3", 4), n("D#4", 4), n("F#4", 4)]),
        m([n("E4", 4), n("B3", 4), n("G#3", 4)]),
        m([n("B3", 4), n("D#4", 4), n("B3", 4)]),
        m([n("E4", 4), n("G#4", 4), n("E4", 4)]),
        m([n("B3", 4), n("D#4", 4), n("F#4", 4)]),
        m([n("E4", 4), n("B3", 4), n("G#3", 4)]),
        m([n("F#3", 4), n("A#3", 4), n("C#4", 4)]),
        m([n("B3", 4), rest(4)] + beamed([("E4", 2, {}), ("G#4", 2, {})])),
    ])
    ms.extend(c1_7bars())
    ms.append(c1_end())

    # 5. Return A + B + A (no repeats)
    ms.append(m([rest(4)], dur=4))
    ms.extend(a_block(m([chord(["A3", "A4", "C#5"], 4), rest(4)] + b_pickup_events("mf"))))
    ms.extend(b_block())
    ms.extend(a_block(m([chord(["A3", "A4", "C#5"], 4), rest(4)], dur=8)))

    # 6. Section D1 (D major, :||:)
    ms.append(m(d1_pu("mf"), dur=4, left_repeat=True))
    ms.extend([d1_m1(), d1_m2(), d1_m3(), d1_m4_d2(), d1_m1(), d1_m2(), d1_m7(), d1_end()])

    # 7. Section D2 (16 bars, :||)
    ms.append(m(beamed([("F#5", 3, {"dynamic": "f"}), ("F#5", 1, {})]), dur=4, left_repeat=True))
    ms.extend([
        m([chord(["F#4", "A#4", "C#5", "F#5"], 4), n("F#3", 4)] + beamed([("F#5", 3, {}), ("F#5", 1, {})])),
        m([chord(["F#4", "B4", "D5", "F#5"], 4), n("F#3", 4)] + beamed([("B5", 3, {"fingering": "2"}), ("B5", 1, {})])),
        m(beamed([("B5", 2, {}), ("A#5", 2, {}), ("C#6", 2, {}), ("B5", 2, {}), ("F#5", 2, {"fingering": "1"}), ("E5", 2, {})])),
        m(beamed([("D5", 2, {}), ("F#5", 2, {})]) + [n("B4", 4)] + beamed([("F#5", 3, {}), ("F#5", 1, {})])),
        m([chord(["F#4", "A#4", "C#5", "F#5"], 4), n("F#3", 4)] + beamed([("F#5", 3, {}), ("F#5", 1, {})])),
        m([chord(["F#4", "B4", "D5", "F#5"], 4), n("F#3", 4)] + beamed([("G#5", 2, {}), ("F#5", 2, {})])),
        m(
            [grace("G#5")]
            + beamed([("F#5", 2, {}), ("E5", 2, {})])
            + [grace("F#5")]
            + beamed([("D5", 2, {}), ("C#5", 2, {}), ("B#4", 2, {}), ("C#5", 2, {})])
        ),
        m([chord(["F#4", "A#4", "C#5", "F#5"], 4), rest(4)] + d1_pu()),
    ])
    ms.extend([d1_m1(), d1_m2(), d1_m3(), d1_m4_d2(), d1_m1(), d1_m2(), d1_m7(), d1_end()])

    # 8. Final Return A + B + A
    ms.append(m([rest(4)], dur=4))
    ms.extend(a_block(m([chord(["A3", "A4", "C#5"], 4), rest(4)] + b_pickup_events("mf"))))
    ms.extend(b_block())
    ms.extend(a_block(m([chord(["A3", "A4", "C#5"], 4), rest(4), rest(4)], right_final=True)))
    return apply_breaks(
        ms,
        system_starts=[9, 14, 18, 26, 31, 35, 44, 48, 61, 65, 69, 77, 82, 91, 95, 99, 103, 112, 116, 120],
        page_starts=[52, 86],
    )


def main() -> None:
    out_dir = os.path.dirname(os.path.abspath(__file__))
    subtitle = "Trois Walzes pour le Piano et Guitare, Op. 32 — Guitare"
    composer = "Ferdinando Carulli"

    specs = [
        ("1er Walze", 1, build_waltz1(), os.path.join(out_dir, "Carulli_Op32_Waltz1_G_Major.musicxml")),
        ("2e Walze", 2, build_waltz2(), os.path.join(out_dir, "Carulli_Op32_Waltz2_D_Major.musicxml")),
        ("3e Walze", 3, build_waltz3(), os.path.join(out_dir, "Carulli_Op32_Waltz3_A_Major.musicxml")),
    ]

    for title, fifths, measures, path in specs:
        count = build_musicxml(
            title=title,
            subtitle=subtitle,
            composer=composer,
            key_fifths=fifths,
            measures=measures,
            out_path=path,
        )
        ET.parse(path)  # Confirm well-formed XML
        print(f"Generated {os.path.basename(path)}: {count} measures (valid XML & beat sums)")


if __name__ == "__main__":
    main()
