import unittest
from unittest.mock import Mock

from gspecific.votoms.prepare_fixed_scripts import name_fields, translate_name


class VotomsFixedNameTests(unittest.TestCase):
    def test_family_prefix_and_model_name(self):
        self.assertEqual(translate_name('Ｄ：スコープドッグボディ'), 'D:스코프도그바디')
        self.assertEqual(translate_name('Ｆ：右パイルバンカー付きアーム'), 'F:우파일벙커암')

    def test_pilot_name_and_unused_slot_identifier(self):
        self.assertEqual(translate_name('カン・ユー'), '칸 유')
        self.assertEqual(translate_name('武器０６６'), '무기066')

    def test_unknown_name_token_is_an_error(self):
        with self.assertRaises(ValueError):
            translate_name('未知部品')

    def test_record_ranges_exclude_numeric_attributes(self):
        source = Mock()
        source.name = 'PARTS.DAT'
        source.read_bytes.return_value = bytes(48 * 256)
        fields = name_fields(source)
        self.assertEqual(fields[0], (0, 32))
        self.assertEqual(fields[1], (48, 32))
        self.assertEqual(fields[-1], (48 * 255, 32))
        source.read_bytes.return_value = bytes(48 * 256 - 1)
        with self.assertRaises(ValueError):
            name_fields(source)

    def test_preset_development_notes_are_outside_the_name_field(self):
        source = Mock()
        source.name = 'P01L1.P'
        source.suffix = '.P'
        source.read_bytes.return_value = bytes(856)
        self.assertEqual(name_fields(source), [(0, 20)])

    def test_name_grid_keeps_eof_outside_character_fields(self):
        source = Mock()
        source.name = 'NAME.TBL'
        source.read_bytes.return_value = bytes(204) + b'\x1a'
        fields = name_fields(source)
        self.assertEqual(len(fields), 102)
        self.assertEqual(fields[-1], (202, 2))
        source.read_bytes.return_value = bytes(205)
        with self.assertRaises(ValueError):
            name_fields(source)


if __name__ == '__main__':
    unittest.main()
