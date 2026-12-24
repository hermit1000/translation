import contextlib
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import struct
import tempfile
import unittest

from module.font_table import FontTable
from gspecific.gatchaman.dialogue import ADDRESS_OPS, decode_jis, encode_jis, parse_script
from gspecific.gatchaman.lang_encoding import encode_sjis, encode_words, rebuild, sjis_to_jis
from gspecific.gatchaman.prepare_scripts import battle_documents, json_bytes, scenario_documents
from gspecific.gatchaman.write_scripts import CODE_ROOT, DEFAULT_FONT, write_workspace


SCENARIO = struct.pack('<9H', 0, 1, 6, 0x2422, 0, 0x3b, 0x2424, 0, 0x78)
NAME = struct.pack('<3H', 0, 0x20, 0) + encode_jis('あ') + struct.pack('<3H', 0, 0, 0x78)
BATTLE = 'の攻撃\r\n\r\nに\r\n'.encode('cp932') + b'\x1a'


@contextlib.contextmanager
def test_workspace():
    root = CODE_ROOT / '.tmp'
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix='gaccha-lang-') as directory:
        workspace = Path(directory).resolve()
        if not workspace.is_relative_to(root.resolve()):
            raise ValueError('Test cleanup target outside the intended workspace')
        yield workspace


def add_resource(workspace, name, raw):
    source = workspace / 'jpn-pc98' / name
    source.parent.mkdir(exist_ok=True)
    source.write_bytes(raw)
    info, lang = (battle_documents(Path(name), raw) if name == 'BTLMES.DAT'
                  else scenario_documents(name, raw))
    target = workspace / 'script-pc98'
    target.mkdir(exist_ok=True)
    (target / (name + '_info.json')).write_bytes(json_bytes(info))
    path = target / (name + '_lang.json')
    path.write_bytes(json_bytes(lang))
    return path


class GacchaLangTests(unittest.TestCase):
    def setUp(self):
        self.font = FontTable(DEFAULT_FONT)

    def test_known_korean_codes_and_real_engine_conversion(self):
        self.assertEqual(encode_sjis('한글', self.font), bytes.fromhex('9470897a'))
        self.assertEqual(encode_words('한글', self.font), bytes.fromhex('51475b31'))
        self.assertEqual(encode_words('가', self.font), bytes.fromhex('2130'))
        # Model MAIN.EXE 0x3CF7-0x3D0C byte arithmetic independently.
        for lead in list(range(0x81, 0xa0)) + list(range(0xe0, 0xf0)):
            for trail in list(range(0x40, 0x7f)) + list(range(0x80, 0xfd)):
                ah, al = lead * 2 & 255, (trail - 0x1f) & 255
                if not al & 0x80:
                    al = (al + 0xde + (al < 0x61)) & 255
                word = (((ah << 8) | al) + 0x1fa1) & 0x7f7f
                self.assertEqual(sjis_to_jis(bytes((lead, trail))), word.to_bytes(2, 'little'))

    def test_forward_branch_relocation_and_unedited_text(self):
        info, lang = scenario_documents('SC_001.DAT', SCENARIO)
        lang['entries'][0]['translation'] = '한글'
        output, report = rebuild('SC_001.DAT', SCENARIO, info, lang, self.font)
        expected = struct.pack('<3H', 0, 1, 7) + bytes.fromhex('51475b31') + struct.pack('<5H', 0, 0x3b, 0x2424, 0, 0x78)
        self.assertEqual(output, expected)
        self.assertEqual(report['translated'], 1)

    def test_all_address_opcodes_forward_and_backward(self):
        body = bytearray(encode_jis('あ'))
        pointers = []
        for opcode in sorted(ADDRESS_OPS):
            args = [0] if opcode in (1, 0x48, 0x49) else [12, 0]
            pointers.append(len(body) + 4 + 2 * (len(args) - 1))
            body.extend(struct.pack('<' + 'H' * (2 + len(args)), 0, opcode, *args))
        tail = len(body)
        body.extend(encode_jis('い') + struct.pack('<2H', 0, 0x78))
        for index, pointer in enumerate(pointers):
            struct.pack_into('<H', body, pointer, 0 if index % 2 else tail // 2)
        raw = bytes(body)
        info, lang = scenario_documents('SC_001.DAT', raw)
        lang['entries'][0]['translation'] = '가나다'
        output, _ = rebuild('SC_001.DAT', raw, info, lang, self.font)
        for index, pointer in enumerate(pointers):
            expected = 0 if index % 2 else (tail + 4) // 2
            self.assertEqual(struct.unpack_from('<H', output, pointer + 4)[0], expected)

    def test_unassigned_jis_font_cell_can_be_encoded(self):
        self.font.set_custom_char({'8540': '가'})
        with self.assertRaises(UnicodeError):
            decode_jis(bytes.fromhex('2129'))
        info, lang = scenario_documents('SC_001.DAT', SCENARIO)
        lang['entries'][0]['translation'] = '가'
        output, _ = rebuild('SC_001.DAT', SCENARIO, info, lang, self.font)
        self.assertEqual(output[6:8], bytes.fromhex('2129'))
        parse_script(output, decode_text=False)

    def test_name_limit_and_visible_width_warning(self):
        info, lang = scenario_documents('SC_001.DAT', NAME)
        lang['entries'][0]['translation'] = '가' * 15
        _, report = rebuild('SC_001.DAT', NAME, info, lang, self.font)
        self.assertEqual(len(report['warnings']), 1)
        lang['entries'][0]['translation'] = '가' * 16
        with self.assertRaisesRegex(ValueError, 'slot'):
            rebuild('SC_001.DAT', NAME, info, lang, self.font)

    def test_battle_keeps_empty_slots_and_eof(self):
        info, lang = battle_documents(Path('BTLMES.DAT'), BATTLE)
        lang['entries'][0]['translation'] = '한글'
        output, report = rebuild('BTLMES.DAT', BATTLE, info, lang, self.font)
        self.assertEqual(output, bytes.fromhex('9470897a') + b'\r\n\r\n' + 'に'.encode('cp932') + b'\r\n\x1a')
        self.assertEqual(report['line_slots'], 3)

    def test_kept_text_and_japanese_test_encoding(self):
        info, lang = scenario_documents('SC_001.DAT', SCENARIO)
        for entry in lang['entries']:
            entry['translation'] = '@keep'
        self.assertEqual(rebuild('SC_001.DAT', SCENARIO, info, lang, self.font)[0], SCENARIO)
        lang['entries'][0]['translation'] = 'あいう'
        output, _ = rebuild('SC_001.DAT', SCENARIO, info, lang, None)
        self.assertEqual(output[6:12], encode_jis('あいう'))

    def test_source_metadata_and_language_tampering_are_rejected(self):
        info, lang = scenario_documents('SC_001.DAT', SCENARIO)
        cases = []
        changed = deepcopy(info)
        changed['source_sha256'] = 'bad'
        cases.append((changed, lang))
        changed = deepcopy(info)
        changed['commands'][0]['args'][0] = 0
        cases.append((changed, lang))
        changed = deepcopy(lang)
        changed['entries'][0]['original'] = 'う'
        cases.append((info, changed))
        changed = deepcopy(lang)
        changed['entries'].reverse()
        cases.append((info, changed))
        changed = deepcopy(lang)
        changed['entries'].append(changed['entries'][0])
        cases.append((info, changed))
        for bad_info, bad_lang in cases:
            with self.subTest(bad_info=bad_info, bad_lang=bad_lang), self.assertRaises(ValueError):
                rebuild('SC_001.DAT', SCENARIO, bad_info, bad_lang, self.font)

    def test_controls_unknown_glyphs_and_file_overflow_are_rejected(self):
        info, lang = scenario_documents('SC_001.DAT', SCENARIO)
        for value in ('가\n나', '가\r나', '\t', '\x00', '\x1a', '🙂', '가' * 16000):
            lang['entries'][0]['translation'] = value
            with self.subTest(value=value[:8]), self.assertRaises((ValueError, UnicodeError)):
                rebuild('SC_001.DAT', SCENARIO, info, lang, self.font)

    def test_writer_check_only_and_saved_bytes(self):
        with test_workspace() as workspace, contextlib.redirect_stdout(StringIO()):
            path = add_resource(workspace, 'SC_001.DAT', SCENARIO)
            add_resource(workspace, 'BTLMES.DAT', BATTLE)
            doc = json.loads(path.read_text(encoding='utf-8'))
            doc['entries'][0]['translation'] = '한글'
            path.write_bytes(json_bytes(doc))
            runtime = workspace / 'kor-pc98-dosbox-x'
            runtime.mkdir()
            (runtime / 'MAIN.EXE').write_bytes(b'untouched EXE')
            check = write_workspace(workspace, check_only=True)
            self.assertEqual(check['written'], 0)
            self.assertFalse((workspace / 'kor-pc98').exists())
            report = write_workspace(workspace)
            self.assertEqual(report['written'], 2)
            self.assertEqual(report['runtime_copied'], 2)
            for name in ('SC_001.DAT', 'BTLMES.DAT'):
                self.assertEqual((workspace / 'kor-pc98' / name).read_bytes(), (runtime / name).read_bytes())
            self.assertEqual((workspace / 'jpn-pc98/SC_001.DAT').read_bytes(), SCENARIO)
            self.assertEqual((runtime / 'MAIN.EXE').read_bytes(), b'untouched EXE')

    def test_batch_failure_does_not_replace_any_game_file(self):
        with test_workspace() as workspace, contextlib.redirect_stdout(StringIO()):
            add_resource(workspace, 'SC_001.DAT', SCENARIO)
            path = add_resource(workspace, 'SC_002.DAT', NAME)
            doc = json.loads(path.read_text(encoding='utf-8'))
            doc['entries'][0]['translation'] = '가' * 16
            path.write_bytes(json_bytes(doc))
            output = workspace / 'kor-pc98'
            output.mkdir()
            (output / 'SC_001.DAT').write_bytes(b'existing output')
            with self.assertRaises(ValueError):
                write_workspace(workspace)
            self.assertEqual((output / 'SC_001.DAT').read_bytes(), b'existing output')
            self.assertFalse((output / 'SC_002.DAT').exists())

    def test_runtime_directory_created_by_default_and_sync_can_be_disabled(self):
        with test_workspace() as workspace, contextlib.redirect_stdout(StringIO()):
            add_resource(workspace, 'SC_001.DAT', SCENARIO)
            report = write_workspace(workspace, sync_runtime=False)
            self.assertEqual(report['runtime_copied'], 0)
            self.assertFalse((workspace / 'kor-pc98-dosbox-x').exists())
            report = write_workspace(workspace)
            self.assertEqual(report['runtime_copied'], 1)
            self.assertEqual((workspace / 'kor-pc98-dosbox-x/SC_001.DAT').read_bytes(), SCENARIO)


if __name__ == '__main__':
    unittest.main()
