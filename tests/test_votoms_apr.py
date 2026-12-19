import struct
import unittest

from module.pc98_image.formats.votoms_apr import decode_apr


def apr(blocks, stride=1, height=4):
    return struct.pack('<7H', 0x100, stride, height, *map(len, blocks)) + bytes(48) + b''.join(blocks)


class VotomsAPRTests(unittest.TestCase):
    def test_literal_repeat_marker_repeat_plane_reference_and_inversion(self):
        data = apr([bytes.fromhex('FF 80 40 20 10'), bytes.fromhex('FE FE 00 04'),
                    bytes.fromhex('FD FD 41 04'), bytes.fromhex('FC FC C0 04')])
        image = decode_apr(data)
        self.assertEqual(image.planar[:4], bytes.fromhex('80 40 20 10'))
        self.assertEqual(image.planar[4:8], image.planar[:4])
        self.assertEqual(image.planar[8:12], bytes.fromhex('7F BF DF EF'))
        self.assertEqual(image.planar[12:], b'\xFC' * 4)

    def test_word_repeat_count_pair_and_column_order(self):
        image = decode_apr(apr([bytes.fromhex('FF FF E2 04 00 80 00')] * 4, stride=2))
        self.assertEqual(image.planar[:8], b'\x80\x00' * 4)
        self.assertEqual(image.indices[:16], bytes([15]) + bytes(7) + bytes([15]) + bytes(7))

    def test_invalid_block_boundaries_and_overflow(self):
        for block in [bytes.fromhex('FF FF C1'), bytes.fromhex('FF FF C0 05'), bytes.fromhex('FF 00')]:
            with self.subTest(block=block), self.assertRaises(ValueError):
                decode_apr(apr([block] * 4))


if __name__ == '__main__':
    unittest.main()
