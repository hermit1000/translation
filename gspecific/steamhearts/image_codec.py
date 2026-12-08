"""Steam-Heart's TOY5, Gem and serialized-Huffman image readers.

Derived from SHED.EXE 026A4/01186 and SH_MENU.EXE 03C60/067C4 (file offsets).
The functions do not execute or modify game code.
"""
from __future__ import annotations

from dataclasses import dataclass
import struct


class Bits:
    def __init__(self, data: bytes, offset: int = 0):
        self.data = data
        self.position = offset * 8

    def read(self, count: int = 1) -> int:
        if self.position + count > len(self.data) * 8:
            raise ValueError("truncated bit stream")
        result = 0
        for _ in range(count):
            result = (result << 1) | ((self.data[self.position // 8] >> (7 - self.position % 8)) & 1)
            self.position += 1
        return result

    def gamma(self) -> int:
        zeros = 0
        while not self.read():
            zeros += 1
            if zeros > 15:
                raise ValueError("invalid TOY5 run length")
        return (1 << zeros) | self.read(zeros)


def huffman_decode(data: bytes, offset: int = 0) -> bytes:
    """u32 decoded size, preorder tree (1=branch; 0 + 8 bits=leaf), MSB first."""
    if len(data) < offset + 5:
        raise ValueError("truncated Huffman header")
    size = struct.unpack_from("<I", data, offset)[0]
    if not 0 < size <= 16 * 1024 * 1024:
        raise ValueError("invalid Huffman output size")
    bits = Bits(data, offset + 4)
    leaves = 0

    def tree(depth=0):
        nonlocal leaves
        if depth > 255 or leaves > 256:
            raise ValueError("invalid Huffman tree")
        if bits.read():
            return tree(depth + 1), tree(depth + 1)
        leaves += 1
        return bits.read(8)

    root = tree()
    result = bytearray()
    for _ in range(size):
        node = root
        while isinstance(node, tuple):
            node = node[bits.read()]
        result.append(node)
    if (bits.position + 7) // 8 != len(data):
        raise ValueError("unexpected bytes after Huffman stream")
    return bytes(result)


@dataclass
class Picture:
    width: int
    height: int
    indices: bytes
    palette: list[tuple[int, int, int]]
    planar: bytes
    metadata: dict


def planar_indices(planar: bytes, width: int, height: int, planes: int = 4) -> bytes:
    stride = width // 8
    plane_size = stride * height
    if width % 8 or len(planar) != plane_size * planes:
        raise ValueError("invalid planar dimensions")
    pixels = bytearray(width * height)
    for i in range(plane_size):
        for plane in range(planes):
            value = planar[plane * plane_size + i]
            for bit in range(8):
                if value & (128 >> bit):
                    pixels[i * 8 + bit] |= 1 << plane
    return bytes(pixels)


def decode_toy(data: bytes) -> Picture:
    if len(data) < 56 or data[:3] != b"TOY" or data[3:6] not in (b"2\x1a\x00", b"4\x1a\x00", b"5\x1a\x00"):
        raise ValueError("not a supported TOY image")
    version = chr(data[3])
    width, height = {"2": (320, 200), "4": (384, 208), "5": (640, 400)}[version]
    plane_size = width * height // 8
    literal_start = 56 + struct.unpack_from("<H", data, 6)[0]
    if literal_start > len(data):
        raise ValueError("invalid TOY5 stream offset")
    flags = Bits(data[56:literal_start])
    source = literal_start
    cache = [bytes(4) for _ in range(256)]
    cache_index = 0
    tuples = []
    while len(tuples) < plane_size:
        if not flags.read():
            if source + 4 > len(data):
                raise ValueError("truncated TOY5 literal")
            value = data[source:source + 4]
            source += 4
            cache[cache_index] = value
            cache_index = (cache_index + 1) & 255
            count = 1
        else:
            selector = flags.gamma() if version == "5" else 1
            if selector == 1:
                if source >= len(data):
                    raise ValueError("truncated TOY5 cache index")
                value = cache[data[source]]
                source += 1
            else:
                reference = len(tuples) - (selector - 1) * 80
                if reference < 0:
                    raise ValueError("TOY5 reference before image")
                value = tuples[reference]
            count = flags.gamma()
        if len(tuples) + count > plane_size:
            raise ValueError("TOY5 run exceeds image")
        tuples.extend([value] * count)
    if source != len(data):
        raise ValueError(f"unused TOY5 literals: {len(data) - source}")
    planar = b"".join(bytes(value[p] for value in tuples) for p in range(4))
    # SHED 017C6: B,R,G -> ports AE,AC,AA.
    palette = [(data[i + 1] * 17, data[i + 2] * 17, data[i] * 17) for i in range(8, 56, 3)]
    return Picture(width, height, planar_indices(planar, width, height), palette, planar,
                   {"format": f"TOY{version}", "layout": "plane-major B,R,G,I", "flag_bytes": literal_start - 56})


def decode_gem(data: bytes) -> Picture:
    if len(data) < 41 or data[:4] != b"Gem\x02":
        raise ValueError("not a Gem 2 image")
    bpp, mode = data[4:6]
    transparent, stride, height, command_start = struct.unpack_from("<HHHI", data, 6)
    if bpp != 4 or mode != 0 or not 0 < stride <= 80 or not 0 < height <= 400:
        raise ValueError("unsupported Gem dimensions/mode")
    patterns = data.index(0, 40) + 1
    if not patterns < command_start < len(data):
        raise ValueError("invalid Gem stream offsets")
    source = command_start
    size = stride * height
    planes = [bytearray(size) for _ in range(4)]
    position = saved = 0
    save_next = False

    def pattern():
        nonlocal patterns
        if patterns + 4 > command_start:
            raise ValueError("truncated Gem pattern stream")
        value = data[patterns:patterns + 4]
        patterns += 4
        return value

    value = pattern()

    def write():
        if not 0 <= position < size:
            raise ValueError("Gem write outside image")
        column, row = divmod(position, height)
        index = row * stride + column
        mask = 255
        if transparent != 65535:
            for p in range(4):
                mask &= value[p] if transparent & (1 << p) else value[p] ^ 255
            mask ^= 255
        for p in range(4):
            planes[p][index] = (planes[p][index] & (mask ^ 255)) | (value[p] & mask)

    def move(distance):
        nonlocal position, saved, save_next
        position += distance
        if save_next:
            saved = position
            save_next = False
        write()

    def phase():
        nonlocal value, position, save_next
        value = pattern()
        position = saved
        save_next = True

    def take():
        nonlocal source
        if source >= len(data):
            raise ValueError("truncated Gem command stream")
        v = data[source]
        source += 1
        return v

    write()
    while True:
        code = take()
        if code == 0:
            if source >= len(data) or data[source] == 0:
                break
            phase()
            continue
        tag = 1 << (code.bit_length() - 1)
        low = code ^ tag
        if not low:
            count = (take() << 8) | take()
        elif low & (tag >> 1):
            count = ((low ^ (tag >> 1)) << 8) | take()
        else:
            count = low
        if count == 0:
            raise ValueError("zero Gem command count")
        if tag == 128:
            move(count)
        elif tag == 8:
            for index in range(count):
                if index:
                    value = pattern()
                move(1)
                save_next = True
            if source >= len(data) or data[source] == 0:
                break
            phase()
        elif tag in (64, 32, 16):
            for _ in range(count):
                move({64: 1, 32: 2, 16: 4}[tag])
        else:
            raise ValueError(f"unsupported Gem command {code:02X}")
    planar = b"".join(planes)
    # Packed B,R,G nibbles; verified port writes AE,AC,AA at 03CD6 onward.
    nibbles = [n for byte in data[16:40] for n in (byte >> 4, byte & 15)]
    palette = [(nibbles[i + 1] * 17, nibbles[i + 2] * 17, nibbles[i] * 17) for i in range(0, 48, 3)]
    return Picture(stride * 8, height, planar_indices(planar, stride * 8, height), palette, planar,
                   {"format": "Gem2", "layout": "plane-major B,R,G,I", "transparent": transparent,
                    "pattern_end": patterns, "command_start": command_start, "command_end": source})


def decode_hat(data: bytes) -> Picture:
    """Ending roll: SHED.EXE 01186 consumes 38 bytes per scrolling scanline."""
    raw = huffman_decode(data)
    if len(raw) % 38:
        raise ValueError("invalid HAT scanline size")
    height = len(raw) // 38
    return Picture(304, height, planar_indices(raw, 304, height, 1), [(0, 0, 0), (255, 255, 255)], raw,
                   {"format": "HAT", "layout": "1bpp, 38 bytes/row", "palette_source": "white preview"})


def decode_hp2(data: bytes, palette: list[tuple[int, int, int]]) -> list[Picture]:
    """Paragraph-indexed sprites, 8-row mask blocks; SH_MENU 043C1 onward.

    Coordinates are 16-pixel columns and 8-pixel rows. Each block has a mask
    followed by four optional planes. The palette is supplied by the caller.
    """
    raw = huffman_decode(data, 1)
    if len(raw) < 2:
        raise ValueError("truncated HP2 index")
    table_size = struct.unpack_from("<H", raw)[0] * 16
    if not 0 < table_size <= len(raw) or table_size % 2:
        raise ValueError("invalid HP2 index table")
    # The reserved 128-word index area can contain stale memory after the
    # populated ascending prefix (including non-sentinel garbage). Do not
    # interpret those bytes as frame pointers. Record the unverified tail.
    entries = []
    unverified_tail = None
    for frame in range(table_size // 2):
        paragraph = struct.unpack_from("<H", raw, frame * 2)[0]
        if paragraph in (0, 65535):
            break
        if paragraph * 16 >= len(raw) or (entries and paragraph <= entries[-1][1]):
            unverified_tail = frame
            break
        entries.append((frame, paragraph))
    pictures = []
    for frame, paragraph in entries:
        source = paragraph * 16
        if source < table_size or source >= len(raw):
            raise ValueError("invalid HP2 frame pointer")
        blocks = []
        while True:
            if source + 2 > len(raw):
                raise ValueError("truncated HP2 frame")
            if struct.unpack_from("<H", raw, source)[0] == 65535:
                break
            if source + 6 > len(raw):
                raise ValueError("truncated HP2 block header")
            x, y, words = struct.unpack_from("<hhH", raw, source)
            source += 6
            if not 0 < words <= 40 or not -80 <= x <= 80 or not -100 <= y <= 100:
                raise ValueError("invalid HP2 block geometry")
            length = words * 2 * 8

            def take(count):
                nonlocal source
                if source + count > len(raw):
                    raise ValueError("truncated HP2 plane")
                value = raw[source:source + count]
                source += count
                return value

            mask = take(length)
            planes = []
            for _ in range(4):
                enabled = int.from_bytes(take(2), "little")
                planes.append(take(length) if enabled else bytes(length))
            blocks.append((x * 16, y * 8, words * 16, mask, b"".join(planes)))
        if not blocks:
            continue
        left = min(b[0] for b in blocks)
        top = min(b[1] for b in blocks)
        width = max(b[0] + b[2] for b in blocks) - left
        height = max(b[1] + 8 for b in blocks) - top
        output = bytearray(width * height)
        alpha = bytearray(width * height)
        for x, y, block_width, mask, planes in blocks:
            pixels = planar_indices(planes, block_width, 8)
            for row in range(8):
                for col in range(block_width):
                    src = row * block_width + col
                    dst = (y - top + row) * width + x - left + col
                    if mask[src // 8] & (128 >> (src % 8)):
                        output[dst] = 0
                        alpha[dst] = 255
                    output[dst] |= pixels[src]
                    if pixels[src]:
                        alpha[dst] = 255
        pictures.append(Picture(width, height, bytes(output), palette, b"",
                                {"format": "HP2", "frame": frame, "x": left, "y": top,
                                 "index_policy": "ascending populated prefix",
                                 "unverified_index_tail_from": unverified_tail,
                                 "alpha": bytes(alpha)}))
    return pictures
