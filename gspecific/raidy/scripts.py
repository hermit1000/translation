"""Read Raidy archives and variable-length ZSD scripts without changing originals."""

import hashlib
import json
from pathlib import Path
import re


CODE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WORKSPACE = CODE_ROOT.parent / "workspace4"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\r\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def archive_members(data):
    size = int.from_bytes(data[:2], "little")
    if not size or size % 16 or size + 2 > len(data):
        raise ValueError("Invalid archive directory")
    records = []
    for off in range(2, size + 2, 16):
        row = data[off:off + 16]
        records.append((row[:12].split(b"\0")[0].decode("ascii"),
                        int.from_bytes(row[12:], "little"), off + 12))
    if records[-1][0] or records[-1][1] != len(data):
        raise ValueError("Missing archive end record")
    if records[0][1] != size + 2:
        raise ValueError("Unexpected archive prefix")
    result = []
    for (name, start, pointer), (_, end, _) in zip(records, records[1:]):
        if not name or not start <= end <= len(data):
            raise ValueError("Invalid archive member")
        result.append(dict(name=name, start=start, end=end, pointer_offset=pointer))
    return result


def decode_member(raw):
    if raw[:4] == b"\0\0\0\0" and raw[4:6] == bytes.fromhex("89ce"):
        key = raw[6]
        return bytes(x ^ key for x in raw[7:]), dict(kind="xor-byte", prefix_hex=raw[:7].hex(), key=key)
    if raw[:2] == bytes.fromhex("9597"):
        return bytes((x >> 2 | x << 6) & 255 for x in raw[2:]), dict(kind="rotate-right-2", prefix_hex=raw[:2].hex())
    raise ValueError("Unsupported member envelope")


def encode_member(decoded, envelope):
    if envelope["kind"] == "xor-byte":
        body = bytes(x ^ envelope["key"] for x in decoded)
    elif envelope["kind"] == "rotate-right-2":
        body = bytes((x << 2 | x >> 6) & 255 for x in decoded)
    else:
        raise ValueError("Unknown envelope")
    return bytes.fromhex(envelope["prefix_hex"]) + body


def map_offset(offset, replacements):
    if any(start < offset < end for start, end, _ in replacements):
        raise ValueError("Relocation target inside replaced string")
    return offset + sum(len(new) - (end - start) for start, end, new in replacements if end <= offset)


def relocate_script(decoded, replacements, *, text_only=True):
    """Replace decoded text spans and relocate every label-table offset."""
    table_size = int.from_bytes(decoded[:2], "big")
    output = bytearray()
    cursor = 0
    changes = []
    for start, end, replacement in sorted(replacements):
        if not cursor <= start <= end <= len(decoded) or start < table_size:
            raise ValueError("Invalid replacement span")
        if text_only and b"\0" in replacement:
            raise ValueError("Embedded string terminator")
        output.extend(decoded[cursor:start])
        output.extend(replacement)
        changes.append((start, end, len(replacement) - (end - start)))
        cursor = end
    output.extend(decoded[cursor:])
    if len(output) + 7 > 65535:
        raise ValueError("Script exceeds the loader's 65535-byte member limit")
    for pos in range(2, table_size, 2):
        old = table_size + int.from_bytes(decoded[pos:pos + 2], "big")
        if any(start < old < end for start, end, _ in changes):
            raise ValueError("Label points inside replaced text")
        shift = sum(delta for _, end, delta in changes if end <= old)
        value = old + shift - table_size
        output[pos:pos + 2] = value.to_bytes(2, "big")
    return bytes(output)


def pack_archive(original, member_data):
    members = archive_members(original)
    result = bytearray(original[:members[0]["start"]])
    for member in members:
        result[member["pointer_offset"]:member["pointer_offset"] + 4] = len(result).to_bytes(4, "little")
        result.extend(member_data[member["name"]])
    sentinel = members[-1]["pointer_offset"] + 16
    result[sentinel:sentinel + 4] = len(result).to_bytes(4, "little")
    archive_members(result)
    return bytes(result)


class ScriptReader:
    def __init__(self, executable, edition):
        if executable[:2] != b"MZ":
            raise ValueError("Not a DOS executable")
        header = int.from_bytes(executable[8:10], "little") * 16
        self.char_offset = header + (0x1F13 if edition == "cd" else 0x1E7F)
        self.char_table = executable[self.char_offset:self.char_offset + 256]
        length_offset = header + (0x5BE9 if edition == "cd" else 0x5BAC)
        self.lengths = executable[length_offset:length_offset + 240]
        if self.char_table[8:10] != bytes.fromhex("8145") or self.lengths[0x36] != 17:
            raise ValueError("Unrecognized executable tables")

    def decode_text(self, raw, compact=True):
        text = []
        pos = 0
        while pos < len(raw):
            value = raw[pos]
            if compact and value < 0x80:
                if value == 0x20:
                    # The renderer skips this byte; keep it as a lossless token.
                    text.append("{raw:20}")
                else:
                    code = self.char_table[value * 2:value * 2 + 2]
                    try:
                        char = code.decode("cp932")
                        if len(char) != 1 or char in "{}\r\n\0":
                            raise ValueError()
                        text.append(char)
                    except (UnicodeDecodeError, ValueError):
                        text.append("{raw:" + raw[pos:pos + 1].hex() + "}")
                pos += 1
            else:
                size = 2 if (0x81 <= value <= 0x9F or 0xE0 <= value <= 0xFC) else 1
                code = raw[pos:pos + size]
                try:
                    char = code.decode("cp932")
                    if any(c in "{}\r\n\0" for c in char):
                        raise ValueError()
                    text.append(char)
                except (UnicodeDecodeError, ValueError):
                    text.append("{raw:" + code.hex() + "}")
                pos += size
        return "".join(text)

    def original_units(self, raw, compact):
        """Keep original compact/fullwidth spellings, including duplicate glyphs."""
        units = []
        pos = 0
        while pos < len(raw):
            value = raw[pos]
            size = 1 if compact and value < 128 else (2 if 0x81 <= value <= 0x9F or 0xE0 <= value <= 0xFC else 1)
            code = raw[pos:pos + size]
            units.append(dict(text=self.decode_text(code, compact), hex=code.hex()))
            pos += size
        if bytes.fromhex("".join(u["hex"] for u in units)) != raw:
            raise ValueError("Text byte round-trip failed")
        return units

    def scan(self, data):
        """Mirror the executable's instruction-skip routines, not a text regex."""
        table_size = int.from_bytes(data[:2], "big")
        if table_size < 2 or table_size % 2 or table_size > len(data):
            raise ValueError("Invalid label table")
        pointers = [int.from_bytes(data[p:p + 2], "big") for p in range(2, table_size, 2)]
        if any(table_size + p > len(data) for p in pointers):
            raise ValueError("Label outside script")
        spans, instructions = [], []
        pos = table_size

        def string(at, kind="text", compact=True):
            end = data.index(0, at)
            if end > at:
                spans.append(dict(start=at, end=end, kind=kind, compact=compact))
            return end + 1

        def cstring(at):
            return data.index(0, at) + 1

        def text_command(at):
            while at < len(data):
                value = data[at]
                at += 1
                if value == 0:
                    return at
                if value == 0xFF:
                    at = string(at)
                elif value in (1, 4, 7, 8, 11, 12):
                    at += 1
                elif value in (9, 10):
                    at += 3
                elif value >= 13:
                    return at - 1
            raise ValueError("Unterminated text command")

        string_ops = {0x16, 0x18, 0x19, 0x38, 0x50, 0x51, 0x52,
                      0x84, 0x87, 0xA3, 0xC0, 0xC1, 0xD0, 0xD1,
                      0x96, 0x97, 0x66}
        while pos < len(data):
            start = pos
            op = data[pos]
            pos += 1
            if op == 0xFF:
                # End marker / unused trailing bytes are preserved verbatim.
                instructions.append(dict(start=start, end=pos, opcode=op))
                continue
            if op in (0x28, 0x2B):
                pos += 2
            elif op in (0x15, 0x92, 0xA0):
                pass  # Conditional/repeat block marker; operands are commands.
            elif op in string_ops:
                pos = cstring(pos) + 1
            elif op == 0x33:
                pos = cstring(pos)
                value = data[pos]
                pos += 1 + (4 if value >= 2 else 0)
            elif op == 0x61:
                pos = cstring(pos) + 2
            elif op == 0x64:
                pos = cstring(pos) + 7
            elif op == 0x4A:
                pos += 1
                while data[pos] != 0xFF:
                    pos += 2 + data[pos + 1]
                pos += 1
            elif op == 0x70:
                pos = text_command(pos)
            elif op == 0x71:
                pos = text_command(pos + 4)
            elif op == 0xA5:
                pos = cstring(pos + 12) + 1
            elif op == 0xA8:
                pos = cstring(pos + 2) + 1
            elif op == 0x22:
                pos = cstring(pos + 1)
            elif op == 0x25:
                pos = string(pos, "text_direct")
            elif op == 0x93:
                pos = cstring(pos) + 4
            elif op == 0x98:
                pos += 2
                while data[pos] != 4:
                    pos += 3
                pos += 1
            elif op == 0x99:
                pos += 5
                while data[pos] != 0xFF:
                    value = data[pos]
                    pos += 1 + (2 if value == 0 else 3 if value == 1 else 5)
                pos += 1
            elif op == 0xE0:
                pos = cstring(pos) + 7
            elif op == 0xD9:
                pos = cstring(pos) + 6
            elif op == 0xC4:
                pos = cstring(pos + 1) + 1
            elif op == 0xC3:
                count = data[pos] * data[pos + 1]
                pos += 2
                if data[pos] & 2:
                    count *= 2
                pos += count
            elif op == 0x76:
                pos += 4
                while data[pos]:
                    value = data[pos]
                    pos += 1
                    if value == 1:
                        pos += 1
                    else:
                        while data[pos] >= 10:
                            pos += 1
                pos += 1
            elif op < len(self.lengths):
                pos = start + self.lengths[op]
            else:
                raise ValueError(f"Unknown opcode {op:02X} at {start:X}")
            if pos > len(data) or pos <= start:
                raise ValueError(f"Instruction outside script at {start:X}")
            instructions.append(dict(start=start, end=pos, opcode=op))
        boundaries = {i["start"] for i in instructions} | {len(data)}
        bad_labels = [i for i, p in enumerate(pointers) if table_size + p not in boundaries]
        return spans, dict(table_size=table_size, pointers=pointers,
                           instructions=instructions, labels_inside_instructions=bad_labels)


def create_documents(archive, executable, edition):
    reader = ScriptReader(executable, edition)
    entries, metadata, members, issues = [], [], [], []
    rebuilt = bytearray(archive)
    resized_members = {}
    growth_checks = []
    for member in archive_members(archive):
        raw = archive[member["start"]:member["end"]]
        decoded, envelope = decode_member(raw)
        if encode_member(decoded, envelope) != raw:
            raise ValueError("Member encoding round-trip failed")
        member_info = dict(**member, envelope=envelope, decoded_size=len(decoded),
                           sha256=sha256(raw))
        if envelope["kind"] == "xor-byte":
            spans, structure = reader.scan(decoded)
            if structure["labels_inside_instructions"]:
                raise ValueError(f"Labels inside instructions: {member['name']}")
            member_info.update(structure)
            # A real size-changing rebuild checks every relocated label and the parser.
            if spans:
                first = spans[0]
                enlarged = decoded[first["start"]:first["end"]] + bytes.fromhex("82a0")
                resized = relocate_script(decoded, [(first["start"], first["end"], enlarged)])
                _, check = reader.scan(resized)
                if check["labels_inside_instructions"]:
                    raise ValueError("Size-changing relocation broke instruction boundaries")
                restored = relocate_script(resized, [(first["start"], first["end"] + 2, decoded[first["start"]:first["end"]])])
                if restored != decoded:
                    raise ValueError("Size-changing relocation is not reversible")
                resized_members[member["name"]] = encode_member(resized, envelope)
                growth_checks.append(member["name"])
            voice_pattern = re.compile(rb"\x41\x15\x40(..)\x70\x05\x66([A-Z][0-9]{3})\x00\x00\x67\x28(..)", re.S)
            blocks = []
            for match in voice_pattern.finditer(decoded):
                text_label = int.from_bytes(match.group(1), "big")
                end_label = int.from_bytes(match.group(3), "big")
                if max(text_label, end_label) >= len(structure["pointers"]):
                    raise ValueError("Invalid voice branch label")
                text_start = structure["table_size"] + structure["pointers"][text_label]
                text_end = structure["table_size"] + structure["pointers"][end_label]
                blocks.append(dict(start=match.start(), voice=match.group(2).decode(),
                                   text_label=text_label, end_label=end_label,
                                   text_start=text_start, text_end=text_end,
                                   jump_operand_start=match.start(3)))
            member_info["voice_text_branches"] = blocks
        else:
            spans = []
            position = 0
            while position < len(decoded) and decoded[position] != 0x1A:
                end = decoded.index(0, position)
                spans.append(dict(start=position, end=end, kind="speaker" if "NAME" in member["name"] else "ui", compact=False))
                position = end + 1
            member_info["trailing_hex"] = decoded[position:].hex()
        for index, span in enumerate(spans):
            raw_text = decoded[span["start"]:span["end"]]
            original = reader.decode_text(raw_text, span["compact"])
            entry_id = f"{member['name']}:{index:05d}"
            entry = dict(id=entry_id, kind=span["kind"], original=original, translation="")
            voices = [v["voice"] for v in member_info.get("voice_text_branches", [])
                      if v["text_start"] <= span["start"] < v["text_end"]]
            if voices:
                entry["voice"] = voices[0]
            entries.append(entry)
            metadata.append(dict(id=entry_id, member=member["name"], **span,
                                 original_hex=raw_text.hex(), terminator_hex="00",
                                 original_units=reader.original_units(raw_text, span["compact"])))
            if "{raw:" in original:
                issues.append(dict(id=entry_id, reason="Preserved nonstandard character bytes", original=original))
        rebuilt[member["start"]:member["end"]] = encode_member(decoded, envelope)
        resized_members.setdefault(member["name"], raw)
        members.append(member_info)
    if bytes(rebuilt) != archive:
        raise ValueError("Archive round-trip failed")
    if pack_archive(archive, {m["name"]: archive[m["start"]:m["end"]] for m in members}) != archive:
        raise ValueError("Archive directory rebuild failed")
    grown_archive = pack_archive(archive, resized_members)
    for member in archive_members(grown_archive):
        if grown_archive[member["start"]:member["end"]] != resized_members[member["name"]]:
            raise ValueError("Size-changing archive offsets are incorrect")
    info = dict(format="raidy-script-info-v1", edition=edition,
                source_sha256=sha256(archive), executable_sha256=sha256(executable),
                variable_length=True, max_encoded_member_bytes=65535,
                character_table_hex=reader.char_table.hex(), members=members, entries=metadata)
    lang = dict(format="raidy-script-lang-v1", edition=edition, entries=entries)
    report = dict(edition=edition, members=len(members), entries=len(entries),
                  archive_roundtrip=True, issues=issues,
                  text_bytes_roundtrip=True, size_changing_relocation_checked=growth_checks,
                  archive_growth_checked=len(grown_archive) - len(archive),
                  voice_text_branches=sum(len(m.get("voice_text_branches", [])) for m in members),
                  label_issues={m["name"]: m["labels_inside_instructions"] for m in members if m.get("labels_inside_instructions")})
    return info, lang, report
