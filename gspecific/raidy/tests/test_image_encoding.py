"""Round-trip compression patterns against the original PC-98 x86 loader."""

import random
import struct
import unittest

from gspecific.raidy.image_codec import encode_mog
from gspecific.raidy.scripts import DEFAULT_WORKSPACE
from gspecific.raidy.verify_images import verify_original_loader


class MogEncoderTests(unittest.TestCase):
    def check(self, indices, width=32, height=32):
        header = bytearray(64)
        struct.pack_into("<3H", header, 48, 0, width, height)
        encoded, result = encode_mog(bytes(header), bytes(indices))
        self.assertEqual(result["indices"], bytes(indices))
        self.assertEqual(encoded[:64], header)
        for edition, suffix, name in [("hd", "", "ZVA.EXE"), ("cd", "-cd", "ZVA21.EXE")]:
            executable = DEFAULT_WORKSPACE / f"jpn-pc98{suffix}" / name
            if executable.is_file():
                self.assertTrue(verify_original_loader(executable.read_bytes(), encoded, result, edition))

    def test_solid_runs_and_column_copies(self):
        for color in (0, 1, 7, 15):
            with self.subTest(color=color):
                self.check([color] * 1024)

    def test_plane_delta_and_literal_patterns(self):
        randomizer = random.Random(774)
        self.check([randomizer.randrange(16) for _ in range(1024)])
        self.check([(x // 3 + y // 7) % 16 for y in range(32) for x in range(32)])

    def test_reject_invalid_indices(self):
        header = bytearray(64)
        struct.pack_into("<3H", header, 48, 0, 8, 1)
        with self.assertRaises(ValueError):
            encode_mog(bytes(header), bytes([16] * 8))


if __name__ == "__main__":
    unittest.main()
