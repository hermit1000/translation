"""Round-trip coverage for the AGUMIX PX bitstream encoder."""

import random
import struct
import unittest

from module.pc98_image.formats.agumix_px import decode_px, encode_px


def black_source(width, height):
    pairs = width * height // 2
    size = pairs.bit_length() - 1
    run = "0" if pairs == 1 else "1" + "1" * (size - 1) + "0" + format(pairs - (1 << size), f"0{size}b")
    bits = "101000" + run  # Two zero seed colors, then copy mode zero.
    bits += "0" * (-len(bits) % 16)
    payload = int(bits, 2).to_bytes(len(bits) // 8, "big")
    palette = bytes(v * 16 for v in range(16) for _ in range(3))
    return struct.pack(">HH", width, height) + palette + payload + b"\0\0"


class AgumixPxTests(unittest.TestCase):
    def test_patterns(self):
        randomizer = random.Random(715)
        width, height = 32, 24
        row = bytes(randomizer.randrange(16) for _ in range(width))
        patterns = [
            b"\0" * (width * height),
            bytes([1, 15]) * (width * height // 2),
            bytes(range(16)) * (width * height // 16),
            row * height,
            b"".join(row[y % width:] + row[:y % width] for y in range(height)),
            b"".join(row[-(y % width):] + row[:-(y % width)] if y % width else row
                     for y in range(height)),
            b"".join(row if y % 2 == 0 else row[::-1] for y in range(height)),
            bytes(randomizer.randrange(16) for _ in range(width * height)),
        ]
        source = black_source(width, height)
        for index, pixels in enumerate(patterns):
            with self.subTest(pattern=index):
                encoded = encode_px(source, pixels)
                self.assertEqual(encoded[:52], source[:52])
                self.assertEqual(decode_px(encoded)[3], pixels)

    def test_short_images(self):
        for width, height in ((8, 1), (8, 2), (16, 1), (80, 12)):
            source = black_source(width, height)
            pixels = bytes((i * 11 + i // width) % 16 for i in range(width * height))
            self.assertEqual(decode_px(encode_px(source, pixels))[3], pixels)

    def test_invalid_indices_rejected(self):
        source = black_source(8, 2)
        for pixels in (b"\0" * 15, b"\0" * 17, b"\x10" * 16):
            with self.assertRaises(ValueError):
                encode_px(source, pixels)

    def test_final_pair_is_literal_to_preserve_game_data_segment(self):
        source = black_source(8, 1)
        encoded = encode_px(source, b"\0" * 8)
        # Seeds 10/10; mode 00; run(3)=101; repeated mode 00;
        # final literal colors 10/10; continuation 0.
        self.assertEqual(encoded[52:54], bytes.fromhex("a294"))
        self.assertEqual(decode_px(encoded)[3], b"\0" * 8)

    def test_large_constant_image_splits_16bit_copy_counts(self):
        source = black_source(640, 400)
        pixels = b"\0" * (640 * 400)
        encoded = encode_px(source, pixels)
        self.assertEqual(decode_px(encoded)[3], pixels)


if __name__ == "__main__":
    unittest.main()
