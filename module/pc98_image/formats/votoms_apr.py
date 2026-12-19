"""Votoms APR: four column-major planes with marker RLE and plane references."""
from dataclasses import dataclass
import struct

from module.pc98_image.planar import decode_plane_major_column_planar, encode_plane_major_column_planar


def encode_apr(indices: bytes, template: bytes) -> bytes:
    """Encode indexed pixels, preserving the source dimensions and palette."""
    original = decode_apr(template)
    if len(indices) != original.width * original.height or any(value > 15 for value in indices):
        raise ValueError('APR requires the original dimensions and 4-bit indices')
    planar = encode_plane_major_column_planar(indices, original.width, original.height, 4)
    plane_size = len(planar) // 4
    planes = [planar[i * plane_size:(i + 1) * plane_size] for i in range(4)]
    blocks = []
    for number, plane in enumerate(planes):
        marker = min(range(256), key=plane.count)
        block = bytearray([marker])
        cursor = 0
        while cursor < plane_size:
            value = plane[cursor]
            end = cursor + 1
            while end < plane_size and plane[end] == value:
                end += 1
            length = end - cursor
            command = 0xC0 if value == marker else 0xC1
            literal = b'' if value == marker else bytes([value])
            for previous in range(number):
                for invert in (0, 255):
                    end = cursor
                    while end < plane_size and plane[end] == (planes[previous][end] ^ invert):
                        end += 1
                    if end - cursor > length:
                        length = end - cursor
                        command = previous * 0x40 + bool(invert)
                        literal = b''
            if length >= 4 or value == marker:
                count_size = 2 if length > 255 else 1
                block.extend((marker, command | (0x20 if count_size == 2 else 0)))
                block.extend(length.to_bytes(count_size, 'little'))
                block.extend(literal)
                cursor += length
            else:
                block.append(value)
                cursor += 1
        blocks.append(bytes(block))
    header = struct.pack('<7H', 0x100, original.width // 8, original.height, *(len(block) for block in blocks))
    encoded = header + template[14:62] + b''.join(blocks)
    check = decode_apr(encoded)
    if check.indices != indices or check.palette != original.palette:
        raise ValueError('APR encode/decode verification failed')
    return encoded


@dataclass(frozen=True)
class APRImage:
    width: int
    height: int
    planar: bytes
    indices: bytes
    palette: tuple
    compressed_sizes: tuple


def decode_apr(data: bytes) -> APRImage:
    if len(data) < 62:
        raise ValueError('Truncated APR header')
    version, stride, height, *sizes = struct.unpack_from('<7H', data)
    if version != 0x100 or not 0 < stride <= 80 or not 0 < height <= 400:
        raise ValueError('Invalid APR header or dimensions')
    if 62 + sum(sizes) != len(data) or any(size < 1 for size in sizes):
        raise ValueError('APR compressed sizes do not match the file')
    if any(value > 15 for value in data[14:62]):
        raise ValueError('Invalid APR palette component')
    plane_size = stride * height
    planes = [bytearray(plane_size) for _ in range(4)]
    offset = 62
    for plane, size in enumerate(sizes):
        block = data[offset:offset + size]
        offset += size
        marker = block[0]
        cursor, written = 1, 0
        while cursor < size:
            value = block[cursor]
            cursor += 1
            if value != marker:
                output = bytes([value])
            else:
                if cursor >= size:
                    raise ValueError('Truncated APR command')
                command = block[cursor]
                cursor += 1
                count_size = 2 if command & 0x20 else 1
                if cursor + count_size > size:
                    raise ValueError('Truncated APR repeat count')
                count = int.from_bytes(block[cursor:cursor + count_size], 'little')
                cursor += count_size
                mode, kind = command & 0xC0, command & 0x0F
                length = count * (2 if mode == 0xC0 and kind > 1 else 1)
                if not count or written + length > plane_size:
                    raise ValueError('APR repeat exceeds the plane')
                if mode != 0xC0:
                    output = bytes(planes[mode >> 6][written:written + count])
                    if kind:
                        output = bytes(value ^ 255 for value in output)
                elif kind == 0:
                    output = bytes([marker]) * count
                else:
                    literal_size = 1 if kind == 1 else 2
                    if cursor + literal_size > size:
                        raise ValueError('Truncated APR repeat data')
                    output = block[cursor:cursor + literal_size] * count
                    cursor += literal_size
            if written + len(output) > plane_size:
                raise ValueError('APR output exceeds the plane')
            planes[plane][written:written + len(output)] = output
            written += len(output)
        if written != plane_size:
            raise ValueError(f'APR plane {plane} has {written} bytes; expected {plane_size}')
    planar = b''.join(planes)
    indices = decode_plane_major_column_planar(planar, stride * 8, height, 4)
    palette = tuple(tuple(value * 17 for value in data[i:i + 3]) for i in range(14, 62, 3))
    return APRImage(stride * 8, height, planar, indices, palette, tuple(sizes))
