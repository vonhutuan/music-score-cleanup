# MusicXML 4.0 Transcription & Cleanup Guide

Detailed conventions for writing clean, portable MusicXML 4.0 scores that render identically in Verovio, MuseScore, Dorico, Finale, and Sibelius.

## 1. Time Divisions & Beat-Sum Assertions

- **`<divisions>` choice**:
  - `divisions = 4` when the shortest regular value is a 16th note (`half = 8`, `dotted-quarter = 6`, `quarter = 4`, `dotted-8th = 3`, `8th = 2`, `16th = 1`).
  - `divisions = 12` when mixing 16ths with triplets (`quarter triplet 8th = 4`, regular `8th = 6`, `16th = 3`).
- **Automated validation**:
  - For every measure, compute `sum(note.duration)` across non-chord, non-grace notes in `voice 1` (and `voice 2` if present) and assert it equals the expected measure duration (e.g., `12` for full `3/4`, `4` for a 1-beat pickup, `8` for a 2-beat pre-repeat bar).
  - Run `xml.etree.ElementTree.parse(...)` on every generated `.musicxml`.

## 2. Instrument Setup & Label Visibility

- **Single-instrument solo scores**:
  - Set `<part-name print-object="no">` and `<part-abbreviation print-object="no">` inside `<score-part>` so `Guitare` / `Guit.` or `Piano` / `Pno.` does not repeat on every system margin; place the instrument badge on the cover page / header instead.
- **Multi-instrument full scores**:
  - Omit `print-object="no"` (the `combine_parts.py` helper strips it automatically) so full names appear on system 1 and abbreviations appear on subsequent systems.
- **Classical guitar**:
  - Treble clef (`<sign>G</sign><line>2</line>`) with octave-down written-to-sounding transposition:
    ```xml
    <transpose>
      <diatonic>0</diatonic>
      <chromatic>0</chromatic>
      <octave-change>-1</octave-change>
    </transpose>
    ```
  - MIDI instrument: `pluck.guitar.nylon-string`, program `25`.
- **Piano grand staff**:
  - `<staves>2</staves>`, treble clef (`number="1"`) + bass clef (`number="2"`), MIDI instrument `keyboard.piano`, program `1`.
  - Use `<staff>1</staff>` or `<staff>2</staff>` explicitly on every note, rest, and direction.

## 3. Two-Voice Polyphony Without Rest Clutter

- Put melody / upper chords in `<voice>1</voice>` (stems up) and bass notes in `<voice>2</voice>` (stems down), rewinding time between voices with `<backup><duration>...</duration></backup>`.
- When `voice 2` only sounds on beat 1 (or beats 1–2) of a bar, pad the remainder of `voice 2` with **hidden spacer rests**:
  ```xml
  <note print-object="no">
    <rest/>
    <duration>8</duration>
    <voice>2</voice>
    <type>half</type>
  </note>
  ```
- **Important**: Always decompose any remaining duration across standard single-note values `(8, 4, 2, 1)` rather than looking up an unrepresentable total like `10` (`8 + 2`). Verovio hides `print-object="no"` rests cleanly (`0` rest glyphs) while desktop editors remain rhythmically balanced.

## 4. Grace Notes & Slurs

- Always encode slashed appoggiaturas / acciaccaturas with `<grace slash="yes"/>` and `<type>eighth</type>` and **never** emit `<duration>` inside a grace note.
- Include explicit accidental elements on altered grace notes and avoid dangling unclosed `<slur type="start"/>` tags across repeat boundaries.

## 5. Accidentals & Editorial Repairs

- Track active alterations per `(step, octave)` across each measure (initialized from key signature).
- Emit an explicit `<accidental>` (`sharp`, `flat`, `natural`, `double-sharp`) whenever a pitch differs from the bar's current active state, or when a scan carries an intentional cautionary accidental.
- Ignore handwritten pencil fingerings or marginalia on scans unless requested, and restore obvious 19th-century engraving omissions (e.g., missing naturals in modulated bars).

## 6. Split Repeat Bars & Safe Data Cloning

- When a repeated section ends on a partial measure before a pickup:
  - Closing bar (`dur = 8` in `3/4`): `<barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward"/></barline>`.
  - Opening pickup (`dur = 4` in `3/4`): `<barline location="left"><bar-style>heavy-light</bar-style><repeat direction="forward"/></barline>`.
- If your Python generator reuses repeated musical passages (e.g., returning the same `MeasureSpec` list for D.C. / literal repeats), clone each measure via `dataclasses.replace(m)` before mutating `new_system` or `new_page`, otherwise break flags will leak onto earlier occurrences and strand 1-measure systems.
