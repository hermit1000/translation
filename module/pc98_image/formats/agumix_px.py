"""AGUMIX PX codec, derived from Queen of Duellist's PX loader."""

import struct


def decode_px(data: bytes):
    """Return width, height, RGB palette, indices and consumed bit count."""
    if len(data) < 52:
        raise ValueError("Truncated PX header")
    width, height = struct.unpack_from(">HH", data)
    if not width or not height or width % 8:
        raise ValueError("Invalid PX dimensions")
    if any(value & 15 for value in data[4:52]):
        raise ValueError("Invalid PX palette")
    palette = [tuple(value * 17 // 16 for value in data[i:i + 3])
               for i in range(4, 52, 3)]
    position = 416

    def bits(count=1):
        nonlocal position
        value = 0
        for _ in range(count):
            if position >= len(data) * 8:
                raise ValueError("Truncated PX bitstream")
            value = (value << 1) | ((data[position // 8] >> (7 - position % 8)) & 1)
            position += 1
        return value

    tables = [[(context - index) & 15 for index in range(16)]
              for context in range(16)]

    def color(context):
        if bits():
            index = bits()
        elif not bits():
            index = 2 + bits()
        elif not bits():
            index = 4 + bits(2)
        else:
            index = 8 + bits(3)
        table = tables[context]
        value = table.pop(index)
        table.insert(0, value)
        return value

    first = color(0)
    second = color(first)
    pixels = bytearray([first, second] * width)
    end = (height + 2) * width
    previous = -1
    while len(pixels) < end:
        mode = bits(2)
        if mode == 3:
            mode += bits()
        if mode == previous:
            context = pixels[-1]
            while True:
                for _ in range(2):
                    context = color(context)
                    pixels.append(context)
                if len(pixels) >= end or not bits():
                    break
            previous = -1
        else:
            previous = mode
            count = 1
            if bits():
                size = 1
                while bits():
                    size += 1
                    if size > 24:
                        raise ValueError("Invalid PX run length")
                count = (1 << size) + bits(size)
            distance = (2 if pixels[-1] == pixels[-2] else 4) if mode == 0 else (
                width, width * 2, width - 1, width + 1)[mode - 1]
            for _ in range(min(count * 2, end - len(pixels))):
                pixels.append(pixels[-distance])
    return width, height, palette, bytes(pixels[2 * width:end]), position


def encode_px(source: bytes, indices: bytes) -> bytes:
    """Encode row-major indices, preserving the source dimensions and palette."""
    width, height, _, _, _ = decode_px(source)
    if len(indices) != width * height or any(pixel > 15 for pixel in indices):
        raise ValueError("Expected width*height indices in range 0..15")
    output = bytearray(source[:52])
    accumulator = pending = 0

    def bits(value, count=1):
        nonlocal accumulator, pending
        accumulator = (accumulator << count) | value
        pending += count
        while pending >= 8:
            pending -= 8
            output.append((accumulator >> pending) & 255)
        accumulator &= (1 << pending) - 1

    tables = [[(context - index) & 15 for index in range(16)]
              for context in range(16)]

    def color(context, value):
        table = tables[context]
        index = table.index(value)
        if index < 2:
            bits(1)
            bits(index)
        elif index < 4:
            bits(0, 2)
            bits(index - 2)
        elif index < 8:
            bits(2, 3)
            bits(index - 4, 2)
        else:
            bits(3, 3)
            bits(index - 8, 3)
        table.pop(index)
        table.insert(0, value)

    def mode(value):
        bits(value, 2) if value < 3 else bits(value + 3, 3)

    def run_length(pairs):
        if pairs == 1:
            bits(0)
        else:
            size = pairs.bit_length() - 1
            bits(1)
            bits((1 << size) - 2, size)  # Unary size-1 ones and a zero.
            bits(pairs - (1 << size), size)

    first, second = indices[:2]
    color(0, first)
    color(first, second)
    pixels = bytes([first, second]) * width + bytes(indices)
    end = len(pixels)
    position = width * 2
    previous = -1

    def best_copy(at, excluded=-1):
        distances = (2 if pixels[at - 1] == pixels[at - 2] else 4,
                     width, width * 2, width - 1, width + 1)
        best_mode, best_pairs = -1, 0
        for candidate, distance in enumerate(distances):
            if candidate == excluded:
                continue
            length = 0
            # The game's final-row callback returns directly to the caller.
            # A copy would leave DS pointing at the scratch segment. Reserve
            # the final pair for a literal, which retains the input DS.
            # Copy lengths are 16-bit pair counts in the original routine.
            while (at + length < end - 2 and length < 0x1FFFE
                   and pixels[at + length] == pixels[at + length - distance]):
                length += 1
            pairs = length // 2
            if pairs > best_pairs:
                best_mode, best_pairs = candidate, pairs
        return best_mode, best_pairs

    while position < end:
        candidate, pairs = best_copy(position, previous)
        if pairs >= 2 or previous == -1:
            if pairs < 1:
                raise ValueError("No copy available after literal block")
            mode(candidate)
            run_length(pairs)
            previous = candidate
            position += pairs * 2
        else:
            # Repeating the previous copy mode switches to literal pairs.
            mode(previous)
            while True:
                color(pixels[position - 1], pixels[position])
                color(pixels[position], pixels[position + 1])
                position += 2
                if position == end or best_copy(position)[1] >= 2:
                    bits(0)
                    break
                bits(1)
            previous = -1
    if pending:
        bits(0, 8 - pending)
    # The 16-bit game reader fetches whole words even near the stream end.
    if (len(output) - 52) & 1:
        output.append(0)
    output.extend(b"\0\0")
    return bytes(output)
