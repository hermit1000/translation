"""Briganty SXT: uint32 size, LSB flags, zero-filled 4 KiB dictionary."""
import struct


class LZSS_Briganty:
    def decompress(self, data: bytes) -> bytes:
        if len(data) < 4:
            raise ValueError("Truncated Briganty LZSS header")
        size = struct.unpack_from("<I", data)[0]
        ring = bytearray(4096)
        position = 0xFEE
        source = 4
        output = bytearray()

        def take():
            nonlocal source
            if source >= len(data):
                raise ValueError("Truncated Briganty LZSS stream")
            value = data[source]
            source += 1
            return value

        while len(output) < size:
            flags = take()
            for bit in range(8):
                if len(output) == size:
                    break
                if flags & (1 << bit):
                    values = [take()]
                else:
                    low, high = take(), take()
                    offset = low | ((high & 0xF0) << 4)
                    length = (high & 15) + 3
                    if len(output) + length > size:
                        raise ValueError("Briganty LZSS match exceeds output size")
                    values = None
                for j in range(1 if values is not None else length):
                    value = values[0] if values is not None else ring[(offset + j) & 4095]
                    output.append(value)
                    ring[position] = value
                    position = (position + 1) & 4095
        if source != len(data):
            raise ValueError("Unexpected bytes after Briganty LZSS stream")
        return bytes(output)

    def compress(self, data: bytes) -> bytes:
        ring = bytearray(4096)
        position = 0xFEE
        output = bytearray(struct.pack("<I", len(data)))
        source = 0
        while source < len(data):
            flag_position = len(output)
            output.append(0)
            for bit in range(8):
                if source == len(data):
                    break
                best_length, best_offset = 0, 0
                maximum = min(18, len(data) - source)
                candidate = ring.find(data[source:source + 1])
                while candidate != -1 and maximum >= 3:
                    length = 0
                    while length < maximum:
                        index = (candidate + length) & 4095
                        distance = (index - position) & 4095
                        value = data[source + distance] if distance < length else ring[index]
                        if value != data[source + length]:
                            break
                        length += 1
                    if length > best_length:
                        best_length, best_offset = length, candidate
                        if length == maximum:
                            break
                    candidate = ring.find(data[source:source + 1], candidate + 1)
                if best_length >= 3:
                    output.extend((best_offset & 255, ((best_offset >> 4) & 0xF0) | (best_length - 3)))
                    count = best_length
                else:
                    output[flag_position] |= 1 << bit
                    output.append(data[source])
                    count = 1
                for value in data[source:source + count]:
                    ring[position] = value
                    position = (position + 1) & 4095
                source += count
        return bytes(output)
