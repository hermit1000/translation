"""DLZ decoder transcribed from GAME.EXE file offsets 0x150FC..0x15399."""

import struct


def decode_dlz(data):
    if len(data) < 15 or data[:6] != b"\x9d\x89dlz\0":
        raise ValueError("Not DLZ")
    if int.from_bytes(data[6:8], "little") + 13 != len(data):
        raise ValueError("DLZ packed size mismatch")
    cursor = 13
    flags = struct.unpack_from("<H", data, cursor)[0]
    cursor += 2
    remaining = 16
    output = bytearray()

    def bit():
        nonlocal cursor, flags, remaining
        value = flags & 1
        flags >>= 1
        remaining -= 1
        if remaining == 0:
            if cursor + 2 > len(data):
                raise ValueError("Truncated DLZ control word")
            flags = struct.unpack_from("<H", data, cursor)[0]
            cursor += 2
            remaining = 16
        return value

    def byte():
        nonlocal cursor
        if cursor >= len(data):
            raise ValueError("Truncated DLZ payload")
        value = data[cursor]
        cursor += 1
        return value

    def copy(distance, length):
        if not 0 < distance <= len(output):
            raise ValueError(f"Invalid back reference {distance} at {cursor}")
        if length > 65536 - len(output):
            raise ValueError("Output exceeds segment")
        for _ in range(length):
            output.append(output[-distance])

    while True:
        if bit():
            output.append(byte())
            continue
        if not bit():
            distance = 256 - byte()
            if not bit():
                if distance == 1:
                    if not bit():
                        if cursor != len(data) or len(output) != int.from_bytes(data[11:13], "little"):
                            raise ValueError("DLZ end marker/decoded size mismatch")
                        return bytes(output), cursor
                    continue
            else:
                distance += 256
                if not bit():
                    distance += 1024
                if not bit():
                    distance += 512
                if not bit():
                    distance += 256
            copy(distance, 2)
            continue
        distance = 256 - byte()
        high = 0 if bit() else 1
        if not bit():
            distance += 512
            if not bit():
                high = high * 2 + (0 if bit() else 1)
                distance += 512
                if not bit():
                    high = high * 2 + (0 if bit() else 1)
                    distance += 1024
                    if not bit():
                        distance += 2048
                        high = high * 2 + (0 if bit() else 1)
        distance += high * 256
        for length in (3, 4, 5, 6):
            if bit():
                break
        else:
            if bit():
                length = 7 + bit()
            elif bit():
                length = 17 + byte()
            else:
                length = 9 + 4 * bit() + 2 * bit() + bit()
        copy(distance, length)


class _BitWriter:
    """Interleaved flags with the engine's eager 16th-bit refill."""

    def __init__(self):
        self.data = bytearray(2)
        self.control = 0
        self.count = 0

    def bit(self, value):
        if value:
            self.data[self.control + self.count // 8] |= 1 << (self.count % 8)
        self.count += 1
        if self.count == 16:
            self.control = len(self.data)
            self.data.extend(b"\0\0")
            self.count = 0

    def bits(self, values):
        for value in values:
            self.bit(value)

    def byte(self, value):
        self.data.append(value)


def _distance(writer, distance):
    for tier, (base, maximum, count) in enumerate(
        ((0, 512, 1), (512, 1024, 1), (1024, 2048, 2), (2048, 4096, 3), (4096, 8192, 4))
    ):
        if distance <= maximum:
            high, remainder = divmod(distance - base - 1, 256)
            writer.byte(255 - remainder)
            writer.bit(1 ^ (high >> (count - 1)))
            if tier == 0:
                writer.bit(1)
                return
            writer.bit(0)
            if tier == 1:
                writer.bit(1)
                return
            writer.bit(0)
            for shift in range(count - 2, -1, -1):
                writer.bit(1 ^ ((high >> shift) & 1))
                if shift or tier != 4:
                    writer.bit(1 if shift == 0 else 0)
            return
    raise ValueError("DLZ reference exceeds 8192 bytes")


def _match(writer, distance, length):
    writer.bit(0)
    if length == 2:
        writer.bit(0)
        writer.byte((-distance) & 255)
        if distance <= 256:
            writer.bit(0)
        else:
            writer.bit(1)
            high = (distance - 257) // 256
            writer.bits(1 ^ ((high >> shift) & 1) for shift in (2, 1, 0))
        return
    writer.bit(1)
    _distance(writer, distance)
    if length <= 6:
        writer.bits([0] * (length - 3) + [1])
    elif length <= 8:
        writer.bits([0, 0, 0, 0, 1, length - 7])
    elif length <= 16:
        writer.bits([0, 0, 0, 0, 0, 0])
        writer.bits(((length - 9) >> shift) & 1 for shift in (2, 1, 0))
    else:
        writer.bits([0, 0, 0, 0, 0, 1])
        writer.byte(length - 17)


def encode_dlz(raw, template):
    """Greedy DLZ packer; retains opaque header bytes +8..+10 from the source.

    GAME.EXE's decoder does not inspect those three bytes. Their wider format
    semantics are unknown; this encoder targets the analyzed MS0083 loader.
    """
    from collections import defaultdict, deque

    if template[:6] != b"\x9d\x89dlz\0" or len(template) < 13 or len(raw) > 65535:
        raise ValueError("Invalid DLZ template or decoded size")
    writer = _BitWriter()
    positions = defaultdict(lambda: deque(maxlen=64))
    cursor = 0
    while cursor < len(raw):
        best_length, best_distance = 0, 0
        key = raw[cursor : cursor + 2]
        if len(key) == 2:
            for previous in reversed(positions[key]):
                distance = cursor - previous
                if distance > 8192:
                    break
                if distance < 2:
                    continue  # The original decoder copies overlapping words.
                length = 2
                while length < min(272, len(raw) - cursor) and raw[previous + length] == raw[cursor + length]:
                    length += 1
                if length == 2 and distance > 2048:
                    continue
                if length > best_length:
                    best_length, best_distance = length, distance
                    if length == 272:
                        break
        if best_length:
            _match(writer, best_distance, best_length)
            end = cursor + best_length
        else:
            writer.bit(1)
            writer.byte(raw[cursor])
            end = cursor + 1
        for position in range(cursor, end):
            if position + 1 < len(raw):
                positions[raw[position : position + 2]].append(position)
        cursor = end
    writer.bits([0, 0])
    writer.byte(255)
    writer.bits([0, 0])
    if len(writer.data) > 65535:
        raise ValueError("DLZ compressed payload exceeds 16-bit size field")
    header = template[:6] + struct.pack("<H", len(writer.data)) + template[8:11] + struct.pack("<H", len(raw))
    packed = header + writer.data
    if decode_dlz(packed)[0] != raw:
        raise ValueError("DLZ recompression round-trip failed")
    return bytes(packed)
