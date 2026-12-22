"""Encode Duellist's text pools and fixed fields from lang JSON."""

from collections import Counter
import hashlib
import re
import struct
import unicodedata

from module.font_table import FontTable
from gspecific.duellist.prepare_scripts import CODE_ROOT, create_documents


PLACEHOLDER = re.compile(r"\{(\d+)\}")


def is_kept(entry):
    return entry["translation"] in ("", "@keep")


def validate_documents(raw, info, lang):
    expected_info, expected_lang, _ = create_documents(raw)
    if info != expected_info:
        raise ValueError("Info does not match the original executable")
    if not isinstance(lang.get("entries"), list):
        raise ValueError("Missing language entries")
    for entry in lang["entries"]:
        if not isinstance(entry.get("translation"), str):
            raise ValueError("Translation must be a string")
    probe = dict(lang, entries=[dict(e, translation="") for e in lang["entries"]])
    if probe != expected_lang:
        raise ValueError("Language IDs, original text, order or limits have changed")


def valid_code(code):
    if len(code) != 4:
        return False
    try:
        lead, trail = bytes.fromhex(code)
    except ValueError:
        return False
    return (0x81 <= lead <= 0x9F or 0xE0 <= lead <= 0xEF) and (
        0x40 <= trail <= 0xFC and trail != 0x7F)


class GlyphEncoder:
    """Use kor-jin, extending its unassigned slots without replacing glyphs."""

    def __init__(self, font_path, custom, entries, metadata):
        self.font = FontTable(font_path)
        self.source_font = FontTable(CODE_ROOT / "font_table/font_table-jpn.json")
        self.custom = dict(custom)
        self.glyphs = dict(self.font.code2char)
        for code, character in custom.items():
            if not valid_code(code) or not isinstance(character, str) or len(character) != 1:
                raise ValueError(f"Invalid custom character mapping: {code}")
            if code in self.glyphs and self.glyphs[code] != character:
                raise ValueError(f"Custom mapping replaces an existing glyph: {code}")
            self.glyphs[code] = character
        self.codes = {character: code for code, character in self.glyphs.items()}
        self.required = {}
        reserved = set(self.glyphs)
        # Preserve all source slots when allocating auxiliary glyphs.
        for record in metadata:
            data = bytes.fromhex(record["original_hex"])
            position = 0
            while position < len(data):
                value = data[position]
                if value >= 0xF0:
                    position += 2 if value == 0xF7 else 1
                elif value >= 0x80:
                    reserved.add(data[position:position + 2].hex().upper())
                    position += 2
                else:
                    position += 1
        free = (f"{lead:02X}{trail:02X}" for lead in range(0xE0, 0xF0)
                for trail in range(0x40, 0xFD) if trail != 0x7F)
        needed = sorted({char for e in entries if not is_kept(e)
                         for char in PLACEHOLDER.sub("", e["translation"])
                         if ord(char) >= 128})
        for character in needed:
            canonical = "_" if character == "\u3000" else character
            code = self.codes.get(canonical)
            if code is None:
                folded = unicodedata.normalize("NFKC", character)
                if len(folded) == 1:
                    code = self.codes.get(folded)
            if code is None:
                original_code = self.source_font.get_code(canonical)
                if original_code and original_code not in self.glyphs and valid_code(original_code):
                    code = original_code
                else:
                    code = next((candidate for candidate in free if candidate not in reserved), None)
                if code is None:
                    raise ValueError("No free two-byte glyph slots")
                reserved.add(code)
                self.custom[code] = canonical
                self.glyphs[code] = canonical
                self.codes[canonical] = code
            if not valid_code(code):
                raise ValueError(f"Glyph code collides with text commands: {character!r} -> {code}")
            self.codes[character] = code

    def character(self, character):
        if 0x20 <= ord(character) <= 0x7E:
            return character.encode("ascii")
        code = self.codes.get(character)
        if code is None or not valid_code(code):
            raise ValueError(f"Unsupported character: {character!r}")
        self.required[code] = self.glyphs[code]
        return bytes.fromhex(code)


def encode_entry(entry, record, encoder):
    text = entry["translation"]
    if Counter(PLACEHOLDER.findall(text)) != Counter(PLACEHOLDER.findall(entry["original"])):
        raise ValueError(f"Control placeholders differ: {entry['id']}")
    output = bytearray()
    position = 0
    columns = lines = 0
    max_columns = entry.get("limits", {}).get("max_halfwidth_columns", 72)
    while position < len(text):
        # The game wraps before reading the next byte, including an explicit
        # newline command. A full line followed by F0 therefore skips a row.
        if columns >= max_columns:
            lines += 1
            columns = 0
        match = PLACEHOLDER.match(text, position)
        if match:
            index = int(match[1])
            if index >= len(record["commands"]):
                raise ValueError(f"Unknown command placeholder: {entry['id']}")
            output.extend(bytes.fromhex(record["commands"][index]))
            position = match.end()
            continue
        char = text[position]
        if char == "\n":
            if record["storage"] == "fixed":
                raise ValueError(f"Newline in fixed field: {entry['id']}")
            output.append(0xF0)
            lines += 1
            columns = 0
        else:
            if char in "{}\x00\r\t" or ord(char) < 0x20:
                raise ValueError(f"Unsupported control character: {entry['id']}")
            encoded = encoder.character(char)
            columns += len(encoded)
            if columns > max_columns:
                raise ValueError(f"Fullwidth glyph crosses line boundary: {entry['id']}")
            output.extend(encoded)
        position += 1
    if "max_lines" in entry.get("limits", {}) and lines + 1 > entry["limits"]["max_lines"]:
        raise ValueError(f"Too many display lines: {entry['id']} ({lines + 1})")
    if record["storage"] == "fixed" and len(output) != entry["limits"]["exact_bytes"]:
        raise ValueError(f"Fixed byte length differs: {entry['id']}: "
                         f"{len(output)} != {entry['limits']['exact_bytes']}")
    if entry["kind"] == "system" and b"$" in output:
        raise ValueError("DOS system message contains an early dollar terminator")
    return bytes(output)


def rebuild(raw, info, lang, encoder):
    if info.get("compression") == "EXEPACK":
        from gspecific.duellist.powerup_scripts import rebuild_powerup

        return rebuild_powerup(raw, info, lang, encoder)
    validate_documents(raw, info, lang)
    output = bytearray(raw)
    allowed = bytearray(len(raw))
    payloads = {}
    for entry, record in zip(lang["entries"], info["entries"]):
        payloads[entry["id"]] = (bytes.fromhex(record["original_hex"]) if is_kept(entry)
                                  else encode_entry(entry, record, encoder))
    segments, pools = [], []
    for pool in info["pools"]:
        cursor = pool["start"]
        selected = [r for r in info["entries"] if r.get("pool") == pool["id"]]
        used = sum(len(payloads[r["id"]]) + 1 for r in selected)
        if used > pool["max_bytes"]:
            raise ValueError(f"{pool['id']} pool overflow: {used} > {pool['max_bytes']}")
        output[pool["start"]:pool["end"]] = b"\0" * pool["max_bytes"]
        allowed[pool["start"]:pool["end"]] = b"\1" * pool["max_bytes"]
        allowed[pool["pointer_table_start"]:pool["pointer_table_end"]] = b"\1" * (
            pool["pointer_table_end"] - pool["pointer_table_start"])
        for record in selected:
            payload = payloads[record["id"]]
            end = cursor + len(payload)
            output[cursor:end] = payload
            pointer = cursor - info["data_base"]
            if not 0 <= pointer <= 0xFFFF:
                raise ValueError("Text pointer is outside the data segment")
            for position in record["pointer_offsets"]:
                struct.pack_into("<H", output, position, pointer)
            segments.append(dict(id=record["id"], start=cursor, end=end,
                                 pointer_offsets=record["pointer_offsets"]))
            cursor = end + 1
        pools.append(dict(id=pool["id"], used_bytes=used, max_bytes=pool["max_bytes"]))
    for record in info["entries"]:
        if record["storage"] != "fixed":
            continue
        start, end = record["start"], record["end"]
        payload = payloads[record["id"]]
        if len(payload) != end - start:
            raise ValueError(f"Fixed field size differs: {record['id']}")
        output[start:end] = payload
        allowed[start:end] = b"\1" * (end - start)
        segments.append(dict(id=record["id"], start=start, end=end))
    if len(output) != len(raw) or any(a != b and not flag for a, b, flag in zip(raw, output, allowed)):
        raise ValueError("Bytes outside the permitted text/pointer regions changed")
    for segment in segments:
        start, end = segment["start"], segment["end"]
        if output[start:end] != payloads[segment["id"]]:
            raise ValueError("Encoded payload verification failed")
        if "pointer_offsets" in segment:
            if output[end] != 0:
                raise ValueError("Text terminator verification failed")
            for position in segment["pointer_offsets"]:
                if struct.unpack_from("<H", output, position)[0] + info["data_base"] != start:
                    raise ValueError("Text pointer verification failed")
    report = dict(entries=len(lang["entries"]), translated=sum(not is_kept(e) for e in lang["entries"]),
                  pools=pools, fixed_fields=sum(r["storage"] == "fixed" for r in info["entries"]),
                  source_sha256=hashlib.sha256(raw).hexdigest(),
                  output_sha256=hashlib.sha256(output).hexdigest(), output_bytes=len(output),
                  non_text_bytes_unchanged=True, pointers_verified=True, segments=segments)
    return bytes(output), report
