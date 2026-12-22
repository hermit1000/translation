"""Extract the PC-98 Power Up Disk text. Offsets include the rebuilt MZ header."""

import hashlib
import struct

from gspecific.fq.fq3.unpack_main import literal_byte_map, unpack


HEADER = 0x200
DATA_BASE = 0xB4A0
DIALOGUE_TABLE = 0x1794C
CREDITS_TABLE = 0x196FD


def create_powerup_documents(source):
    data, image = unpack(source)
    if (len(data) != 0x19D40 or len(data) - len(image) != HEADER
            or image[0x14:0x1B] != bytes.fromhex("b82a0b8ed88ec0")):
        raise ValueError("Unrecognized Power Up DUEL.EXE layout")
    literals = literal_byte_map(source, len(image))
    rebuilt = bytearray(data)
    entries, records = [], []

    def packed_offset(start, end):
        first = literals.get(start - HEADER)
        if first is not None and all(literals.get(i - HEADER) == first + i - start for i in range(start, end)):
            if source[first:first + end - start] != data[start:end]:
                raise ValueError("Incorrect EXEPACK literal mapping")
            return first
        return None

    def pointer(position):
        return DATA_BASE + struct.unpack_from("<H", data, position)[0]

    def add(key, kind, section, start, *, ptr=None, prefix=0, marker=0, pool=None, **extra):
        if not DATA_BASE <= start < len(data):
            raise ValueError(f"Invalid text address for {key}")
        end = data.index(marker, start)
        raw = data[start:end]
        text = raw.decode("cp932").replace("\r\n", "\n")
        if not text or any(c in text for c in "\0\r"):
            raise ValueError(f"Invalid text for {key}")
        restored = text.replace("\n", "\r\n").encode("cp932")
        if restored != raw:
            raise ValueError(f"CP932 round-trip failed for {key}")
        rebuilt[start:end] = restored
        entry = dict(id=key, kind=kind, section=section, original=text, translation="")
        record = dict(id=key, storage="pool" if pool else "fixed", start=start, end=end,
                      packed_start=packed_offset(start, end), original_hex=raw.hex(),
                      commands=[], following_byte=f"{marker:02X}", **extra)
        if pool:
            record.update(pool=pool, terminator_hex="00")
        else:
            entry["limits"] = dict(exact_bytes=len(raw)) if kind == "credit_label" else dict(max_bytes=len(raw))
        if ptr is not None:
            value = start - prefix - DATA_BASE
            struct.pack_into("<H", rebuilt, ptr, value)
            record.update(pointer_offsets=[ptr], original_pointer=value, prefix_bytes=prefix,
                          packed_pointer_offsets=[packed_offset(ptr, ptr + 2)])
        entries.append(entry)
        records.append(record)
        return end + 1

    # Intro and both clear messages use MOV DX, imm16 instead of dialogue slots.
    add("dialogue:00000", "dialogue", "intro", 0x19BF8, ptr=0x60B0)
    if any(data[DIALOGUE_TABLE:DIALOGUE_TABLE + 8]):
        raise ValueError("Expected four unused dialogue slots")
    cursor = 0x17986
    for slot in range(4, 29):
        ptr = DIALOGUE_TABLE + 2 * slot
        if pointer(ptr) != cursor:
            raise ValueError(f"Invalid dialogue pointer in slot {slot}")
        cursor = add(f"dialogue:{slot - 1:05d}", "dialogue", "battle" if slot < 27 else "ending",
                     cursor, ptr=ptr, pool="dialogue", pointer_indices=[slot])
    if cursor != 0x17F65:
        raise ValueError("Unexpected end of dialogue")
    add("dialogue:00028", "dialogue", "bonus", 0x19596, ptr=0x61F3)
    add("dialogue:00029", "dialogue", "bonus", 0x196C5, ptr=0x6206)

    # One pointer per page. Empty rows are layout bytes, FF ends each page.
    pages = []
    cursor = 0x19713
    index = 0
    for page in range(10):
        ptr = CREDITS_TABLE + 2 * page
        if pointer(ptr) != cursor:
            raise ValueError(f"Invalid credits pointer on page {page + 1}")
        rows = []
        pages.append(dict(pointer_offset=ptr, start=cursor, rows=rows))
        struct.pack_into("<H", rebuilt, ptr, cursor - DATA_BASE)
        while data[cursor] != 0xFF:
            if data[cursor] == 0:
                rows.append(None)
                cursor += 1
                continue
            key = f"credits:{index:05d}"
            rows.append(key)
            cursor = add(key, "credits", "credits", cursor, pool="credits", page=page + 1)
            index += 1
        cursor += 1
    if cursor != 0x19B36 or index != 36 or data[0x19711:0x19713] != b"\0\0":
        raise ValueError("Unexpected credits layout")

    # Leave the running credit digit, DOS '$' terminator and menu coordinates intact.
    for start, ptr, kind, marker in (
        (0x16679, 0x581, "credit_label", ord("0")),
        (0x1669A, 0x1AD3, "notice", 0), (0x16701, 0x4FC, "notice", 0),
        (0x16750, 0x4A0, "notice", 0), (0x1679F, 0x11F6, "notice", 0),
        (0x167FF, 0x1195, "notice", 0), (0x16AE4, 0xB4D, "system", ord("$")),
        (0x19462, 0x591C, "test", 0),
    ):
        add(f"fixed:{start:05X}", kind, "ui", start, ptr=ptr, marker=marker)
    for kind, table, count, prefix in (
        ("menu", 0x16870, 4, 6), ("config", 0x168F2, 4, 6), ("level", 0x1695C, 8, 4),
        ("speed", 0x169CE, 3, 4), ("sound", 0x16A0F, 2, 4), ("stage", 0x16A45, 5, 6),
    ):
        if data[table - 6] != count:
            raise ValueError(f"Invalid {kind} menu count")
        for ptr in range(table, table + count * 2, 2):
            start = pointer(ptr) + prefix
            add(f"fixed:{start:05X}", kind, "ui", start, ptr=ptr, prefix=prefix)

    ordered = sorted(records, key=lambda r: r["start"])
    if any(a["end"] >= b["start"] for a, b in zip(ordered, ordered[1:])):
        raise ValueError("Overlapping Power Up text fields")
    if rebuilt != data:
        raise ValueError("Power Up text or pointer reconstruction differs")

    pools = [
        dict(id="dialogue", start=0x17986, end=0x17F65, pointer_table_start=DIALOGUE_TABLE,
             pointer_table_end=0x17986, pointer_count=29, unused_slots=[0, 1, 2, 3], unique_entries=25),
        dict(id="credits", start=0x19713, end=0x19B36, pointer_table_start=CREDITS_TABLE,
             pointer_table_end=0x19711, pointer_count=10, unique_entries=36, pages=pages,
             page_terminator_hex="FF"),
    ]
    for pool in pools:
        pool["max_bytes"] = pool["end"] - pool["start"]
        pool["packed_start"] = packed_offset(pool["start"], pool["end"])
    info = dict(format="duellist-powerup-info-v1", source="DUEL.EXE", encoding="cp932",
                size=len(source), sha256=hashlib.sha256(source).hexdigest(), compression="EXEPACK",
                address_space="unpacked_exe", unpacked_size=len(data), header_size=HEADER,
                unpacked_sha256=hashlib.sha256(data).hexdigest(), end_convention="exclusive",
                data_base=DATA_BASE, pointer_encoding="uint16-le-relative-to-data-base",
                newline_hex="0D0A", pools=pools, entries=records)
    limits = {p["id"]: dict(max_pool_bytes=p["max_bytes"], includes_terminators=True) for p in pools}
    lang = dict(format="duellist-powerup-lang-v1", source_info="DUEL.EXE_info.json",
                resource="exe-text", limits=limits, entries=entries)
    return info, lang, None


def rebuild_powerup(raw, info, lang, encoder):
    from gspecific.duellist.lang_encoding import validate_documents, is_kept
    from gspecific.fq.fq3.repack_main import repack

    validate_documents(raw, info, lang)
    original, _ = unpack(raw)
    output = bytearray(original)
    allowed = bytearray(len(output))
    payloads, segments, budgets = {}, [], []
    for entry, record in zip(lang["entries"], info["entries"]):
        if is_kept(entry):
            payload = bytes.fromhex(record["original_hex"])
        else:
            payload = bytearray()
            for char in entry["translation"]:
                if char == "\n":
                    payload.extend(b"\r\n")
                elif ord(char) < 32 or char in "{}":
                    raise ValueError(f"Unsupported character in {entry['id']}")
                else:
                    payload.extend(encoder.character(char))
            payload = bytes(payload)
        if entry["kind"] == "system" and b"$" in payload:
            raise ValueError("Early DOS terminator")
        limits = entry.get("limits", {})
        if len(payload) > limits.get("max_bytes", 65535):
            raise ValueError(f"Fixed field overflow: {entry['id']}")
        if "exact_bytes" in limits and len(payload) != limits["exact_bytes"]:
            raise ValueError(f"Fixed byte length differs: {entry['id']}")
        payloads[entry["id"]] = payload

    def put(start, content):
        output[start:start + len(content)] = content
        allowed[start:start + len(content)] = b"\1" * len(content)

    def pointer(at, start):
        value = start - info["data_base"]
        if not 0 <= value <= 65535:
            raise ValueError("Pointer outside data segment")
        put(at, struct.pack("<H", value))

    def text(record, start):
        value = payloads[record["id"]]
        put(start, value + b"\0")
        segments.append(dict(id=record["id"], start=start, end=start + len(value)))
        return start + len(value) + 1

    records = {r["id"]: r for r in info["entries"]}
    # Preserve untranslated pools byte for byte, including unused layout bytes.
    translations = {e["id"]: not is_kept(e) for e in lang["entries"]}
    for pool in info["pools"]:
        selected = [r for r in info["entries"] if r.get("pool") == pool["id"]]
        cursor = pool["start"]
        block = bytearray()
        placements, pointers = [], []
        if "pages" in pool:
            for page in pool["pages"]:
                pointers.append((page["pointer_offset"], cursor + len(block)))
                for key in page["rows"]:
                    if key is not None:
                        placements.append((records[key], cursor + len(block)))
                        block.extend(payloads[key])
                    block.append(0)
                block.append(255)
        else:
            for record in selected:
                start = cursor + len(block)
                placements.append((record, start))
                pointers.extend((at, start) for at in record["pointer_offsets"])
                block.extend(payloads[record["id"]] + b"\0")
        if len(block) > pool["max_bytes"]:
            raise ValueError(f"{pool['id']} pool overflow")
        if any(translations[r["id"]] for r in selected):
            put(cursor, block + bytes(pool["max_bytes"] - len(block)))
            for at, start in pointers:
                pointer(at, start)
            for record, start in placements:
                segments.append(dict(id=record["id"], start=start, end=start + len(payloads[record["id"]])))
        else:
            segments.extend(dict(id=r["id"], start=r["start"], end=r["end"]) for r in selected)
        budgets.append(dict(id=pool["id"], used_bytes=len(block), max_bytes=pool["max_bytes"]))
    for record in info["entries"]:
        if record["storage"] != "fixed":
            continue
        start, end = record["start"], record["end"]
        value = payloads[record["id"]]
        # Spaces retain fixed coordinates and the original terminator location.
        put(start, value + b" " * (end - start - len(value)))
        segments.append(dict(id=record["id"], start=start, end=start + len(value)))
    if len(output) != len(original) or any(a != b and not ok for a,b,ok in zip(original,output,allowed)):
        raise ValueError("Non-text bytes changed")
    for segment in segments:
        if output[segment["start"]:segment["end"]] != payloads[segment["id"]]:
            raise ValueError("Payload verification failed")
    result = raw if output == original else repack(raw, bytes(output[HEADER:]))
    verified, _ = unpack(result)
    if verified != output:
        raise ValueError("Repacked executable differs")
    return result, dict(entries=len(lang["entries"]), translated=sum(translations.values()),
        pools=budgets, fixed_fields=sum(r["storage"] == "fixed" for r in info["entries"]),
        source_sha256=hashlib.sha256(raw).hexdigest(), output_sha256=hashlib.sha256(result).hexdigest(),
        output_bytes=len(result), non_text_bytes_unchanged=True, pointers_verified=True,
        repacked_roundtrip=True, segments=segments)
