"""AGUMIX ACMP byte compression, derived from the game's 16-bit loader."""

import struct


def decode(data):
    if not data.startswith(b"ACMP"):
        return data
    if len(data) < 14 or data[4] != 0x1A:
        raise ValueError("Invalid ACMP header")
    expected = struct.unpack_from("<I", data, 8)[0]
    position = 12

    def byte():
        nonlocal position
        if position >= len(data):
            raise ValueError("Truncated ACMP stream")
        value = data[position]
        position += 1
        return value

    def word():
        return byte() | byte() << 8

    flags, remaining = word(), 16

    def bit():
        nonlocal flags, remaining
        value = flags & 1
        flags >>= 1
        remaining -= 1
        # The real loader fetches the next flag word before the payload.
        if not remaining:
            flags, remaining = word(), 16
        return value

    output = bytearray()
    while True:
        if bit():
            output.append(byte())
        elif bit():
            low = byte()
            high = 0xFE | bit()
            if bit():
                offset = (high << 8 | low) - 0x10000
            elif bit():
                offset = (high << 8 | low) - 0x10200
            else:
                high = (high << 1 | bit()) & 255
                if bit():
                    offset = (high << 8 | low) - 0x10400
                else:
                    high = (high << 1 | bit()) & 255
                    if bit():
                        offset = (high << 8 | low) - 0x10800
                    else:
                        high = (high << 1 | bit()) & 255
                        offset = (high << 8 | low) - 0x11000
            count = 3
            while count < 7 and not bit():
                count += 1
            if count == 7:
                if bit():
                    count += bit()
                elif bit():
                    count = byte() + 17
                else:
                    count = 9 + (bit() << 2 | bit() << 1 | bit())
            if not -len(output) <= offset < 0:
                raise ValueError("Invalid ACMP backward reference")
            for _ in range(count):
                output.append(output[offset])
        else:
            low = byte()
            if bit():
                high = 0xFF
                for _ in range(3):
                    high = (high << 1 | bit()) & 255
                offset = (high << 8 | low) - 0x10100
            elif low != 255:
                offset = low - 256
            elif bit():
                continue
            else:
                break
            if not -len(output) <= offset < 0:
                raise ValueError("Invalid ACMP short reference")
            output.append(output[offset])
            output.append(output[offset])
        if len(output) > expected:
            raise ValueError("ACMP exceeds declared output size")
    if len(output) != expected:
        raise ValueError(f"ACMP size differs: {len(output)} != {expected}")
    return bytes(output)


def encode_literals(data):
    """Emit a valid ACMP stream using literal bytes and the native EOF token."""
    if len(data) >= 65536:
        raise ValueError("Literal-only ACMP text must fit the loader's 16-bit output offset")
    payload = bytearray(2)
    flag_at, used = 0, 0

    def bit(value):
        nonlocal flag_at, used
        if value:
            payload[flag_at + used // 8] |= 1 << (used % 8)
        used += 1
        if used == 16:
            flag_at, used = len(payload), 0
            payload.extend(b"\0\0")

    for value in data:
        bit(1)
        payload.append(value)
    bit(0)
    bit(0)
    payload.append(255)
    bit(0)
    bit(0)
    size = 12 + len(payload)
    if size >= 1 << 24:
        raise ValueError("ACMP input too large")
    result = b"ACMP\x1a" + size.to_bytes(3, "little") + struct.pack("<I", len(data)) + payload
    if decode(result) != data:
        raise ValueError("ACMP encoding verification failed")
    return result
