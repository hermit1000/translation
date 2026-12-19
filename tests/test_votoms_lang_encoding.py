from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import warnings

from module.font_table import FontTable
from gspecific.votoms.dialogue import create_documents
from gspecific.votoms.lang_encoding import encode_character, indent_dialogue, rebuild, TX_VISIBLE_BYTES
from gspecific.votoms.prepare_exe_scripts import CODE_ROOT
from gspecific.votoms.write_scripts import write_workspace


class VotomsLangEncodingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.font = FontTable(CODE_ROOT / 'font_table/font_table-kor-jin.json')

    def test_variable_dat_keeps_commands_labels_and_ascii_speaker_modes(self):
        raw = '[000]<［キリコ］>「ソ表@MPN0だ。」a[016]@GO0;'.encode('cp932')
        info, lang = create_documents('TEST.DAT', raw)
        lang['entries'][0]['translation'] = '<［키리코］>「아주 긴 번역{0}이다.」'
        output, report = rebuild(raw, info, lang, self.font)
        self.assertTrue(output.startswith(b'[000]<'))
        self.assertIn(b'>', output)
        self.assertIn(b'@MPN0', output)
        self.assertTrue(output.endswith(b'a[016]@GO0;'))
        self.assertNotEqual(len(output), len(raw))
        self.assertEqual(report['translated'], 1)

    def test_keep_and_untranslated_are_exact_source_copies(self):
        raw = '[000]文章。a'.encode('cp932')
        info, lang = create_documents('TEST.DAT', raw)
        self.assertEqual(rebuild(raw, info, lang, self.font)[0], raw)
        lang['entries'][0]['translation'] = '@keep'
        self.assertEqual(rebuild(raw, info, lang, self.font)[0], raw)

    def test_placeholder_original_and_choice_limit_rejections(self):
        raw = '[000]文章@MPN0だ。a@MST,$選択$,0;'.encode('cp932')
        info, lang = create_documents('TEST.DAT', raw)
        bad = deepcopy(lang)
        bad['entries'][0]['translation'] = '이름이 빠졌다.'
        with self.assertRaises(ValueError):
            rebuild(raw, info, bad, self.font)
        bad = deepcopy(lang)
        bad['entries'][0]['original'] = '変造'
        with self.assertRaises(ValueError):
            rebuild(raw, info, bad, self.font)
        bad = deepcopy(lang)
        bad['entries'][1]['translation'] = '가' * 17
        with self.assertRaises(ValueError):
            rebuild(raw, info, bad, self.font)

    def test_tx_reflows_body_preserves_read_buffer_and_translates_tail(self):
        raw = ('説明。' + '\u3000' * 29 + '第二段落。' + '\u3000' * 283 + '（名称）\x1a').encode('cp932')
        info, lang = create_documents('P000.TX', raw)
        self.assertEqual(rebuild(raw, info, lang, self.font)[0], raw)
        for entry, text in zip(lang['entries'], ['설명이다.', '두 번째 문단.', '(긴 이름이다)']):
            entry['translation'] = text
        output, report = rebuild(raw, info, lang, self.font)
        self.assertEqual(output[TX_VISIBLE_BYTES:512], raw[TX_VISIBLE_BYTES:512])
        self.assertEqual(output[-1:], b'\x1a')
        self.assertEqual(report['rows'], 7)
        lang['entries'][0]['translation'] = '가' * 113
        with self.assertRaises(ValueError):
            rebuild(raw, info, lang, self.font)

    def test_fullwidth_aliases_spaces_and_unknown_glyph(self):
        self.assertEqual(encode_character('Ａ', self.font), encode_character('A', self.font))
        self.assertEqual(encode_character(' ', self.font), encode_character('\u3000', self.font))
        with self.assertRaises(ValueError):
            encode_character('😀', self.font)

    def test_dialogue_indents_only_quotes_and_skips_variables(self):
        quote = '「' + '가' * 60 + '」'
        result = indent_dialogue(quote)
        self.assertEqual(result[23], ' ')
        self.assertEqual(result[46], ' ')
        prefix, suffix = '<［고토］>', '나' * 30
        self.assertEqual(indent_dialogue(prefix + quote + suffix), prefix + result + suffix)
        self.assertEqual(indent_dialogue(quote + '{0}'), quote + '{0}')
        existing = '「' + '가' * 22 + ' 나」'
        self.assertEqual(indent_dialogue(existing), existing)

    def test_tx_boundary_spaces_and_punctuation_warning_ids(self):
        raw = ('説明。' + '\u3000' * 300 + '\x1a').encode('cp932')
        for name in ('P000.TX', 'W001.TX'):
            info, lang = create_documents(name, raw)
            for cells in (16, 32, 48):
                lang['entries'][0]['translation'] = '가' * cells + '  나'
                output, _ = rebuild(raw, info, lang, self.font)
                self.assertEqual(output[cells * 2:cells * 2 + 2], encode_character('나', self.font))
                for punctuation in ('.', ','):
                    lang['entries'][0]['translation'] = '가' * cells + punctuation
                    with warnings.catch_warnings(record=True) as found:
                        warnings.simplefilter('always')
                        rebuild(raw, info, lang, self.font)
                    self.assertTrue(any(lang['entries'][0]['id'] in str(w.message)
                                        and f'cell {cells + 1}' in str(w.message) for w in found))

    def test_batch_failure_does_not_replace_existing_game_files(self):
        # Keep test files inside the writable repository rather than system TEMP.
        with TemporaryDirectory(prefix='votoms-test-', dir=Path(__file__).resolve().parent) as directory:
            workspace = Path(directory)
            for folder in ['jpn-pc98', 'script-pc98', 'kor-pc98']:
                (workspace / folder).mkdir()
            (workspace / 'script-pc98/custom_char.json').write_text('{}', encoding='utf-8')
            for name, translation in [('A.DAT', '정상'), ('B.DAT', '😀')]:
                raw = '[000]文章。a'.encode('cp932')
                info, lang = create_documents(name, raw)
                lang['entries'][0]['translation'] = translation
                (workspace / 'jpn-pc98' / name).write_bytes(raw)
                for suffix, value in [('info', info), ('lang', lang)]:
                    (workspace / 'script-pc98' / f'{name}_{suffix}.json').write_text(json.dumps(value), encoding='utf-8')
            target = workspace / 'kor-pc98/A.DAT'
            target.write_bytes(b'existing output')
            with self.assertRaises(ValueError):
                write_workspace(workspace, CODE_ROOT / 'font_table/font_table-kor-jin.json')
            self.assertEqual(target.read_bytes(), b'existing output')
            self.assertFalse((workspace / 'kor-pc98/B.DAT').exists())


if __name__ == '__main__':
    unittest.main()
