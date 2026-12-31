"""Raidy MOG column compression, transcribed from the PC-98 image loader."""

import struct

from module.pc98_image.planar import decode_interleaved_planar, encode_interleaved_planar


def decode_mog(data):
    if len(data) < 64:
        raise ValueError("Truncated MOG header")
    origin, width, height = struct.unpack_from("<3H", data, 48)
    if width <= 0 or width > 640 or width % 8 or height <= 0 or height > 400:
        raise ValueError(f"Invalid dimensions {width}x{height}")
    palette = []
    for low, high in zip(data[16:48:2], data[17:48:2]):
        palette.append(((low & 15) * 17, (high & 15) * 17, (low >> 4) * 17))
    columns = []
    position = 64
    stats = {}

    def get(count):
        nonlocal position
        if position + count > len(data):
            raise ValueError("Truncated MOG command")
        result = data[position:position + count]
        position += count
        return result

    for x in range(width // 8):
        column = bytearray()
        repeat = 1

        def append(group):
            if len(group) != 4 or len(column) + 4 > height * 4:
                raise ValueError("MOG command exceeds column height")
            column.extend(group)

        def previous(distance=1):
            start = len(column) - distance * 4
            if start < 0:
                raise ValueError("MOG back-reference before column")
            return bytes(column[start:start + 4])

        def copy_column(back, row, count):
            if back > x or row < 0 or row + count > height:
                raise ValueError("MOG column reference outside image")
            for index in range(count):
                source = column if back == 0 else columns[x - back]
                at = (row + index) * 4
                if at + 4 > len(source):
                    raise ValueError("MOG reference to unwritten bytes")
                append(source[at:at + 4])

        while len(column) < height * 4:
            command = get(1)[0]
            stats[f"{command:02X}"] = stats.get(f"{command:02X}", 0) + 1
            if command < 0x80:
                row = (command & 1) * 256 + get(1)[0]
                copy_column((command >> 1) & 63, row, repeat)
                repeat = 1
            elif command < 0x90:
                append(bytes([command & 0x7F]) + get(3))
            elif command < 0xA0:
                repeat = (command & 15) + 2
            elif command < 0xC0:
                for _ in range((command & 31) + 1):
                    append(get(4))
            elif command < 0xE0:
                count = command & 7
                if not count:
                    count = get(1)[0] + 8
                if command < 0xD0:
                    for _ in range(count):
                        append(previous(2 if command & 8 else 1))
                elif command < 0xD8:
                    copy_column(1, len(column) // 4, count)
                    repeat = 1
                else:
                    copy_column(1, len(column) // 4, 1)
                    repeat = 1
                    for _ in range(count - 1):
                        append(previous())
            else:
                kind = command & 31
                if 10 <= kind <= 15:
                    raise ValueError(f"Unused MOG command {command:02X}")
                if kind in (16, 17) and repeat != 1:
                    raise ValueError("Unexpected repeat modifier for solid command")
                for _ in range(repeat):
                    p = previous() if kind < 10 or kind >= 26 else None
                    if kind == 16:
                        group = b"\0" * 4
                    elif kind == 17:
                        group = b"\xff" * 4
                    elif kind == 18:
                        group = get(1) * 4
                    elif 19 <= kind <= 25:
                        a, b = get(2)
                        group = bytes({19: (a, a, a, b), 20: (a, a, b, a),
                                       21: (a, b, a, a), 22: (b, a, a, a),
                                       23: (a, a, b, b), 24: (a, b, b, a),
                                       25: (a, b, a, b)}[kind])
                    else:
                        positions = {0: (1, 2), 1: (0, 3), 2: (1, 3), 3: (0, 2),
                                     4: (2, 3), 5: (0, 1), 6: (1, 2), 7: (0, 3),
                                     8: (1, 3), 9: (0, 2), 26: (3,), 27: (2,),
                                     28: (1,), 29: (0,), 30: (2, 3), 31: (0, 1)}[kind]
                        values = get(1 if 4 <= kind <= 9 else len(positions))
                        group = bytearray(p)
                        for index, plane in enumerate(positions):
                            group[plane] = values[0 if 4 <= kind <= 9 else index]
                    append(group)
                repeat = 1
        if repeat != 1:
            raise ValueError("Unused MOG repeat modifier")
        columns.append(bytes(column))
    if data[position:] != b"\x00":
        raise ValueError(f"Unconsumed MOG bytes: {len(data) - position}")
    planar = b"".join(columns)
    # Each compressed group is one 8-pixel BRGI block. Decode with the common
    # planar primitive, then arrange those column-major blocks into rows.
    blocks = decode_interleaved_planar(planar, 8, height * (width // 8), 4)
    indices = bytearray(width * height)
    for x in range(width // 8):
        for y in range(height):
            start = (x * height + y) * 8
            indices[y * width + x * 8:y * width + x * 8 + 8] = blocks[start:start + 8]
    if encode_interleaved_planar(blocks, 8, height * (width // 8), 4) != planar:
        raise ValueError("Planar/index round-trip failed")
    return dict(width=width, height=height, origin=origin, palette=palette,
                planar=planar, indices=bytes(indices), commands=stats)


def encode_mog(original, indices):
    """Encode exact indices with native literals, plane deltas and column runs."""
    _, width, height = struct.unpack_from("<3H", original, 48)
    if len(indices) != width * height or any(value > 15 for value in indices):
        raise ValueError("Invalid MOG pixel indices")
    blocks = bytearray()
    for x in range(width // 8):
        for y in range(height):
            blocks.extend(indices[y * width + x * 8:y * width + x * 8 + 8])
    planar = encode_interleaved_planar(blocks, 8, height * (width // 8), 4)
    columns = [[planar[(x * height + y) * 4:(x * height + y + 1) * 4]
                for y in range(height)] for x in range(width // 8)]
    output = bytearray(original[:64])

    def run_command(base, count):
        return bytes([base + count]) if count < 8 else bytes([base, count - 8])

    for x, column in enumerate(columns):
        y = 0
        while y < height:
            group = column[y]
            # A0 is a one-group literal. 80..8F embeds its first plane byte.
            literal = bytes([0x80 | group[0]]) + group[1:] if group[0] < 16 else b"\xA0" + group
            candidates = [(1, literal)]
            if group == bytes(4):
                candidates.append((1, b"\xF0"))
            elif group == b"\xFF" * 4:
                candidates.append((1, b"\xF1"))
            if len(set(group)) == 1:
                candidates.append((1, b"\xF2" + group[:1]))
            a, b, c, d = group
            patterns = [(a == b == c, 0xF3, (a, d)),
                        (a == b == d, 0xF4, (a, c)),
                        (a == c == d, 0xF5, (a, b)),
                        (b == c == d, 0xF6, (b, a)),
                        (a == b and c == d, 0xF7, (a, c)),
                        (a == d and b == c, 0xF8, (a, b)),
                        (a == c and b == d, 0xF9, (a, b))]
            candidates.extend((1, bytes([op, *payload])) for matches, op, payload in patterns if matches)
            if y:
                previous = column[y - 1]
                differences = tuple(i for i in range(4) if group[i] != previous[i])
                delta_op = {(3,): 0xFA, (2,): 0xFB, (1,): 0xFC, (0,): 0xFD,
                            (2, 3): 0xFE, (0, 1): 0xFF, (1, 2): 0xE0,
                            (0, 3): 0xE1, (1, 3): 0xE2, (0, 2): 0xE3}
                if differences in delta_op:
                    candidates.append((1, bytes([delta_op[differences], *(group[i] for i in differences)])))
                if group == previous:
                    count = 1
                    while count < 263 and y + count < height and column[y + count] == previous:
                        count += 1
                    candidates.append((count, run_command(0xC0, count)))
            if x and group == columns[x - 1][y]:
                count = 1
                while count < 263 and y + count < height and column[y + count] == columns[x - 1][y + count]:
                    count += 1
                candidates.append((count, run_command(0xD0, count)))
            count, encoded = max(candidates, key=lambda item: (item[0] * 4 - len(item[1]), -len(item[1])))
            output.extend(encoded)
            y += count
    output.append(0)
    encoded = bytes(output)
    checked = decode_mog(encoded)
    if checked["indices"] != indices or checked["planar"] != planar:
        raise ValueError("Encoded MOG pixel round-trip failed")
    return encoded, checked
