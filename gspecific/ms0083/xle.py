"""XLE method 0 codec, based on GAME.EXE 0x146FC and 0x14973."""

import struct
import numpy as np


def decode_xle(data):
    if len(data) < 16 or data[:4] != b"XLE\0" or struct.unpack_from("<I", data, 4)[0] != len(data):
        raise ValueError("Invalid XLE size/header")
    width, height, flags, method = struct.unpack_from("<HHHB", data, 8)
    if method != 0 or width % 8 or not 0 < width <= 640 or not 0 < height <= 400:
        raise ValueError("Unsupported XLE method/dimensions")
    stride = width // 8
    pos = 16 + (48 if flags & 1 else 0)
    palette = data[16:64] if flags & 1 else None
    if pos > len(data) or (palette is not None and any(value > 15 for value in palette)):
        raise ValueError("Truncated/invalid XLE palette")
    planes = []
    for _ in range(4):
        delta = bytearray()
        while len(delta) < stride * height:
            if pos >= len(data):
                raise ValueError("Truncated XLE control")
            control = data[pos]
            pos += 1
            count = control & 63
            if control & 64:
                if pos >= len(data):
                    raise ValueError("Truncated XLE extended length")
                count = (count << 8) | data[pos]
                pos += 1
            if not count or len(delta) + count > stride * height:
                raise ValueError("Invalid XLE run")
            needed = 1 if control & 128 else count
            if pos + needed > len(data):
                raise ValueError("Truncated XLE run data")
            if control & 128:
                delta.extend(data[pos : pos + 1] * count)
                pos += 1
            else:
                delta.extend(data[pos : pos + count])
                pos += count
        plane = bytearray(stride * height)
        for x in range(stride):
            previous = 0
            for y in range(height):
                previous ^= delta[x * height + y]
                plane[y * stride + x] = previous
        planes.append(plane)
    if pos != len(data):
        raise ValueError("Trailing XLE bytes")
    pixels = np.zeros((height, width), dtype=np.uint8)
    for n, plane in enumerate(planes):
        packed = np.frombuffer(plane, dtype=np.uint8).reshape(height, stride)
        pixels |= np.unpackbits(packed, axis=1) << n
    return width, height, pixels.tobytes(), palette


def encode_xle(pixels, template):
    width, height, _, _ = decode_xle(template)
    if len(pixels) != width * height or any(p > 15 for p in pixels):
        raise ValueError("Invalid indexed pixels")
    header_size = 64 if template[12] & 1 else 16
    out = bytearray(template[:header_size])
    indices = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width)
    for plane in range(4):
        packed = np.packbits((indices >> plane) & 1, axis=1)
        delta_array = packed.copy()
        delta_array[1:] ^= packed[:-1]
        delta = delta_array.T.tobytes()
        pos = 0
        while pos < len(delta):
            end = pos + 1
            while end < len(delta) and delta[end] == delta[pos] and end - pos < 16383:
                end += 1
            if end - pos >= 3:
                count = end - pos
                out.extend(bytes([128 | count]) if count < 64 else bytes([192 | (count >> 8), count & 255]))
                out.append(delta[pos])
                pos = end
            else:
                # A bounded literal run keeps the encoder simple and deterministic.
                end = min(len(delta), pos + 63)
                out.append(end - pos)
                out.extend(delta[pos:end])
                pos = end
    struct.pack_into("<I", out, 4, len(out))
    return bytes(out)
