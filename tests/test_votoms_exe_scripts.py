import struct
import unittest

from module.font_table import FontTable
from gspecific.votoms.prepare_exe_scripts import (
    CODE_ROOT, HIRAGANA_TABLE, extract_strings, fixed_text, merge_existing, migrate_pair,
)


def executable(payload):
    data = bytearray(0x140)
    data[:2] = b'MZ'
    struct.pack_into('<H', data, 8, 4)
    data[0x40:0x45] = bytes.fromhex('BA 10 00 8E DA')
    return bytes(data) + payload


class VotomsExeExtractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.font = FontTable(CODE_ROOT / 'font_table/font_table-jpn.json')
        cls.font.set_custom_char({'0A': '␂', '0D': '␍'})

    def test_dollar_crlf_and_format_tokens_are_protected(self):
        raw = executable('案内%d$次の行\r\n説明。$PROMPT \x00CD \x00'.encode('cp932'))
        _, strings, records, rejected = extract_strings(raw, self.font, dos_dollar=True)
        self.assertEqual([e['text'] for e in records], ['案内%d', '次の行\r\n説明。'])
        self.assertEqual(records[0]['printf_tokens'], ['%d'])
        self.assertEqual(records[0]['following_byte'], '24')
        self.assertFalse(rejected)
        for key, text in strings.items():
            start, end = (int(v, 16) for v in key.split('='))
            self.assertEqual(bytes.fromhex(''.join(self.font.get_codes(text))), raw[start:end + 1])

    def test_migration_keeps_translations_and_internal_newline_offsets(self):
        data = executable('前文\r\n後文\n\x00'.encode('cp932'))
        _, extracted, _, _ = extract_strings(data, self.font)
        original = {'00140=00143': fixed_text('前文'.encode('cp932'), self.font),
                    '00146=00149': fixed_text('後文'.encode('cp932'), self.font)}
        translated = {'00140=00143': '앞글', '00146=00149': '뒷글'}
        jpn, kor = migrate_pair(original, translated, extracted, data, self.font)
        self.assertEqual(kor, {'00140=0014A': '앞글|␍|␂뒷글|␂'})
        self.assertEqual(bytes.fromhex(''.join(self.font.get_codes(jpn['00140=0014A']))), data[0x140:0x14B])

    def test_command_names_and_kana_table_are_not_translated(self):
        payload = HIRAGANA_TABLE + b'/d\x00MENU\x00SAVE\x00LOAD\x00PA\x00DP\x00NEAR\x00'
        _, strings, records, rejected = extract_strings(executable(payload), self.font)
        self.assertEqual([e['text'] for e in records], ['NEAR'])
        self.assertEqual(len(rejected), 1)

    def test_existing_translation_is_preserved_and_overlap_rejected(self):
        self.assertEqual(merge_existing({'00100=00103': '번역'}, {'00100=00103': '원문'}),
                         {'00100=00103': '번역'})
        with self.assertRaises(ValueError):
            merge_existing({'00100=00103': '기존'}, {'00102=00105': '신규'})
        with self.assertRaises(ValueError):
            merge_existing({'00100=00103': '다름'}, {'00100=00103': '원문'}, original=True)


if __name__ == '__main__':
    unittest.main()
