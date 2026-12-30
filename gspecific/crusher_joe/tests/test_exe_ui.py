import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paths import DEFAULT_WORKSPACE, DATA_DIR
"""Integration checks for the actual game image, without writing game files."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from exe_ui import build_executable, load_mz, unpack, word

ROOT = DEFAULT_WORKSPACE


class ExeUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, r'C:\work_han\translation')
        from module.font_table import FontTable
        cls.font = FontTable(Path(r'C:\work_han\translation\font_table\font_table-kor-jin.json'))

    @staticmethod
    def encode(text):
        result = bytearray()
        for char in text:
            if char == '　':
                result.extend(b'\x81\x40')
            elif ord(char) < 128:
                result.append(ord(char))
            else:
                code = ExeUiTests.font.get_code(char)
                if code is None:
                    raise ValueError('Unmapped glyph')
                result.extend(bytes.fromhex(code))
        return bytes(result)

    def fixture(self, directory):
        root = Path(directory)
        for name in ('jpn-pc98/CJXSD.EXE',
                     'script-pc98/CJXSD.EXE.runtime_ui_lang.json',
                     'script-pc98/CJXSD.EXE.runtime_ui_info.json',
                     'reverse/crusher_joe/CJ0F94.runtime.bin',
                     'reverse/crusher_joe/CJ2757.runtime.bin'):
            destination = root/name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/name, destination)
        return root

    def test_rebuilt_executable_changes_only_declared_text_slots(self):
        result, report = build_executable(ROOT, self.encode)
        original, relocations, _ = unpack((ROOT/'jpn-pc98/CJXSD.EXE').read_bytes())
        changed = set()
        for edit in report['edits']:
            changed.update(range(edit['image_offset'], edit['image_offset']+edit['bytes']))
        output = result[word(result, 8)*16:]
        self.assertEqual(len(output), len(original))
        self.assertTrue(all(a == b for i, (a,b) in enumerate(zip(original, output)) if i not in changed))
        self.assertEqual(word(result, 6), len(relocations))
        self.assertEqual((word(result, 22), word(result, 20)), (0, 0x7885))
        self.assertEqual(len(report['edits']), 99)
        for base in (0x1000, 0x1234, 0x2000):
            loaded = load_mz(result, base)
            self.assertTrue(all(loaded[p:p+2] != output[p:p+2] for p in relocations))

    def test_unknown_original_is_rejected(self):
        original = bytearray((ROOT/'jpn-pc98/CJXSD.EXE').read_bytes())
        original[-1] ^= 1
        with self.assertRaisesRegex(ValueError, 'SHA256'):
            unpack(bytes(original))

    def test_oversized_translation_is_rejected_without_output(self):
        with tempfile.TemporaryDirectory(prefix='crusher-joe-ui-') as directory:
            root = self.fixture(directory)
            path = root/'script-pc98/CJXSD.EXE.runtime_ui_lang.json'
            lang = json.loads(path.read_text(encoding='utf-8'))
            lang['entries'][0]['translation'] = '가'*9
            path.write_text(json.dumps(lang, ensure_ascii=False), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'exceeds 16 bytes'):
                build_executable(root, self.encode)
            self.assertFalse((root/'kor-pc98').exists())

    def test_changed_reference_dump_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix='crusher-joe-ui-') as directory:
            root = self.fixture(directory)
            path = root/'reverse/crusher_joe/CJ2757.runtime.bin'
            data = bytearray(path.read_bytes())
            data[0] ^= 1
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'reference dump changed'):
                build_executable(root, self.encode)

    def test_changed_repeated_label_ordinal_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix='crusher-joe-ui-') as directory:
            root = self.fixture(directory)
            path = root/'script-pc98/CJXSD.EXE.runtime_ui_lang.json'
            lang = json.loads(path.read_text(encoding='utf-8'))
            row = next(row for row in lang['entries'] if row.get('match_index') == 0)
            row['match_index'] = 1
            path.write_text(json.dumps(lang, ensure_ascii=False), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Repeated UI string match changed'):
                build_executable(root, self.encode)


if __name__ == '__main__':
    unittest.main()
