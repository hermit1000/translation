"""Extract Japanese strings from Briganty EXE data segments as fixed-address JSON pairs."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.briganty.dialogue import write_json
from gspecific.briganty.paths import CODE_ROOT, DEFAULT_WORKSPACE
from module.font_table import FontTable


def data_start(data: bytes) -> int:
    if data[:2] != b"MZ" or len(data) < 28:
        raise ValueError("Expected an MZ executable")
    header = struct.unpack_from("<H", data, 8)[0] * 16
    ip, cs = struct.unpack_from("<HH", data, 20)
    entry = header + cs * 16 + ip
    # Both startup variants in this game initialize DS with mov ax,imm16 / mov ds,ax.
    match = re.search(rb"\xb8(..)\x8e\xd8", data[entry:entry + 48], re.DOTALL)
    if match is None:
        raise ValueError("Unrecognized initial data segment")
    start = header + struct.unpack("<H", match[1])[0] * 16
    if not header <= start < len(data):
        raise ValueError("Initial data segment is outside the executable")
    return start


def read_string(raw: bytes, font) -> str | None:
    result = []
    position = 0
    japanese = False
    wide_letters = 0
    while position < len(raw):
        value = raw[position]
        if 0x81 <= value <= 0x9F or 0xE0 <= value <= 0xEF:
            if position + 1 == len(raw):
                return None
            code = raw[position:position + 2].hex().upper()
            char = font.get_char(code)
            if char is None or font.get_code(char) != code:
                return None
            japanese |= any(0x3040 <= ord(c) <= 0x30FF or 0x4E00 <= ord(c) <= 0x9FFF for c in char)
            wide_letters += sum(0xFF21 <= ord(c) <= 0xFF3A or 0xFF41 <= ord(c) <= 0xFF5A for c in char)
            result.append(char)
            position += 2
        elif 0x20 <= value <= 0x7E or 0xA1 <= value <= 0xDF:
            code = f"{value:02X}"
            char = font.get_char_ascii(code)
            if char is None or font.get_code_ascii(char) != code:
                return None
            result.append("|" + char)
            position += 1
        else:
            return None
    text = "".join(result)
    # Silent dialogue can consist entirely of ellipses and punctuation.
    body = re.sub(r"\|[nkc]", "", text)
    silent_dialogue = bool(re.fullmatch(r"[…。！？・、―]+", body)) and "…" in body
    # Halfwidth-only byte runs include numerical tables in these executables;
    # require Japanese text or a fullwidth Latin heading before accepting one.
    # These are metacharacters in the existing fixed-address JSON reader.
    if not (japanese or wide_letters >= 2 or silent_dialogue) or any(char in text for char in "#{}"):
        return None
    return text


def extract_strings(data: bytes, font) -> tuple[int, dict]:
    start = data_start(data)
    strings = {}
    # Only complete, NUL-terminated data strings are accepted. CR/LF/TAB are
    # preserved in the executable by leaving them outside the editable spans.
    for match in re.finditer(rb"[^\x00]+\x00", data[start:]):
        field = match[0][:-1]
        for chunk in re.finditer(rb"[^\x09\x0a\x0d]+", field):
            text = read_string(chunk[0], font)
            if text is not None:
                offset = start + match.start() + chunk.start()
                strings[f"{offset:05X}={offset + len(chunk[0]) - 1:05X}"] = text
    # Binary tables can directly precede a string, and the ending uses FE/FF
    # terminated strings rather than NUL. Recover only independently valid
    # glyph runs, preserving all surrounding data and command bytes.
    spans = [tuple(int(value, 16) for value in key.split("=")) for key in strings]
    position, first = start, None
    while position < len(data):
        value = data[position]
        width = 2 if 0x81 <= value <= 0x9F or 0xE0 <= value <= 0xEF else 1
        valid = False
        if width == 2 and position + 1 < len(data):
            code = data[position:position + 2].hex().upper()
            char = font.get_char(code)
            valid = char is not None and font.get_code(char) == code
        elif width == 1 and 0x20 <= value <= 0x7E:
            valid = True
        if valid:
            if width == 2 and first is None:
                first = position
            position += width
            continue
        if first is not None:
            raw = data[first:position]
            text = read_string(raw, font)
            prefix = data[max(0, first - 3):first]
            ending_field = (len(prefix) == 3 and prefix[0] in (7, 15)
                            and (prefix[1:] == b"\x0c_" or prefix[1] == 0x4C)
                            and value in (0xFE, 0xFF))
            if text is None and ending_field and raw and all(
                    raw[index:index + 2] == b"\x81\x63" for index in range(0, len(raw), 2)):
                text = "…" * (len(raw) // 2)
            kana = sum(0x3040 <= ord(c) <= 0x30FF for c in text or "")
            kanji = sum(0x4E00 <= ord(c) <= 0x9FFF for c in text or "")
            if text is not None and (ending_field or value == 0 and (kana >= 2 or kana >= 1 and kanji >= 1)):
                end = position - 1
                if not any(a <= end and first <= b for a, b in spans):
                    strings[f"{first:05X}={end:05X}"] = text
                    spans.append((first, end))
        first = None
        position += 1
    return start, strings


def merge_strings(current: dict, extracted: dict, *, original: bool = False) -> dict:
    """Keep curated ranges, translations and patches; add only disjoint spans."""
    spans = [tuple(int(part, 16) for part in key.split("=")) for key in current]
    merged = dict(current)
    for key, value in extracted.items():
        if key in current:
            if original and current[key] != value:
                raise ValueError(f"Existing original text differs: {key}")
            continue
        start, end = (int(part, 16) for part in key.split("="))
        if any(a <= end and start <= b for a, b in spans):
            continue
        # Runtime signatures are not dialogue and were deliberately removed.
        if value == "澀|P|S|v|1|.|0|0":
            continue
        merged[key] = value
        spans.append((start, end))
    return dict(sorted(merged.items()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    font = FontTable(CODE_ROOT / "font_table/font_table-jpn.json")
    reports, outputs = [], []
    for source in sorted((workspace / "jpn-pc98").glob("*.EXE")):
        data = source.read_bytes()
        start, strings = extract_strings(data, font)
        reports.append(dict(file=source.name, data_start=f"{start:05X}", entries=len(strings),
                            source_sha256=hashlib.sha256(data).hexdigest()))
        print(f"{source.name}: data {start:05X}, {len(strings)} strings")
        if not strings:
            continue
        for suffix in ("jpn", "kor"):
            target = workspace / "script-pc98" / f"{source.name}_{suffix}.json"
            if target.exists():
                current = json.loads(target.read_text(encoding="utf-8"))
                merged = merge_strings(current, strings, original=suffix == "jpn")
                if merged != current:
                    outputs.append((target, merged))
                continue  # Preserve existing translations when adding new strings.
            outputs.append((target, merge_strings({}, strings)))
    if not args.check_only:
        for target, strings in outputs:
            target.parent.mkdir(parents=True, exist_ok=True)
            write_json(target, strings)
        report_path = workspace / "reverse/briganty/exe_script_audit.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(report_path, dict(files=reports, created_files=len(outputs),
                                    policy="fixed-address Japanese data strings; preserve terminators and commands"))
    print(f"{'would create/update' if args.check_only else 'created/updated'} {len(outputs)} JSON files; {sum(r['entries'] for r in reports)} entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
