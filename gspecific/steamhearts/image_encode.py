"""HEM/Gem and HP2 writers using the original palette and sprite geometry."""
from __future__ import annotations

from collections import Counter
import heapq
import struct

from PIL import Image

from .image_codec import Picture, decode_gem, decode_hat, decode_hp2, decode_toy, huffman_decode


class BitWriter:
    def __init__(self):
        self.data = bytearray()
        self.value = self.count = 0

    def put(self, value, count):
        for shift in range(count - 1, -1, -1):
            self.value = (self.value << 1) | ((value >> shift) & 1)
            self.count += 1
            if self.count == 8:
                self.data.append(self.value)
                self.value = self.count = 0

    def finish(self):
        if self.count:
            self.data.append(self.value << (8 - self.count))
        return bytes(self.data)


def huffman_encode(data: bytes) -> bytes:
    if not data:
        raise ValueError("cannot encode an empty Huffman stream")
    heap = [(count, symbol, symbol) for symbol, count in sorted(Counter(data).items())]
    heapq.heapify(heap)
    serial = 256
    # The native reader expects a branch at the root, including uniform data.
    if len(heap) == 1:
        symbol = heap[0][2] ^ 1
        heapq.heappush(heap, (0, symbol, symbol))
    while len(heap) > 1:
        a, _, left = heapq.heappop(heap)
        b, _, right = heapq.heappop(heap)
        heapq.heappush(heap, (a + b, serial, (left, right)))
        serial += 1
    bits = BitWriter()
    paths = {}

    def write_tree(node, path=0, depth=0):
        if isinstance(node, int):
            bits.put(0, 1)
            bits.put(node, 8)
            paths[node] = (path, depth)
        else:
            bits.put(1, 1)
            write_tree(node[0], path << 1, depth + 1)
            write_tree(node[1], (path << 1) | 1, depth + 1)

    write_tree(heap[0][2])
    for symbol in data:
        bits.put(*paths[symbol])
    return struct.pack("<I", len(data)) + bits.finish()


def indices_to_planar(indices, width, height):
    if width % 8 or len(indices) != width * height or any(p > 15 for p in indices):
        raise ValueError("invalid 4bpp image dimensions or indices")
    size = width * height // 8
    result = bytearray(size * 4)
    for i, pixel in enumerate(indices):
        for plane in range(4):
            if pixel & (1 << plane):
                result[plane * size + i // 8] |= 128 >> (i % 8)
    return bytes(result)


def encode_hat(original: bytes, indices: bytes) -> bytes:
    reference = decode_hat(original)
    if len(indices) != reference.width * reference.height or any(v not in (0, 1) for v in indices):
        raise ValueError("HAT requires original dimensions and black/white pixels")
    if indices == reference.indices:
        return original
    planar = bytearray(len(indices) // 8)
    for i, pixel in enumerate(indices):
        if pixel:
            planar[i // 8] |= 128 >> (i % 8)
    # HAT is a bare Huffman stream. Its output exceeds 64 KiB, and SHED
    # streams the input while advancing the output segment on DI wrap.
    encoded = huffman_encode(bytes(planar))
    if decode_hat(encoded).indices != indices:
        raise AssertionError("HAT round-trip mismatch")
    return encoded


def encode_toy5(original: bytes, indices: bytes, *, reference: Picture | None = None) -> bytes:
    reference = decode_toy(original) if reference is None else reference
    if reference.metadata["format"] != "TOY5":
        raise ValueError("only TOY5 encoding is supported")
    if indices == reference.indices:
        return original
    planar = indices_to_planar(indices, reference.width, reference.height)
    size = reference.width * reference.height // 8
    tuples = [bytes(planar[p * size + i] for p in range(4)) for i in range(size)]
    flags = BitWriter()
    literals = bytearray()
    cache = [bytes(4)] * 256
    cache_position = position = 0

    def gamma(value):
        count = value.bit_length()
        flags.put(0, count - 1)
        flags.put(value, count)

    while position < size:
        value = tuples[position]
        if value not in cache:
            flags.put(0, 1)
            literals.extend(value)
            cache[cache_position] = value
            cache_position = (cache_position + 1) & 255
            position += 1
        else:
            end = position + 1
            while end < size and tuples[end] == value:
                end += 1
            flags.put(1, 1)
            gamma(1)  # selector 1: cache reference
            gamma(end - position)
            literals.append(cache.index(value))
            position = end
    packed_flags = flags.finish()
    if len(packed_flags) > 65535:
        raise ValueError("TOY5 flag stream exceeds its 16-bit length field")
    header = bytearray(original[:56])
    struct.pack_into("<H", header, 6, len(packed_flags))
    encoded = bytes(header + packed_flags + literals)
    if len(encoded) > 65535:
        raise ValueError("encoded TOY5 exceeds supported 64 KiB input")
    if decode_toy(encoded).indices != indices:
        raise AssertionError("TOY5 round-trip mismatch")
    return encoded


def png_pixels(path, reference: Picture):
    """Exact palette mapping; preserve duplicate-color indices where possible."""
    with Image.open(path) as image:
        if image.size != (reference.width, reference.height):
            raise ValueError(f"{path}: expected {reference.width}x{reference.height}, got {image.size}")
        rgba = list(image.convert("RGBA").getdata())
        indexed = image.tobytes() if image.mode == "P" else None
    colors = {rgb: i for i, rgb in reversed(list(enumerate(reference.palette)))}
    output, alpha = bytearray(), bytearray()
    sprite = "alpha" in reference.metadata
    for pos, (r, g, b, a) in enumerate(rgba):
        if a not in (0, 255) or (not sprite and a != 255):
            raise ValueError(f"{path}: pixel {pos % reference.width},{pos // reference.width}: unsupported alpha {a}")
        rgb = (r, g, b)
        if sprite and a == 0:
            value = 0
        elif indexed is not None and indexed[pos] < 16 and reference.palette[indexed[pos]] == rgb:
            value = indexed[pos]
        elif reference.palette[reference.indices[pos]] == rgb:
            value = reference.indices[pos]
        elif rgb in colors:
            value = colors[rgb]
        else:
            raise ValueError(f"{path}: pixel {pos % reference.width},{pos // reference.width}: color {rgb} is outside original palette")
        output.append(value)
        alpha.append(a)
    return bytes(output), bytes(alpha)


def encode_gem(original: bytes, indices: bytes) -> bytes:
    reference = decode_gem(original)
    if indices == reference.indices:
        return original
    if reference.metadata["transparent"] != 65535:
        raise ValueError("editing transparent Gem images is not supported")
    planar = indices_to_planar(indices, reference.width, reference.height)
    stride, height = reference.width // 8, reference.height
    size = stride * height
    groups = {}
    # Gem traverses columns first. Each phase writes one pattern at sparse
    # increasing positions, then restarts from the previous phase's anchor.
    for column in range(stride):
        for row in range(height):
            address = row * stride + column
            value = bytes(planar[p * size + address] for p in range(4))
            groups.setdefault(value, []).append(column * height + row)
    patterns, commands = bytearray(), bytearray()
    saved = 0
    for phase, (value, positions) in enumerate(groups.items()):
        patterns.extend(value)
        if phase:
            commands.append(0)
        position = saved
        n = 1 if phase == 0 else 0
        while n < len(positions):
            destination = positions[n]
            distance = destination - position
            if not 0 < distance <= 65535:
                raise ValueError("invalid Gem phase movement")
            # Native repeat commands write runs at stride 1, 2 or 4.
            # Keep the phase's first movement explicit so its anchor is saved.
            run = 1
            if distance in (1, 2, 4) and not (phase and n == 0):
                while n + run < len(positions) and positions[n + run] - positions[n + run - 1] == distance:
                    run += 1
            if run >= 2:
                tag = {1: 64, 2: 32, 4: 16}[distance]
                if run < tag // 2:
                    commands.append(tag | run)
                elif run < (tag // 2) * 256:
                    commands.extend((tag | (tag // 2) | (run >> 8), run & 255))
                else:
                    commands.extend((tag, run >> 8, run & 255))
                position = positions[n + run - 1]
                n += run
                continue
            # Tag 80, low zero: two-byte big-endian distance.
            if distance < 64:
                commands.append(0x80 | distance)
            elif distance < 16384:
                commands.extend((0xC0 | (distance >> 8), distance & 255))
            else:
                commands.extend((0x80, distance >> 8, distance & 255))
            position = destination
            if phase and n == 0:
                saved = destination
            n += 1
    commands.extend(b"\x00\x00")
    prefix_end = original.index(0, 40) + 1
    prefix = bytearray(original[:prefix_end])
    struct.pack_into("<I", prefix, 12, prefix_end + len(patterns))
    result = bytes(prefix + patterns + commands)
    if decode_gem(result).indices != indices:
        raise AssertionError("Gem round-trip mismatch")
    return result


def packed_resource(raw):
    # SH_MENU's resources use segment-local 16-bit streams and buffers.
    if len(raw) > 65535:
        raise ValueError(f"unpacked resource exceeds 64 KiB: {len(raw)} bytes")
    result = b"\x02" + huffman_encode(raw)
    if len(result) > 65535:
        raise ValueError("compressed resource exceeds 64 KiB")
    return result


def encode_hem(original: bytes, indices: bytes) -> bytes:
    if original[:1] != b"\x02":
        raise ValueError("unsupported HEM header")
    raw = huffman_decode(original, 1)
    encoded = encode_gem(raw, indices)
    return original if encoded == raw else packed_resource(encoded)


def sprite_bytes(reference, indices, alpha):
    width, height = reference.width, reference.height
    left, top = reference.metadata["x"], reference.metadata["y"]
    if width % 16 or height % 8 or left % 16 or top % 8 or len(alpha) != width * height:
        raise ValueError("invalid HP2 sprite geometry")
    if left // 16 == -1 or not -80 <= left // 16 <= 80 or not 0 < width // 16 <= 40:
        raise ValueError("HP2 x coordinate collides with terminator or exceeds supported geometry")
    if not -100 <= top // 8 <= (top + height - 8) // 8 <= 100:
        raise ValueError("HP2 y coordinate exceeds supported geometry")
    if len(indices) != width * height or any(a not in (0, 255) for a in alpha):
        raise ValueError("invalid HP2 sprite pixels/alpha")
    visible = bytes(p if a else 0 for p, a in zip(indices, alpha))
    planar = indices_to_planar(visible, width, height)
    plane_size, row_bytes = width * height // 8, width // 8
    result = bytearray()
    for row in range(0, height, 8):
        result.extend(struct.pack("<hhH", left // 16, (top + row) // 8, width // 16))
        mask = bytearray(row_bytes * 8)
        for i, a in enumerate(alpha[row * width:(row + 8) * width]):
            if a:
                mask[i // 8] |= 128 >> (i % 8)
        result.extend(mask)
        for plane in range(4):
            offset = plane * plane_size + row * row_bytes
            data = planar[offset:offset + row_bytes * 8]
            enabled = any(data)
            result.extend(struct.pack("<H", 65535 if enabled else 0))
            if enabled:
                result.extend(data)
    result.extend(b"\xff\xff")
    return bytes(result)


def encode_hp2(original: bytes, palette, replacements: dict[int, tuple[bytes, bytes]]) -> bytes:
    if original[:1] != b"\x02":
        raise ValueError("unsupported HP2 header")
    pictures = decode_hp2(original, palette)
    by_frame = {p.metadata["frame"]: p for p in pictures}
    if replacements.keys() - by_frame.keys():
        raise ValueError("unknown HP2 frame number")
    changed = {i: pixels for i, pixels in replacements.items()
               if pixels != (by_frame[i].indices, by_frame[i].metadata["alpha"])}
    if not changed:
        return original
    if any(p.metadata["unverified_index_tail_from"] is not None for p in pictures):
        raise ValueError("cannot rebuild HP2 with unverified index tail")
    raw = huffman_decode(original, 1)
    table_size = struct.unpack_from("<H", raw)[0] * 16
    pointers = []
    for i in range(table_size // 2):
        pointer = struct.unpack_from("<H", raw, i * 2)[0]
        if pointer in (0, 65535):
            break
        pointers.append(pointer * 16)
    result = bytearray(raw[:table_size])
    for i, offset in enumerate(pointers):
        result.extend(bytes(-len(result) % 16))
        struct.pack_into("<H", result, i * 2, len(result) // 16)
        end = pointers[i + 1] if i + 1 < len(pointers) else len(raw)
        result.extend(sprite_bytes(by_frame[i], *changed[i]) if i in changed else raw[offset:end])
    encoded = packed_resource(bytes(result))
    decoded = {p.metadata["frame"]: p for p in decode_hp2(encoded, palette)}
    for i, reference in by_frame.items():
        want = replacements.get(i, (reference.indices, reference.metadata["alpha"]))
        actual = decoded[i]
        visible = bytes(p if a else 0 for p, a in zip(want[0], want[1]))
        if (actual.indices, actual.metadata["alpha"]) != (visible, want[1]):
            raise AssertionError(f"HP2 round-trip mismatch in frame {i}")
        if (actual.width, actual.height, actual.metadata["x"], actual.metadata["y"]) != (
                reference.width, reference.height, reference.metadata["x"], reference.metadata["y"]):
            raise AssertionError(f"HP2 geometry mismatch in frame {i}")
    return encoded
