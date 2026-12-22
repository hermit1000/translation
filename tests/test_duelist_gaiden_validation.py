"""Synthetic Gaiden checks requiring no game resources."""

import struct
import unittest
from unittest.mock import Mock

from gspecific.duelist_gaiden.acmp import decode, encode_literals
from gspecific.duelist_gaiden.write_scripts import Encoder, verify_resource


class GaidenValidationTests(unittest.TestCase):
    def test_acmp_flag_boundaries(self):
        for size in (0, 1, 14, 15, 16, 17, 31, 256, 11000):
            with self.subTest(size=size):
                data = bytes(i % 256 for i in range(size))
                self.assertEqual(decode(encode_literals(data)), data)

    def test_invalid_glyph_trails_rejected(self):
        encoder = Encoder.__new__(Encoder)
        encoder.font = Mock()
        encoder.required = {}
        for code in ('8100', '813F', '817F', '81FD'):
            with self.subTest(code=code):
                encoder.font.get_code.return_value = code
                with self.assertRaisesRegex(ValueError, 'Invalid two-byte glyph'):
                    encoder.character('가')
        encoder.font.get_code.return_value = '8140'
        self.assertEqual(encoder.character('가'), b'\x81\x40')

    def documents(self, storage, **extra):
        info = dict(storage=storage, source='MSG.BIN', entries=[
            dict(id='dialogue:0', original_hex='4142', **extra)])
        lang = dict(entries=[dict(id='dialogue:0', original='AB', translation='')])
        return info, lang

    def test_sequential_payload_and_tail_verified(self):
        info, lang = self.documents('sequential-nul-slots')
        verify_resource(b'AB\0\0', info, lang, None)
        for output in (b'AC\0\0', b'AB\0X'):
            with self.assertRaises(ValueError):
                verify_resource(output, info, lang, None)

    def test_archive_bounds_and_payload_verified(self):
        info, lang = self.documents('paragraph-archive', offset_field=12)
        info['size'] = 528
        output = bytearray(528)
        struct.pack_into('<HH', output, 12, 32, 1)
        output[512:515] = b'AB\x1a'
        verify_resource(output, info, lang, None)
        output[512] = ord('X')
        with self.assertRaisesRegex(ValueError, 'readback mismatch'):
            verify_resource(output, info, lang, None)
        struct.pack_into('<HH', output, 12, 0, 1)
        with self.assertRaisesRegex(ValueError, 'outside data region'):
            verify_resource(output, info, lang, None)

    def test_page_payload_and_tail_verified(self):
        info, lang = self.documents('delimited-pages')
        info.update(page_separator_hex='0c', suffix_hex='1a')
        verify_resource(b'AB\x1a\0', info, lang, None)
        for output in (b'AC\x1a\0', b'AB\x1aX'):
            with self.assertRaises(ValueError):
                verify_resource(output, info, lang, None)

    def test_unknown_storage_rejected(self):
        info, lang = self.documents('unsupported')
        with self.assertRaisesRegex(ValueError, 'Unknown storage'):
            verify_resource(b'', info, lang, None)


if __name__ == '__main__':
    unittest.main()
