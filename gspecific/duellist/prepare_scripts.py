"""Prepare Duellist dialogue and fixed-address UI JSON without overwriting edits."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct

from module.font_table import FontTable


CODE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WORKSPACE = CODE_ROOT.parent / "workspace10"
DATA_BASE = 0x95A0
POOLS = (
    ("dialogue", 0x17DCC, 0x17E08, 0x17E08, 0x1862E),
    ("credits", 0x1862E, 0x18676, 0x18676, 0x18B4C),
)


def write_json(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\r\n") as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def decode_text(raw):
    parts, commands = [], []
    position = 0
    while position < len(raw):
        value = raw[position]
        if value == 0xF0:
            parts.append("\n")
            position += 1
        elif value >= 0xF0:
            size = 2 if value == 0xF7 else 1
            command = raw[position : position + size]
            if len(command) != size:
                raise ValueError("Truncated text command")
            parts.append("{" + str(len(commands)) + "}")
            commands.append(command.hex())
            position += size
        else:
            size = 2 if value >= 0x80 else 1
            character = raw[position : position + size].decode("cp932")
            if any(c in "{}\x00\r\n" for c in character):
                raise ValueError("Unexpected text metacharacter")
            parts.append(character)
            position += size
    return "".join(parts), commands


def restore_text(text, commands):
    output = bytearray()
    for piece in re.split(r"(\{\d+\}|\n)", text):
        if piece == "\n":
            output.append(0xF0)
        elif re.fullmatch(r"\{\d+\}", piece):
            output.extend(bytes.fromhex(commands[int(piece[1:-1])]))
        else:
            output.extend(piece.encode("cp932"))
    return bytes(output)


def fixed_text(raw, font):
    result = []
    position = 0
    while position < len(raw):
        value = raw[position]
        size = 2 if 0x81 <= value <= 0x9F or 0xE0 <= value <= 0xEF else 1
        code = raw[position : position + size].hex().upper()
        character = font.get_char(code) if size == 2 else font.get_char_ascii(code)
        if character is None or any(c in character for c in "|#{}"):
            raise ValueError(f"Unsupported fixed string code: {code}")
        result.append(character if size == 2 else "|" + character)
        position += size
    text = "".join(result)
    if bytes.fromhex("".join(font.get_codes(text))) != raw:
        raise ValueError("Fixed string font mapping is not reversible")
    return text


def create_documents(data):
    if data[:2] == b"MZ" and data[0xA27E:0xA280] == b"RB":
        from gspecific.duellist.powerup_scripts import create_powerup_documents

        return create_powerup_documents(data)
    if data[:2] != b"MZ" or data[0x200:0x207] != bytes.fromhex("b83a098ed88ec0"):
        raise ValueError("Unrecognized DUEL.EXE startup")
    entries, metadata, pools = [], [], []
    rebuilt = bytearray(data)
    for group, table_start, table_end, start, end in POOLS:
        slots = {}
        for position in range(table_start, table_end, 2):
            pointer = struct.unpack_from("<H", data, position)[0]
            offset = DATA_BASE + pointer
            if not start <= offset < end:
                raise ValueError(f"Pointer outside {group} pool")
            slots.setdefault(offset, []).append(position)
        cursor = start
        for index, (offset, pointers) in enumerate(sorted(slots.items())):
            if offset != cursor:
                raise ValueError(f"Gap or overlapping string in {group}")
            stop = data.index(0, offset, end)
            raw = data[offset:stop]
            original, commands = decode_text(raw)
            if restore_text(original, commands) != raw:
                raise ValueError("Dialogue round-trip failed")
            entry_id = f"{group}:{index:05d}"
            entry = dict(id=entry_id, kind=group, original=original, translation="")
            slot = (pointers[0] - table_start) // 2
            if group == "dialogue":
                section = "intro" if slot < 4 else "battle" if slot < 27 else "ending" if slot < 29 else "bonus"
                entry["section"] = section
                entry["limits"] = dict(max_halfwidth_columns=72, fullwidth_columns=36)
                if section in {"battle", "ending"}:
                    entry["limits"]["max_lines"] = 3 if section == "battle" else 4
            entries.append(entry)
            metadata.append(
                dict(
                    id=entry_id,
                    pool=group,
                    start=offset,
                    end=stop,
                    original_hex=raw.hex(),
                    terminator_hex="00",
                    commands=commands,
                    pointer_offsets=pointers,
                    pointer_indices=[(p - table_start) // 2 for p in pointers],
                    original_pointer=offset - DATA_BASE,
                )
            )
            rebuilt[offset:stop] = restore_text(original, commands)
            for pointer_offset in pointers:
                struct.pack_into("<H", rebuilt, pointer_offset, offset - DATA_BASE)
            cursor = stop + 1
        if cursor != end:
            raise ValueError(f"Unaccounted bytes at end of {group} pool")
        pools.append(
            dict(
                id=group,
                start=start,
                end=end,
                max_bytes=end - start,
                pointer_table_start=table_start,
                pointer_table_end=table_end,
                pointer_count=(table_end - table_start) // 2,
                unique_entries=len(slots),
            )
        )

    fixed_spans = []
    for table, count in ((0x14C79, 4), (0x14CCF, 3), (0x14D10, 8), (0x14D9A, 5)):
        if struct.unpack_from("<H", data, table)[0] != count:
            raise ValueError("Unrecognized UI table")
        for i in range(count):
            pointer = struct.unpack_from("<H", data, table + 2 + 2 * i)[0]
            start = DATA_BASE + pointer + 2  # Skip the VRAM position word.
            fixed_spans.append((start, data.index(0, start), "menu"))
    # MIYUKI's name lies outside the five-item menu table. CREDIT's digit is
    # rewritten at runtime, and the memory warning ends in DOS's dollar marker.
    fixed_spans.extend(((0x14DE5, 0x14DF1, "name"), (0x14C70, 0x14C77, "credit_label"), (0x14E01, 0x14E19, "system")))
    font = FontTable(CODE_ROOT / "font_table/font_table-jpn.json")
    fixed, fixed_metadata = {}, []
    previous = 0
    for start, end, kind in sorted(fixed_spans):
        if start < previous or not start < end <= POOLS[0][1]:
            raise ValueError("Overlapping or invalid fixed text span")
        raw = data[start:end]
        key = f"{start:05X}={end - 1:05X}"
        fixed[key] = fixed_text(raw, font)
        fixed_metadata.append(
            dict(
                address=key,
                kind=kind,
                start=start,
                end=end,
                original=raw.decode("cp932"),
                original_hex=raw.hex(),
                max_bytes=end - start,
                following_byte=f"{data[end]:02X}",
            )
        )
        rebuilt[start:end] = bytes.fromhex("".join(font.get_codes(fixed[key])))
        previous = end
    if rebuilt != data:
        raise ValueError("Untranslated executable reconstruction differs")
    info = dict(
        format="duellist-info-v1",
        source="DUEL.EXE",
        encoding="cp932",
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        end_convention="exclusive",
        data_base=DATA_BASE,
        pointer_encoding="uint16-le-relative-to-data-base",
        newline_hex="f0",
        pools=pools,
        entries=metadata,
        fixed_entries=fixed_metadata,
    )
    lang = dict(
        format="duellist-lang-v1",
        source_info="DUEL.EXE_info.json",
        resource="exe-text-pools",
        limits={p["id"]: dict(max_pool_bytes=p["max_bytes"], includes_terminators=True) for p in pools},
        entries=entries,
    )
    legacy = dict(info=info, lang=lang, jpn=fixed)
    fixed_entries, fixed_info = [], []
    for record in fixed_metadata:
        entry_id = f"fixed:{record['start']:05X}"
        fixed_entries.append(
            dict(
                id=entry_id,
                kind=record["kind"],
                section="ui",
                original=record["original"],
                translation="",
                limits=dict(exact_bytes=record["max_bytes"]),
            )
        )
        fixed_info.append(
            dict(
                id=entry_id,
                storage="fixed",
                start=record["start"],
                end=record["end"],
                original_hex=record["original_hex"],
                commands=[],
                following_byte=record["following_byte"],
            )
        )
    info = {key: value for key, value in info.items() if key != "fixed_entries"}
    info.update(format="duellist-info-v2", entries=[dict(record, storage="pool") for record in metadata] + fixed_info)
    lang = dict(lang, format="duellist-lang-v2", resource="exe-text", entries=entries + fixed_entries)
    return info, lang, legacy


def legacy_translation(text):
    """Convert common fixed JSON display notation to ordinary Unicode text."""
    if any(c in text for c in "#{}"):
        raise ValueError("Legacy translation contains unsupported macros")
    result = []
    position = 0
    while position < len(text):
        character = text[position]
        if character == "|":
            position += 1
            if position == len(text):
                raise ValueError("Incomplete legacy single-byte marker")
            character = text[position]
            result.append(" " if character == "_" else character)
        else:
            result.append("\u3000" if character == "_" else character)
        position += 1
    return "".join(result)


def prepare(workspace):
    data = (workspace / "jpn-pc98/DUEL.EXE").read_bytes()
    info, lang, legacy = create_documents(data)
    destination = workspace / "script-pc98"
    pending = []
    for suffix, document in (("info", info), ("lang", lang)):
        path = destination / f"DUEL.EXE_{suffix}.json"
        if path.exists():
            existing = json.loads(path.read_text(encoding="utf-8"))
            old_format = legacy is not None and existing.get("format") == legacy[suffix]["format"]
            expected = legacy[suffix] if old_format else document
            if suffix == "lang":
                if not all(isinstance(e.get("translation"), str) for e in existing["entries"]):
                    raise ValueError(f"Invalid translations: {path}")
                translations = {e["id"]: e["translation"] for e in existing["entries"]}
                existing = dict(existing, entries=[dict(e, translation="") for e in existing["entries"]])
            if existing != expected:
                raise ValueError(f"Existing document differs from source: {path}")
            if suffix == "lang":
                for entry in lang["entries"]:
                    entry["translation"] = translations.get(entry["id"], "")
            if old_format:
                pending.append((path, document))
        else:
            pending.append((path, document))
    obsolete = []
    by_id = {entry["id"]: entry for entry in lang["entries"]}
    for suffix in (("jpn", "kor") if legacy else ()):
        path = destination / f"DUEL.EXE_{suffix}.json"
        if not path.exists():
            continue
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing.keys() != legacy["jpn"].keys():
            raise ValueError(f"Legacy fixed addresses differ: {path}")
        for address, text in existing.items():
            if not isinstance(text, str):
                raise ValueError(f"Invalid legacy text: {path}:{address}")
            if suffix == "jpn" and text != legacy["jpn"][address]:
                raise ValueError(f"Legacy original differs: {path}:{address}")
            if suffix == "kor" and text != legacy["jpn"][address]:
                entry = by_id["fixed:" + address.split("=")[0]]
                translated = legacy_translation(text)
                if entry["translation"] and entry["translation"] != translated:
                    raise ValueError(f"Conflicting translations: {address}")
                entry["translation"] = translated
                lang_path = destination / "DUEL.EXE_lang.json"
                if not any(p == lang_path for p, _ in pending):
                    pending.append((lang_path, lang))
        if path.resolve().parent != destination.resolve():
            raise ValueError("Legacy path is outside script directory")
        obsolete.append(path)
    for path, document in pending:
        write_json(path, document)
    for path in obsolete:
        path.unlink()
    report = dict(
        source=info["source"],
        sha256=info["sha256"],
        pools=info["pools"],
        lang_entries=len(lang["entries"]),
        fixed_entries=sum(r["storage"] == "fixed" for r in info["entries"]),
        byte_exact_roundtrip=True,
        policy="lang only; repack each pool separately; exact byte lengths for fixed UI",
    )
    if info.get("compression") == "EXEPACK":
        report.update(address_space=info["address_space"], unpacked_sha256=info["unpacked_sha256"],
                      policy="Power Up pools and fixed fields; round-trip checked on the unpacked EXE")
    write_json(workspace / "reverse/duellist/script_audit.json", report)
    print(
        f"Prepared {len(lang['entries'])} lang entries; wrote {len(pending)} JSON files; removed {len(obsolete)} legacy files"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    prepare(args.workspace.resolve())


if __name__ == "__main__":
    main()
