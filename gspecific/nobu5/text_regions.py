"""Structural name fields and conservative, source-backed MAIN text selection."""

import json
import re
from copy import deepcopy
from pathlib import Path

from gspecific.nobu5pk.extract_nb5_name_scripts import add_name_entry, read_name_field
from module.script import Script

MAIN_PERSON_START = 0x52452
MAIN_CASTLE_START = 0x56A66
MAIN_WOMAN_START = 0x58414
MAIN_NAMES_END = 0x584BC
EXCLUDED = ((0x41740, 0x41808), (MAIN_PERSON_START, MAIN_NAMES_END), (0x487E0, 0x48B40))
# Base-only column labels and two prompts preceded by record/pointer bytes.
VERIFIED_BASE_TEXT = (
    (0x414D2, 0x414EB),
    (0x414EC, 0x4150A),
    (0x4150B, 0x41542),
    (0x45E02, 0x45E31),
    (0x5A058, 0x5A06B),
    (0x5B1FA, 0x5B215),
    (0x59B30, 0x59B34),
    (0x59C43, 0x59C51),
    (0x5A7FA, 0x5A802),
    (0x5A803, 0x5A80B),
    (0x5B7B6, 0x5B7BC),
    (0x5AAF3, 0x5AB0C),
    (0x5AEC4, 0x5AECA),
    (0x5AEDB, 0x5AEF4),
    (0x5C296, 0x5C29C),
    (0x59181, 0x59185),
    (0x59186, 0x5918A),
    (0x5918B, 0x5918F),
    (0x5B446, 0x5B44C),
    (0x5C3A9, 0x5C3AF),
    (0x5B91C, 0x5B93D),
    (0x5B93E, 0x5B95F),
    (0x5B960, 0x5B981),
    (0x5B9C0, 0x5B9E4),
    (0x5C151, 0x5C175),
)
# Princess suffix: include one alignment byte for the Korean leading space;
# the second NUL at 5A9EF remains the string terminator.
VERIFIED_BASE_TEXT += ((0x5A9EC, 0x5A9EF),)
# Council territory heading follows a two-byte pointer; `%国` is the game's
# own formatting token and is also retained as `%국` by the PK translation.
VERIFIED_BASE_TEXT += ((0x5B856, 0x5B862),)
# Award-screen location introducer: PK replaces this single 於 with two spaces.
VERIFIED_BASE_TEXT += ((0x5BF65, 0x5BF67),)
# Training result heading starts after a two-byte pointer, not at the NUL field.
VERIFIED_BASE_TEXT += ((0x5AEFC, 0x5AF02),)
# Diplomacy selection list title follows a pointer/attribute table.
VERIFIED_BASE_TEXT += ((0x5B004, 0x5B00A),)
# Full courtier name before the existing Konoe and Kikutei entries.
VERIFIED_BASE_TEXT += ((0x5B13E, 0x5B146),)
VERIFIED_BYTE_TEXT = ((0x599A0, 0x599AE), (0x599AF, 0x599BB))
# Pointer-adjacent strings confirmed by the coverage audit (end exclusive).
# Shared by extraction, auditing and the repeatable JSON repair command.
VERIFIED_MAIN_UI = (
    (0x59528, 0x59537, "プレイヤー%dは\n", "플레이어 선택 안내"),
    (0x5A0C9, 0x5A0D0, "%s様、\n", "호칭 인사말"),
    (0x5BC8C, 0x5BC90, "政治", "정치 항목명"),
    (0x5C132, 0x5C150, "の\n\x1bC2%s\x1bC0が\n下がったようです", "능력치 하락 안내"),
)
VERIFIED_BASE_TEXT += tuple((start, end) for start, end, _, _ in VERIFIED_MAIN_UI)
# Additional UI strings verified by the PK comparison; automatic princess names
# are fixed two-byte entries followed by their own NUL terminators.
VERIFIED_BASE_TEXT += (
    (0x599DA, 0x599E4),
    (0x599E5, 0x599EF),
    (0x59D52, 0x59D81),
    (0x59E46, 0x59E63),
    (0x5A0A7, 0x5A0C4),
    (0x5A370, 0x5A376),
    (0x5A386, 0x5A38A),
    (0x5AC5F, 0x5AC78),
    (0x5AE62, 0x5AE6A),
    (0x5AE7E, 0x5AE82),
    (0x5B147, 0x5B14F),
    (0x5B150, 0x5B158),
    (0x5B37B, 0x5B383),
    (0x5B384, 0x5B38C),
    (0x5B467, 0x5B470),
    (0x5B480, 0x5B486),
    (0x5B487, 0x5B4AC),
    (0x5B863, 0x5B892),
    (0x5B9E5, 0x5B9E7),
    (0x5B9E8, 0x5B9EC),
    (0x5BC96, 0x5BC9A),
    (0x5C0F9, 0x5C0FD),
    (0x5C097, 0x5C09B),
    (0x5C176, 0x5C17A),
    (0x5C17B, 0x5C17D),
    (0x5C17E, 0x5C182),
) + tuple((start, start + 2) for start in range(0x5929D, 0x593B4, 3))


def main_names(data):
    result = {}
    for index in range(460):
        start = MAIN_PERSON_START + index * 0x27
        record = data[start : start + 0x27]
        if record[0x0A] or record[0x11]:
            raise ValueError(f"Invalid person record at {start:#x}")
        names = [
            read_name_field(record, offset, 6, Path("MAIN.EXE"), start + offset, label, allow_empty=True)
            for offset, label in ((4, "family"), (11, "given"))
        ]
        if any(value is None for value in names) and any(value is not None for value in names):
            raise ValueError(f"Incomplete person record at {start:#x}")
        for offset, value in zip((4, 11), names):
            if value is not None:
                add_name_entry(result, start + offset, *value)
    for start, stride, count, field in ((MAIN_CASTLE_START, 0x26, 173, 6), (MAIN_WOMAN_START, 14, 12, 4)):
        for index in range(count):
            position = start + index * stride
            value = read_name_field(
                data[position : position + stride],
                field,
                8,
                Path("MAIN.EXE"),
                position + field,
                "name",
                allow_empty=True,
            )
            if value is not None:
                add_name_entry(result, position + field, *value)
    return result


def scenario_women(data):
    """Princess records loaded over MAIN's initial names by the XOR SN files."""
    result = {}
    for index in range(36):
        start = 0x6AA6 + index * 14
        if start + 14 > len(data) or data[start + 8]:
            raise ValueError(f"Invalid scenario princess record at {start:#x}")
        value = read_name_field(
            bytes(data[start : start + 14]), 0, 8, Path("SN.NB5"), start, "princess", allow_empty=True
        )
        if value is not None:
            add_name_entry(result, start, *value)
    return result


def excluded(start, end):
    return any(start < hi and end > lo for lo, hi in EXCLUDED)


def decode_text(raw, table):
    text = []
    index = 0
    while index < len(raw):
        pair = raw[index : index + 2].hex().upper()
        character = table.get_char(pair) if index + 1 < len(raw) else None
        if character is not None:
            text.append(character)
            index += 2
        else:
            character = table.get_char_ascii(f"{raw[index]:02X}")
            if character is None or raw[index] < 0x20 and raw[index] not in (1, 10, 27):
                return None
            text.append("|" + character)
            index += 1
    value = "".join(text)
    if any(0xFF61 <= ord(c) <= 0xFF9F or 0xE000 <= ord(c) <= 0xF8FF for c in value):
        return None
    return value


def ascii_syntax_ok(text):
    # Reject standalone ASCII letters absorbed from pointers and numeric tables.
    tokens = re.findall(r"\|(.)|([^|])", text)
    index = 0
    while index < len(tokens):
        single, double = tokens[index]
        if double:
            index += 1
            continue
        code = ord(single)
        if code == 0x240A:  # ESC marker used by custom_char.json
            index += 1
            if index >= len(tokens) or not tokens[index][0]:
                return False
            command = tokens[index][0]
            index += 1
            if command == "=":
                index += 2  # cursor coordinates are encoded bytes, not prose
        elif single == "%":
            run = "".join(token[0] for token in tokens[index:] if token[0])
            match = re.match(r"%[-+ #0]*\d*(?:\.\d+)?[hl]?[diuoxXscfeg%]", run)
            if not match:
                return False
            index += len(match[0])
        elif single in "_0123456789.,:;!?()[]/+-=" or code in (0x2401, 0x2402):
            index += 1
        elif "".join(token[0] for token in tokens[index : index + 3]) == "ESC":
            index += 3
        elif "".join(token[0] for token in tokens[index : index + 5]) == "DEBUG":
            index += 5
        else:
            return False
    return True


def clean_main(data, table, pk_workspace, candidates=None):
    pk_workspace = Path(pk_workspace)
    pk_data = (pk_workspace / "jpn-pc98/MAIN.EXE").read_bytes()
    reference = json.loads((pk_workspace / "script-pc98/MAIN.EXE_jpn.json").read_text(encoding="utf-8-sig"))
    confirmed = {}
    for address, text in reference.items():
        if "=" not in address or not isinstance(text, str) or text.startswith("0x:"):
            continue
        lo, hi = (int(v, 16) for v in address.split("="))
        raw = pk_data[lo : hi + 1]
        if len(raw) < 2 or b"\x00" in raw or not any(ord(c) >= 0x3000 for c in text):
            continue
        start = 0
        while True:
            start = data.find(raw, start)
            if start < 0:
                break
            end = start + len(raw)
            bounded = data[start - 1 : start] == b"\0" and data[end : end + 1] == b"\0"
            if start >= 0x40000 and not excluded(start, end) and (len(raw) >= 8 or bounded):
                decoded = decode_text(raw, table)
                if decoded and ascii_syntax_ok(decoded):
                    confirmed[(start, end)] = decoded
            start += 1
    # New base-only prose must occupy a complete NUL-delimited field and have
    # plausible Japanese grammar. Uncertain short labels remain review material.
    for match in re.finditer(b"[^\x00]+", data):
        start, end = match.span()
        if start < 0x40000 or excluded(start, end):
            continue
        decoded = decode_text(match[0], table)
        if not decoded or not ascii_syntax_ok(decoded):
            continue
        if re.fullmatch(rb" \d{4}\x94\x4e ", match[0]):
            confirmed[(start, end)] = decoded
        elif sum(0x3041 <= ord(c) <= 0x3096 for c in decoded) >= 3 and len(match[0]) >= 8:
            confirmed[(start, end)] = decoded
    if candidates is None:
        scan_table = deepcopy(table)
        scan_table.code2char_ascii.pop("00", None)
        scan_table.code2char.pop("0000", None)
        scan = Script()
        scan.extract_script(bytearray(data), scan_table, 2, check_ascii=True)
        candidates = scan.script
    for address, value in candidates.items():
        start, end = (int(v, 16) for v in address.split("="))
        end += 1
        decoded = value.text if hasattr(value, "text") else value
        if start < 0x40000 or end > 0x5D200 or excluded(start, end):
            continue
        if not decoded.startswith("0x:") and ascii_syntax_ok(decoded):
            if any(0x3041 <= ord(c) <= 0x3096 for c in decoded):
                confirmed[(start, end)] = decoded
    for start, end in VERIFIED_BASE_TEXT:
        decoded = decode_text(data[start:end], table)
        if decoded is None:
            raise ValueError(f"Verified base text no longer decodes at {start:#x}")
        confirmed[(start, end)] = decoded
    # These two fixed drive-type labels intentionally contain halfwidth kana.
    # Keep byte syntax here without loosening the generic pointer-noise filter.
    for start, end in VERIFIED_BYTE_TEXT:
        characters = [table.get_char_ascii(f"{value:02X}") for value in data[start:end]]
        if any(character is None for character in characters):
            raise ValueError(f"Verified byte text no longer decodes at {start:#x}")
        confirmed[(start, end)] = "".join("|" + character for character in characters)
    # Prefer whole strings over PK suffix fragments at the same location.
    accepted = []
    for (start, end), text in sorted(confirmed.items(), key=lambda row: (-(row[0][1] - row[0][0]), row[0][0])):
        if not any(start < hi and end > lo for lo, hi, _ in accepted):
            accepted.append((start, end, text))
    result = {f"{lo:05X}={hi - 1:05X}": text for lo, hi, text in sorted(accepted)}
    result.update(main_names(data))
    return dict(sorted(result.items()))
