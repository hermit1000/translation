"""Briganty editable dialogue, layout limits and source-preserving rebuilding."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re

from module.decoding import decode
from module.content import Content


FORMAT = "briganty-sxt-lang-v1"
INFO_FORMAT = "briganty-sxt-info-v1"
ENCODING = "lzss:briganty"
LIMITS = {"columns": 24, "rows": 4, "max_entry_bytes": 512, "max_file_bytes": 65520}
SPEAKER = re.compile(r"^【[^】]+】")


def write_json(path: Path, value: dict) -> None:
    with path.open("w", encoding="utf-8", newline="\r\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def load_language(path: Path) -> dict:
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("format") != FORMAT:
        raise ValueError(f"Unexpected lang format: {path}")
    seen = set()
    for entry in document["entries"]:
        if entry["id"] in seen:
            raise ValueError(f"Duplicate entry: {path}:{entry['id']}")
        seen.add(entry["id"])
        if not isinstance(entry["original"], str) or not isinstance(entry["translation"], str):
            raise ValueError(f"Invalid text: {path}:{entry['id']}")
    limits_for(document)
    return document


def limits_for(document: dict) -> dict:
    limits = dict(LIMITS, **document.get("limits", {}))
    if set(limits) != set(LIMITS) or any(type(v) is not int or v <= 0 for v in limits.values()):
        raise ValueError("Invalid dialogue limits")
    if limits["max_file_bytes"] > LIMITS["max_file_bytes"]:
        raise ValueError("SXT file limit must not exceed 65520 bytes")
    return limits


def trim_wrap_spaces(text: str, columns: int, start_column: int = 0) -> str:
    """Drop spaces after a full display row without editing the stored text."""
    result = []
    column = start_column
    for char in text.replace("\r\n", "\n"):
        if char == "\n":
            column = 0
        else:
            if column == columns:
                if char in (" ", "\u3000"):
                    continue
                column = 0
            column += 1
        result.append(char)
    return "".join(result)


def encode_text(text: str, font, *, columns: int | None = None, start_column: int = 0) -> bytes:
    """Only DBCS glyphs and explicit line breaks may be introduced by editing."""
    output = bytearray()
    if columns is not None:
        text = trim_wrap_spaces(text, columns, start_column)
    for char in text.replace("\r\n", "\n"):
        if char == "\n":
            output.append(ord("n"))
            continue
        code = font.get_code("_" if char == " " else char)
        if code is None:
            raise ValueError(f"Character is absent from the font table: {char!r}")
        raw = bytes.fromhex(code)
        if len(raw) != 2 or not (0x81 <= raw[0] <= 0x9F or 0xE0 <= raw[0] <= 0xEF):
            raise ValueError(f"Character cannot be read by the SXT renderer: {char!r} ({code})")
        if not 0x40 <= raw[1] <= 0xFC or raw[1] == 0x7F:
            raise ValueError(f"Invalid DBCS trail byte: {char!r} ({code})")
        output.extend(raw)
    return bytes(output)


def layout(text: str, limits: dict, *, start_column: int = 0) -> dict:
    lines = text.replace("\r\n", "\n").split("\n")
    widths = [len(line) for line in lines]
    rows = overflow = 0
    for index, width in enumerate(widths):
        prefix = start_column if index == 0 else 0
        available = max(0, (limits["rows"] - rows) * limits["columns"] - prefix)
        overflow += max(0, width - available)
        rows += max(1, math.ceil((prefix + width) / limits["columns"]))
    return {"characters": sum(widths), "wrapped_rows": rows,
            "pages": math.ceil(rows / limits["rows"]), "columns": limits["columns"], "rows": limits["rows"],
            "overflow_characters": overflow}


def message_layouts(raw: bytes, limits: dict) -> list[dict]:
    """Count the whole window between c/q, including adjacent text records."""
    messages = []
    position = start = column = row = used_rows = characters = overflow = 0
    while position < len(raw):
        value = raw[position]
        if 0x81 <= value <= 0x9F or 0xE0 <= value <= 0xEF or value == 9:
            if position + 1 >= len(raw):
                raise ValueError("Truncated SXT glyph")
            if column == limits["columns"]:
                column = 0
                row += 1
            column += 1
            characters += 1
            if row >= limits["rows"]:
                overflow += 1
            used_rows = row + 1
            position += 2
            continue
        if value == ord("n") and column:
            row += 1
            column = 0
        if value in (ord("c"), ord("q")):
            messages.append(dict(offset=start, end=position + 1, characters=characters, wrapped_rows=used_rows,
                                 overflow_characters=overflow))
            column = row = used_rows = characters = overflow = 0
            start = position + 1
        elif value not in (ord("n"), ord("k")):
            raise ValueError(f"Unknown SXT command {value:02X} at {position:05X}")
        position += 1
    if start < len(raw):
        messages.append(dict(offset=start, end=len(raw), characters=characters, wrapped_rows=used_rows,
                             overflow_characters=overflow))
    return messages


def validate_translation(original: str, text: str, limits: dict, font=None, *, start_column: int = 0) -> dict:
    if text in ("", "@keep"):
        return {"status": "untranslated" if text == "" else "kept"}
    if not text.strip():
        raise ValueError("A translation cannot contain only whitespace; use @keep to retain the source")
    if SPEAKER.match(original) and not SPEAKER.match(text):
        raise ValueError("The translation must retain a speaker prefix in the form 【name】")
    text = trim_wrap_spaces(text, limits["columns"], start_column)
    metrics = layout(text, limits, start_column=start_column)
    if metrics["wrapped_rows"] > limits["rows"]:
        raise ValueError(f"Dialogue needs {metrics['wrapped_rows']} rows; limit is "
                         f"{limits['columns']} characters x {limits['rows']} rows (including the speaker); "
                         f"characters: {metrics['characters']}, capacity: {limits['columns'] * limits['rows']}, "
                         f"overflow: {metrics['overflow_characters']} characters "
                         f"(current line layout, start column: {start_column})")
    size = len(encode_text(text, font)) if font is not None else len(text.replace("\r\n", "\n").replace("\n", "")) * 2 + text.count("\n")
    if size > limits["max_entry_bytes"]:
        raise ValueError(f"Dialogue is {size} bytes; limit is {limits['max_entry_bytes']}")
    return dict(metrics, encoded_bytes=size, status="translated")


def advance_column(data: bytes, column: int, columns: int) -> int:
    """Track the renderer position across original commands and text records."""
    position = 0
    while position < len(data):
        value = data[position]
        if 0x81 <= value <= 0x9F or 0xE0 <= value <= 0xEF or value == 9:
            column = (column % columns) + 1
            position += 2
        else:
            if value in (ord("n"), ord("c"), ord("q")):
                column = 0
            position += 1
    return column


def create_documents(source: Path, source_script: dict, old_translation: dict, source_font) -> tuple[dict, dict]:
    compressed = source.read_bytes()
    raw = bytes(decode(compressed, ENCODING))
    records, entries = [], []
    last = 0
    for address, value in sorted(source_script.items()):
        if "=" not in address:
            continue
        start, end = (int(part, 16) for part in address.split("="))
        if start < last or end < start or end >= len(raw):
            raise ValueError(f"Invalid source range: {source.name}:{address}")
        # Existing address JSON may contain a #description suffix.
        original = Content.parse(value).text
        if encode_text(original, source_font) != raw[start:end + 1]:
            raise ValueError(f"Source text mismatch: {source.name}:{address}")
        previous = Content.parse(old_translation.get(address, value)).text
        translation = previous if previous != original else ""
        identifier = f"text:{start:05X}"
        records.append(dict(id=identifier, offset=f"{start:05X}", end=f"{end:05X}",
                            original=original, raw_hex=raw[start:end + 1].hex().upper()))
        entries.append(dict(id=identifier, original=original, translation=translation))
        if raw[last:start] == b"\x09\x09":
            entries[-1]["separator_before"] = "{_}"
        last = end + 1
    info = dict(format=INFO_FORMAT, source_file=source.name,
                source_sha256=hashlib.sha256(compressed).hexdigest(),
                decoded_sha256=hashlib.sha256(raw).hexdigest(), encoding=ENCODING, records=records)
    lang = dict(format=FORMAT, source_info=f"{source.name}_info.json", limits=dict(LIMITS), entries=entries)
    return info, lang


def rebuild(source: bytes, info: dict, document: dict, font) -> tuple[bytes, dict]:
    if info.get("format") != INFO_FORMAT or info.get("encoding") != ENCODING:
        raise ValueError("Unexpected Briganty info format/encoding")
    if document.get("format") != FORMAT or document.get("source_info") != info["source_file"] + "_info.json":
        raise ValueError("Lang document refers to a different source info")
    if hashlib.sha256(source).hexdigest() != info["source_sha256"]:
        raise ValueError("Source SXT SHA-256 does not match the info JSON")
    raw = bytes(decode(source, ENCODING))
    if hashlib.sha256(raw).hexdigest() != info["decoded_sha256"]:
        raise ValueError("Decoded SXT SHA-256 does not match the info JSON")
    entries = {entry["id"]: entry for entry in document["entries"]}
    if len(entries) != len(document["entries"]) or set(entries) != {r["id"] for r in info["records"]}:
        raise ValueError("Missing, unknown or duplicate lang entries")
    limits = limits_for(document)
    output = bytearray()
    last = 0
    column = 0
    previous_translated = False
    normalized_separators = 0
    report = []
    for record in info["records"]:
        entry = entries[record["id"]]
        start, end = int(record["offset"], 16), int(record["end"], 16)
        if start < last or end < start or end >= len(raw):
            raise ValueError(f"Invalid/overlapping info range: {record['id']}")
        original = raw[start:end + 1]
        if original != bytes.fromhex(record["raw_hex"]) or entry["original"] != record["original"]:
            raise ValueError(f"Original text/bytes mismatch: {record['id']}")
        gap = raw[last:start]
        separator = entry.get("separator_before")  # Editor-only join marker, never rendered.
        if separator is not None and (separator != "{_}" or gap != b"\x09\x09"):
            raise ValueError(f"{record['id']}: separator_before must mark an original 0909 boundary with {{_}}")
        translated = entry["translation"] not in ("", "@keep")
        if gap == b"\x09\x09" and (previous_translated or translated):
            # These records continue the same dialogue. Native 0909 reaches
            # the Korean glyph renderer; omit it without adding a space.
            gap = b""
            normalized_separators += 1
        column = advance_column(gap, column, limits["columns"])
        try:
            metrics = validate_translation(entry["original"], entry["translation"], limits, font,
                                           start_column=column)
        except ValueError as exc:
            raise ValueError(f"{record['id']}: {exc}") from exc
        replacement = original if entry["translation"] in ("", "@keep") else encode_text(
            entry["translation"], font, columns=limits["columns"], start_column=column)
        output.extend(gap)
        output.extend(replacement)
        column = advance_column(replacement, column, limits["columns"])
        last = end + 1
        previous_translated = translated
        report.append(dict(id=record["id"], original_layout=layout(entry["original"], limits), **metrics))
    output.extend(raw[last:])
    def controls(data):
        result = []
        position = 0
        while position < len(data):
            value = data[position]
            if (0x81 <= value <= 0x9F or 0xE0 <= value <= 0xEF
                    or data[position:position + 2] == b"\x09\x09"):
                position += 2
            else:
                if value != ord("n"):
                    result.append(value)
                position += 1
        return result
    if controls(raw) != controls(output):
        raise ValueError("SXT command sequence changed")
    if len(output) > limits["max_file_bytes"]:
        raise ValueError(f"SXT body is {len(output)} bytes; limit is {limits['max_file_bytes']}")
    before, after = message_layouts(raw, limits), message_layouts(output, limits)
    if len(before) != len(after):
        raise ValueError("SXT message boundaries changed")
    messages = []
    for index, (old, new) in enumerate(zip(before, after)):
        changed = raw[old["offset"]:old["end"]] != output[new["offset"]:new["end"]]
        if changed and new["wrapped_rows"] > limits["rows"]:
            raise ValueError(f"message:{index:04d} at {old['offset']:05X}: combined dialogue needs "
                             f"{new['wrapped_rows']} rows; limit is {limits['rows']}; "
                             f"characters: {new['characters']}, capacity: {limits['columns'] * limits['rows']}, "
                             f"overflow: {new['overflow_characters']} characters (current line layout)")
        messages.append(dict(id=f"message:{index:04d}", original_offset=f"{old['offset']:05X}",
                             original_rows=old["wrapped_rows"], output_rows=new["wrapped_rows"],
                             overflow_characters=new["overflow_characters"],
                             changed=changed, exceeds_display_limit=new["wrapped_rows"] > limits["rows"]))
    return bytes(output), dict(entries=report, messages=messages,
                              normalized_separators=normalized_separators)
