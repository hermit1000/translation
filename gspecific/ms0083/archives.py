"""Strict contiguous PAC/FPACK tables and lossless member replacement."""

import struct


def read_table(data):
    if len(data) < 8:
        raise ValueError("Truncated offset/size table")
    end = struct.unpack_from("<I", data)[0]
    if not 0 < end <= len(data) or end % 8:
        raise ValueError("Invalid offset/size table length")
    entries = list(struct.iter_unpack("<II", data[:end]))
    cursor = end
    for offset, size in entries:
        if offset != cursor or offset + size > len(data):
            raise ValueError("Noncontiguous or out-of-range archive entry")
        cursor += size
    if cursor != len(data):
        raise ValueError("Trailing archive bytes")
    return entries


def read_fpack(data):
    if len(data) < 16 or data[:6] != b"FPACK\0":
        raise ValueError("Invalid FPACK signature")
    count, size = struct.unpack_from("<HI", data, 6)
    if size != len(data) or 16 + 24 * count > size:
        raise ValueError("Invalid FPACK size/member count")
    entries = []
    cursor = 16 + 24 * count
    for index in range(count):
        position = 16 + 24 * index
        name = data[position : position + 16].split(b"\0")[0].decode("ascii")
        offset, length = struct.unpack_from("<II", data, position + 16)
        if offset != cursor or offset + length > size:
            raise ValueError("Noncontiguous or out-of-range FPACK member")
        entries.append(dict(name=name, offset=offset, size=length))
        cursor += length
    if cursor != size:
        raise ValueError("Trailing FPACK bytes")
    return entries


def cg_members(data):
    for group, (offset, size) in enumerate(read_table(data)):
        block = data[offset : offset + size]
        for index, entry in enumerate(read_fpack(block)):
            start = offset + entry["offset"]
            yield dict(
                group=group, index=index, offset=start, name=entry["name"], data=data[start : start + entry["size"]]
            )


def replace_cg(data, replacements):
    """Replace members keyed by (FPACK index, member index)."""
    unknown = set(replacements)
    blocks = []
    for group, (offset, size) in enumerate(read_table(data)):
        block = data[offset : offset + size]
        entries = read_fpack(block)
        header = bytearray(block[: 16 + 24 * len(entries)])
        payload = bytearray()
        for index, entry in enumerate(entries):
            key = (group, index)
            unknown.discard(key)
            member = replacements.get(key, block[entry["offset"] : entry["offset"] + entry["size"]])
            struct.pack_into("<II", header, 16 + 24 * index + 16, len(header) + len(payload), len(member))
            payload.extend(member)
        struct.pack_into("<I", header, 8, len(header) + len(payload))
        blocks.append(bytes(header + payload))
    if unknown:
        raise ValueError(f"Unknown CG members: {unknown}")
    table = bytearray(8 * len(blocks))
    cursor = len(table)
    for index, block in enumerate(blocks):
        struct.pack_into("<II", table, index * 8, cursor, len(block))
        cursor += len(block)
    result = bytes(table) + b"".join(blocks)
    list(cg_members(result))
    return result
