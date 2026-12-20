"""TP records, info/lang documents and bounded variable-length relocation."""

import hashlib
import struct

MAX_FILE_BYTES = 8192
HEADER_SIZE = 520
STRING_OPCODES = {0x1F, 0x27, 0x2B}


def parse(data):
    if len(data) < HEADER_SIZE or data[:4] != b"TAK\0":
        raise ValueError("Invalid TP header")
    if int.from_bytes(data[4:6], "little") != len(data) or len(data) > MAX_FILE_BYTES:
        raise ValueError("Invalid TP file size or engine buffer overflow")
    records = []
    position = HEADER_SIZE
    while position < len(data):
        op = data[position]
        if op and position + 2 >= len(data):
            raise ValueError("Truncated TP record")
        size = data[position + 1] if op else 1
        if size < (3 if op else 1) or position + size > len(data) or op > 0x4E:
            raise ValueError(f"Invalid TP record at {position:04X}")
        raw = data[position : position + size]
        if op:
            operands(raw)
        records.append((position, raw))
        position += size
    boundaries = {offset for offset, _ in records}
    labels = struct.unpack_from("<256H", data, 8)
    if any(label and label not in boundaries for label in labels):
        raise ValueError("TP label is not a record boundary")
    if sum(raw == b"\0" for _, raw in records) != int.from_bytes(data[6:8], "little"):
        raise ValueError("TP block count differs from terminators")
    return records


def operands(raw):
    count = raw[2] & 31
    mask_size = (count + 7) // 8
    position = 3 + mask_size * 2
    if position > len(raw):
        raise ValueError("Truncated TP operand masks")
    args = []
    for index in range(count):
        if raw[0] in STRING_OPCODES and index == count - 1:
            if position >= len(raw) or raw[-1] != 0 or b"\0" in raw[position:-1]:
                raise ValueError("Invalid TP string operand")
            args.append(dict(position=position, string=raw[position:-1]))
            position = len(raw)
            break
        mask = 128 >> (index % 8)
        variable = bool(raw[3 + index // 8] & mask)
        width = 1 if raw[3 + mask_size + index // 8] & mask else 2
        if position + width > len(raw):
            raise ValueError("Truncated TP operand")
        args.append(
            dict(
                position=position,
                width=width,
                variable=variable,
                value=int.from_bytes(raw[position : position + width], "little"),
            )
        )
        position += width
    if position != len(raw):
        raise ValueError("Unparsed TP operand bytes")
    return args


def branch_indices(op, count):
    if op in (2, 3):
        return [0]
    if op in (4, 5) or (op == 6 and count == 2):
        return [1]
    if op in (11, 12):
        return [count - 1]
    if 0x15 <= op <= 0x1A:
        return [2]
    if op == 0x23:
        return list(range(count))
    return []


def create_documents(name, data):
    records = parse(data)
    info = dict(
        format="ms0083-tp-info-v1",
        source_file=name,
        source_sha256=hashlib.sha256(data).hexdigest(),
        max_file_bytes=MAX_FILE_BYTES,
        records=[dict(offset=o, hex=r.hex()) for o, r in records],
    )
    entries = []
    for offset, raw in records:
        if raw[0] not in STRING_OPCODES:
            continue
        arg = operands(raw)[-1]
        text = arg["string"].decode("cp932")
        if text.encode("cp932") != arg["string"]:
            raise ValueError("CP932 round-trip differs")
        limit = 255 - arg["position"] - 1
        if raw[0] == 0x2B:
            limit = min(limit, 23)  # Engine copies into a 24-byte title field.
        entries.append(
            dict(
                id=f"{offset:04X}",
                kind="title" if raw[0] == 0x2B else "text",
                original=text,
                translation="",
                limits=dict(max_bytes=limit),
            )
        )
    lang = dict(format="ms0083-tp-lang-v1", source_info=name.rsplit("/", 1)[-1] + "_info.json", entries=entries)
    return info, lang


def validate_documents(name, data, info, lang):
    expected_info, expected_lang = create_documents(name, data)
    if info != expected_info:
        raise ValueError("Info metadata differs from original TP")
    if not isinstance(lang, dict) or set(lang) != set(expected_lang):
        raise ValueError("Invalid lang document")
    if any(lang.get(key) != expected_lang[key] for key in ("format", "source_info")):
        raise ValueError("Lang header differs")
    if not isinstance(lang["entries"], list) or len(lang["entries"]) != len(expected_lang["entries"]):
        raise ValueError("Missing or extra lang entries")
    for entry, expected in zip(lang["entries"], expected_lang["entries"]):
        if not isinstance(entry, dict) or not isinstance(entry.get("translation"), str):
            raise ValueError("Translation must be a string")
        if dict(entry, translation="") != expected:
            raise ValueError(f"Original/ID/limits/order changed: {entry.get('id')}")


def rebuild(name, data, info, lang, encode_text=None):
    validate_documents(name, data, info, lang)
    encode_text = encode_text or (lambda value: value.encode("cp932"))
    replacements = {}
    original = dict(parse(data))
    for entry in lang["entries"]:
        if entry["translation"] in ("", "@keep"):
            continue
        if any(ord(char) < 32 for char in entry["translation"]):
            raise ValueError(f"Use engine text markers instead of control characters: {entry['id']}")
        payload = bytes(encode_text(entry["translation"]))
        if b"\0" in payload or len(payload) > entry["limits"]["max_bytes"]:
            raise ValueError(f"Text exceeds limit or contains NUL: {entry['id']}")
        offset = int(entry["id"], 16)
        raw = original[offset]
        start = operands(raw)[-1]["position"]
        replacements[offset] = raw[:1] + bytes([start + len(payload) + 1]) + raw[2:start] + payload + b"\0"
    mapping = {}
    cursor = HEADER_SIZE
    for offset, raw in original.items():
        mapping[offset] = cursor
        cursor += len(replacements.get(offset, raw))
    if cursor > MAX_FILE_BYTES:
        raise ValueError(f"TP exceeds engine buffer: {cursor} > {MAX_FILE_BYTES}")
    output = bytearray(data[:HEADER_SIZE])
    struct.pack_into("<H", output, 4, cursor)
    for index, target in enumerate(struct.unpack_from("<256H", data, 8)):
        if target:
            struct.pack_into("<H", output, 8 + index * 2, mapping[target])
    relocated = 0
    for offset, raw in original.items():
        modified = bytearray(replacements.get(offset, raw))
        if raw[0]:
            args = operands(raw)
            for index in branch_indices(raw[0], len(args)):
                arg = args[index]
                if arg["variable"] or arg["value"] < 256:
                    continue
                if raw[0] in (4, 5):
                    raise ValueError("Cross-file absolute target needs coordinated relocation")
                if arg["value"] not in mapping:
                    raise ValueError("Absolute branch is not a record boundary")
                target = mapping[arg["value"]]
                pos = arg["position"]
                modified[pos : pos + arg["width"]] = target.to_bytes(arg["width"], "little")
                relocated += 1
        output.extend(modified)
    rebuilt = bytes(output)
    parse(rebuilt)
    return rebuilt, dict(
        original_bytes=len(data), output_bytes=len(rebuilt), translated=len(replacements), absolute_operands=relocated
    )
