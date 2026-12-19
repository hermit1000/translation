import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from gspecific.votoms.dialogue import create_documents, restore_original
from gspecific.votoms.prepare_scripts import prepare


class VotomsExtractionTests(unittest.TestCase):
    def test_commands_choices_and_shift_jis_trail_bytes(self):
        raw = '[000]<［キリコ］>「ソ表・・・@MPN0ｶ。」a@MST,$話ｽ$,0;[032]@GO0;'.encode('cp932')
        info, lang = create_documents('TEST.DAT', raw)
        self.assertEqual([e['original'] for e in lang['entries']], ['<［キリコ］>「ソ表・・・{0}ｶ。」', '話ｽ'])
        self.assertEqual(info['entries'][0]['commands'], ['@MPN0'])
        self.assertEqual(lang['entries'][1]['kind'], 'choice')
        for entry, record in zip(lang['entries'], info['entries']):
            self.assertEqual(restore_original(entry, record), raw[record['start']:record['end']])

    def test_conditions_and_control_characters_stay_outside_text(self):
        raw = '[000](#0<1)?{一文。c二文。r@MNO#8年;}[016]三文。a'.encode('cp932')
        info, lang = create_documents('TEST.DAT', raw)
        self.assertEqual([e['original'] for e in lang['entries']], ['一文。', '二文。', '年', '三文。'])
        self.assertEqual(lang['entries'][-1]['label'], 16)

    def test_tx_padding_and_eof_stay_outside_text(self):
        raw = '説明文。\u3000\u3000\u3000（名称）\x1a'.encode('cp932')
        info, lang = create_documents('P000.TX', raw)
        self.assertEqual([e['original'] for e in lang['entries']], ['説明文。', '（名称）'])
        self.assertEqual(raw[info['entries'][-1]['end']:], b'\x1a')

    def test_reextract_preserves_translation_and_rejects_changed_source(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            source_root = workspace / 'jpn-pc98'
            source_root.mkdir()
            source = source_root / 'TEST.DAT'
            source.write_bytes('[000]台詞。a'.encode('cp932'))
            prepare(workspace)
            target = workspace / 'script-pc98/TEST.DAT_lang.json'
            document = json.loads(target.read_text(encoding='utf-8'))
            document['entries'][0]['translation'] = '번역문。'
            target.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
            expected = target.read_bytes()
            prepare(workspace)
            self.assertEqual(target.read_bytes(), expected)
            source.write_bytes('[000]変更。a'.encode('cp932'))
            with self.assertRaises(ValueError):
                prepare(workspace)
            self.assertEqual(target.read_bytes(), expected)


if __name__ == '__main__':
    unittest.main()
