# CJXSD.EXE UI text writer

`encode_dialogue.py` now builds both DAG/GKL translations and the EXE UI text.
`--check` validates everything without writing game files; `--exe-only` skips
the DAG/GKL build. A normal successful build writes `kor-pc98/CJXSD.EXE`
and uses the existing verified copy to `kor-pc98-dosbox-x`.

Input: `script-pc98/CJXSD.EXE.runtime_ui_lang.json` (40 item names, 11
detail labels, 4 mission status strings, 20 enemy names, 12 combat labels and
12 page-navigation labels). Enemy name
constants initialize 26 runtime slots, including duplicate unit types.
Keep the source info and original bytes unchanged. Empty or
`@keep` translations retain the original. Length limits are encoded bytes,
not Unicode character counts. Native Pascal UI strings use actual ASCII
spaces; the DAG parser's underscore escape is not used here.

`exe_ui.py` requires Unicorn (installed in the current Miniconda environment).
It accepts only the SHA256-pinned Japanese original. The unpacker is executed
in an isolated CPU emulator and stopped before game initialization. The
original relocation loop supplies 1,822 fixups. Two load segments must yield
an identical normalized image. Text is located by a unique length-prefixed
original-byte match, never by applying a runtime address to a disk file.
The original fixed-size slots and Pascal length prefixes are preserved.
Repeated combat labels carry an explicit match count and ordinal; both runtime
reference positions and unpacked matches must agree before either is patched.
Page labels translate only the middle text; custom 86A3 rule glyphs and Pascal
length bytes are retained as verified prefix/suffix context. Repeated page
labels similarly require an exact count (2 or 4) and matching ordinal.

Output is a standard uncompressed MZ executable, not a repacked binary. The
entry point is `0000:7885`, SS/SP and total requested memory are preserved.
The writer verifies loading at segments `1000`, `1234`, and `2000`, including
exact equality to the original unpacked image outside the translated slots.
Unknown originals, ambiguous strings, changed reference dumps, overlapping
fixups, unmapped glyphs, and oversized translations fail before any game file
is written. Details are recorded in `dialogue_encoding_report.json`.

DOSBox-X gameplay and visual rendering must still be checked after a restart.
An already running process retains its previously loaded executable.
