"""Regression checks for source preservation, variable text and fixed EXE slots."""

import json
import io
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from gspecific.genmu.encode_dialogue import encode_korean
from gspecific.raika.encode_dialogue import encode_exe, encode_members, translated_bytes
from gspecific.raika.encode_images import encode_mask, planar_to_indices, read_indices
from gspecific.raika.extract_exe_text import extract_exe_text


class EncodingTests(unittest.TestCase):
    def test_exe_extracts_fullwidth_spaces_without_losing_translations(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            (workspace / 'jpn-pc98').mkdir()
            first = 'こんにちは'.encode('cp932') + b'\x00'
            second = '\u3000%s様\n\n\u3000でよろしいですか？'.encode('cp932') + b'\x00'
            source = workspace / 'jpn-pc98/RK.EXE'
            source.write_bytes(first)
            with patch('gspecific.raika.extract_exe_text.TEXT_RANGES', ((0, len(first)),)):
                self.assertEqual(extract_exe_text(workspace), 1)
            path = workspace / 'script-pc98/RK.EXE_lang.json'
            doc = json.loads(path.read_text(encoding='utf-8'))
            doc['entries'][0]['translation'] = '안녕하세요.'
            path.write_text(json.dumps(doc), encoding='utf-8')
            source.write_bytes(first + second)
            with patch('gspecific.raika.extract_exe_text.TEXT_RANGES', ((0, len(first + second)),)):
                self.assertEqual(extract_exe_text(workspace), 2)
            saved = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(saved['entries'][0], doc['entries'][0])
            self.assertEqual(saved['entries'][1]['original'], second[:-1].decode('cp932'))
            self.assertEqual(saved['entries'][1]['offset'], len(first))

    def test_mask_bit_order_and_polarity(self):
        source = struct.pack('<HH', 8, 2) + b'\x00\x00'
        image = Image.new('RGB', (8, 2), 'white')
        for point in ((0, 0), (7, 0), (3, 1), (4, 1)):
            image.putpixel(point, (0, 0, 0))
        stream = io.BytesIO()
        image.save(stream, format='PNG')
        stream.seek(0)
        self.assertEqual(encode_mask(source, stream), source[:4] + b'\x81\x18')

    def test_mask_rejects_grayscale_transparency_and_wrong_size(self):
        source = struct.pack('<HH', 8, 2) + b'\x00\x00'
        for size, color in [((8, 2), (128, 128, 128, 255)),
                            ((8, 2), (0, 0, 0, 0)), ((8, 3), (0, 0, 0, 255))]:
            stream = io.BytesIO()
            Image.new('RGBA', size, color).save(stream, format='PNG')
            stream.seek(0)
            with self.assertRaises(ValueError):
                encode_mask(source, stream)

    def test_quote_replacement_keeps_commands_and_untranslated_bytes(self):
        raw = '3\r\n"こんにちは"\r\n"nameさん/3"\r\n'.encode('cp932')
        first = raw.index(b'"') + 1
        second = raw.index(b'"', first) + 3
        second = raw.index(b'"', second) + 1
        entries = [dict(id='0000', offset=first, size=10, original='こんにちは', translation='안녕'),
                   dict(id='0001', offset=second, size=10, original='nameさん/3', translation='')]
        document = dict(format='raika-nsx-lang-v1', archive='RK1.NSX', member='TEST.DEF',
                        offset=10, size=len(raw), encoding='cp932', entries=entries)
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            (workspace / 'script-pc98').mkdir()
            path = workspace / 'script-pc98/RK1.NSX__TEST.DEF_lang.json'
            path.write_text(json.dumps(document), encoding='utf-8')
            with patch('gspecific.raika.encode_dialogue.members', return_value={'TEST.DEF': (10, raw)}):
                result = encode_members(workspace, 'RK1.NSX')['TEST.DEF']
            self.assertEqual(result, b'3\r\n"' + encode_korean('안녕') + b'"\r\n"' + 'nameさん/3'.encode('cp932') + b'"\r\n')

    def test_dialogue_controls_cannot_be_dropped(self):
        for source, translation in [('nameさん/3', '님/3'), ('あ/3', '아/2'), ('あ', '"아"')]:
            with self.assertRaises(ValueError):
                translated_bytes(dict(id='test', original=source, translation=translation), quoted=True)

    def test_printf_and_bell_must_be_preserved(self):
        for source, translation in [('%sです', '%d입니다'), ('親です\x07', '선입니다')]:
            with self.assertRaises(ValueError):
                translated_bytes(dict(id='test', original=source, translation=translation))

    def test_original_multiline_dialogue_is_allowed(self):
        entry = dict(id='0015', original='また選んでくれるなんて\r\n感激です。',
                     translation='또 골라 주시다니\r\n감격이에요.')
        self.assertEqual(translated_bytes(entry, quoted=True), encode_korean(entry['translation']))

    def test_new_or_reformatted_line_breaks_are_rejected(self):
        for source, translation in [('あ', '아\r\n'), ('あ\r\nい', '아\n이'),
                                    ('あ\r\nい\nう', '아\n이\r\n우')]:
            with self.assertRaises(ValueError):
                translated_bytes(dict(id='test', original=source, translation=translation), quoted=True)

    def test_exe_overflow_rejected_and_padding_preserves_neighbors(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            (workspace / 'jpn-pc98').mkdir()
            (workspace / 'script-pc98').mkdir()
            raw = 'あなた'.encode('cp932') + b'\x00'
            (workspace / 'jpn-pc98/RK.EXE').write_bytes(b'BEFORE' + raw + b'AFTER')
            entry = dict(id='000006', offset=6, size=len(raw), original='あなた', translation='나')
            doc = dict(format='raika-exe-lang-v1', source='RK.EXE', encoding='cp932', entries=[entry])
            path = workspace / 'script-pc98/RK.EXE_lang.json'
            path.write_text(json.dumps(doc), encoding='utf-8')
            self.assertEqual(encode_exe(workspace), b'BEFORE' + (encode_korean('나') + b'\x00').ljust(len(raw), b'\x00') + b'AFTER')
            entry['translation'] = '매우 긴 번역문'
            path.write_text(json.dumps(doc), encoding='utf-8')
            with self.assertRaises(ValueError):
                encode_exe(workspace)

    def test_planar_bit_order(self):
        self.assertEqual(planar_to_indices(bytes([0x80, 0x40, 0x20, 0x10]), 8, 1), bytes([1, 2, 4, 8, 0, 0, 0, 0]))

    def test_name_relocation_preserves_far_segment_and_host_terminator(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            (workspace / 'jpn-pc98').mkdir()
            (workspace / 'script-pc98').mkdir()
            source = bytearray(0x1B100)
            struct.pack_into('<H', source, 6, 1)
            struct.pack_into('<H', source, 8, 0x2E0)
            struct.pack_into('<H', source, 24, 0x3E)
            segment_site = 0x1A6F8 - 0x2E00
            struct.pack_into('<HH', source, 0x3E, segment_site % 16, segment_site // 16)
            struct.pack_into('<HH', source, 0x1A6F6, 0xC3, 0x178A)
            name = '蕾花'.encode('cp932') + b'\x00'
            source[0x1A763:0x1A768] = name
            source[0x1AFB1:0x1AFD9] = b'x' * 39 + b'\x00'
            source[0x1AFD9:0x1AFDE] = b'AFTER'
            (workspace / 'jpn-pc98/RK.EXE').write_bytes(source)
            name_entry = dict(id='01A763', offset=0x1A763, size=5, original='蕾花', translation='라이카')
            host_entry = dict(id='01AFB1', offset=0x1AFB1, size=40, original='x' * 39, translation='짧게')
            doc = dict(format='raika-exe-lang-v1', source='RK.EXE', encoding='cp932', entries=[name_entry, host_entry])
            path = workspace / 'script-pc98/RK.EXE_lang.json'
            path.write_text(json.dumps(doc), encoding='utf-8')
            result = encode_exe(workspace)
            offset, segment = struct.unpack_from('<HH', result, 0x1A6F6)
            target = 0x2E00 + segment * 16 + offset
            expected = encode_korean('라이카') + b'\x00'
            self.assertEqual(result[target:target + len(expected)], expected)
            self.assertEqual(segment, 0x178A)
            self.assertEqual(result[0x1AFB1:target], encode_korean('짧게') + b'\x00')
            self.assertEqual(result[0x1A763:0x1A768], name)
            self.assertEqual(result[0x1AFD9:0x1AFDE], b'AFTER')
            self.assertEqual(len(result), len(source))
            host_entry['translation'] = ''
            path.write_text(json.dumps(doc), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Insufficient translated-string padding'):
                encode_exe(workspace)

    def test_rgba_requires_exact_opaque_palette(self):
        palette = [g * 17 for g in range(16) for _ in range(3)]
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'edit.png'
            Image.new('RGBA', (8, 1), (221, 221, 221, 255)).save(path)
            self.assertEqual(read_indices(path, (8, 1), palette), bytes([13] * 8))
            Image.new('RGBA', (8, 1), (221, 221, 221, 0)).save(path)
            with self.assertRaises(ValueError):
                read_indices(path, (8, 1), palette)


if __name__ == '__main__':
    unittest.main()
