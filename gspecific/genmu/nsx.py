"""Rebuild an NSX while preserving every untouched member and directory field."""

import struct


def rebuild(source: bytes, replacements: dict[str, bytes]) -> bytes:
    if source[:4] != b"NSX\0":
        raise ValueError("Invalid NSX signature")
    count, table_offset = struct.unpack_from("<HI", source, 4)
    if table_offset + count * 26 != len(source):
        raise ValueError("Invalid NSX directory")
    records = [bytearray(source[table_offset + i * 26:table_offset + (i + 1) * 26])
               for i in range(count)]
    result = bytearray(source[:10])
    found = set()
    for record in records:
        name = record[9:22].split(b"\0")[0].decode("ascii").replace(" ", "")
        size = struct.unpack_from("<I", record, 5)[0]
        offset = struct.unpack_from("<I", record, 22)[0]
        if offset + size > table_offset or name in found:
            raise ValueError(f"Invalid NSX entry: {name}")
        found.add(name)
        content = replacements.get(name, source[offset:offset + size])
        struct.pack_into("<I", record, 5, len(content))
        struct.pack_into("<I", record, 22, len(result))
        result.extend(content)
    if replacements.keys() - found:
        raise ValueError(f"Unknown NSX members: {replacements.keys() - found}")
    struct.pack_into("<I", result, 6, len(result))
    for record in records:
        result.extend(record)
    return bytes(result)
