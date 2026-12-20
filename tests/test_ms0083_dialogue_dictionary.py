"""Dictionary updates must validate the full batch before saving translations."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import shutil
import struct
import unittest
from unittest.mock import patch
from uuid import uuid4

from gspecific.ms0083.apply_dialogue_dictionary import apply_dictionary, load_candidates, plan_updates
from gspecific.ms0083.common import read_json, write_json
from gspecific.ms0083.dialogue import create_documents
from gspecific.ms0083.make_dialogue_dictionary import build_dictionary
from gspecific.ms0083 import write_scripts as writer


WORKSPACE = Path('C:/work_han/workspace1')
CODE = Path('C:/work_han/translation')
FONT = CODE / 'font_table/font_table-kor-jin.json'


def raw_tp(original='原文', count=1):
    payload = original.encode('cp932')
    record = b'\x1f' + bytes([len(payload) + 6]) + b'\x01\0\0' + payload + b'\0'
    data = bytearray(520)
    data[:4] = b'TAK\0'
    struct.pack_into('<HHH', data, 4, 521 + len(record) * count, 1, 520)
    return bytes(data) + record * count + b'\0'


class DictionaryTests(unittest.TestCase):
    def setUp(self):
        self.root = WORKSPACE / '.tmp' / ('ms0083-dictionary-tests-' + uuid4().hex)
        self.root.mkdir(parents=True)

    def tearDown(self):
        resolved = self.root.resolve()
        if not resolved.is_relative_to((WORKSPACE / '.tmp').resolve()):
            raise ValueError('Refusing cleanup outside test root')
        shutil.rmtree(resolved)

    def fixture(self, number=1, original='原文', count=1):
        name = f'TALK{number:03d}.TP'
        data = raw_tp(original, count)
        source = self.root / 'jpn-pc98/TALK' / name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(data)
        info, document = create_documents('TALK/' + name, data)
        path = self.root / 'script-pc98/TALK' / (name + '_lang.json')
        write_json(path.with_name(name + '_info.json'), info)
        write_json(path, document)
        return path, document

    def candidates(self, values):
        path = self.root / 'annoying.json'
        write_json(path, {source: dict(translated=translations) for source, translations in values.items()})
        return path

    def test_counts_references_and_distinct_candidates(self):
        path, document = self.fixture(count=4)
        for entry, value in zip(document['entries'], ('번역', '번역', '', '@keep')):
            entry['translation'] = value
        write_json(path, document)
        dictionary, count, translated = build_dictionary([path])
        self.assertEqual((count, translated), (4, 2))
        self.assertEqual(dictionary['原文']['translated'], ['번역', '', '@keep'])
        self.assertEqual(dictionary['原文']['count'], 3)
        self.assertEqual(dictionary['原文']['reference'], 4)
        self.assertEqual(len(set(dictionary['原文']['references'])), 4)

    def test_unique_nonempty_candidates_and_explicit_keep(self):
        path = self.candidates({'a': ['', '번역', '번역'], 'b': ['하나', '둘'],
                                'c': ['@keep'], 'd': ['', ' ']})
        self.assertEqual(load_candidates(path), {'a': '번역', 'c': '@keep'})

    def test_planning_keeps_original_and_metadata(self):
        path, document = self.fixture()
        snapshot = deepcopy(document)
        updates, count = plan_updates([path], {'原文': '새 번역'})
        self.assertEqual(count, 1)
        changed = updates[0][1]
        changed['entries'][0]['translation'] = ''
        self.assertEqual(changed, snapshot)
        self.assertEqual(read_json(path), snapshot)

    def test_dry_run_and_apply_with_real_tp_validation(self):
        path, document = self.fixture()
        dictionary = self.candidates({'原文': ['새 번역']})
        before = path.read_bytes()
        result = apply_dictionary(self.root, dictionary, dry_run=True, font_path=FONT)
        self.assertEqual(result['entries'], 1)
        self.assertEqual(path.read_bytes(), before)
        result = apply_dictionary(self.root, dictionary, font_path=FONT)
        self.assertEqual(result['entries'], 1)
        self.assertEqual(read_json(path)['entries'][0]['translation'], '새 번역')
        self.assertFalse((self.root / 'kor-pc98').exists())

    def test_failure_in_later_file_does_not_save_first_file(self):
        first, _ = self.fixture(1, '原文')
        second, _ = self.fixture(2, '別文')
        before = {path: path.read_bytes() for path in (first, second)}
        dictionary = self.candidates({'原文': ['새 번역'], '別文': ['가' * 125]})
        with self.assertRaisesRegex(ValueError, 'exceeds limit'):
            apply_dictionary(self.root, dictionary, font_path=FONT)
        self.assertTrue(all(path.read_bytes() == raw for path, raw in before.items()))

    def test_whole_file_overflow_is_rejected(self):
        path, _ = self.fixture(count=40)
        before = path.read_bytes()
        dictionary = self.candidates({'原文': ['가' * 120]})
        with self.assertRaisesRegex(ValueError, 'engine buffer'):
            apply_dictionary(self.root, dictionary, font_path=FONT)
        self.assertEqual(path.read_bytes(), before)

    def test_keep_preserves_original_bytes(self):
        path, _ = self.fixture()
        dictionary = self.candidates({'原文': ['@keep']})
        apply_dictionary(self.root, dictionary)
        self.assertEqual(read_json(path)['entries'][0]['translation'], '@keep')
        result = writer.write_scripts(self.root)
        self.assertEqual(result['translated'], 0)
        self.assertEqual((self.root / 'kor-pc98/TALK/TALK001.TP').read_bytes(), raw_tp())

    def test_no_argument_main_uses_workspace_default(self):
        self.fixture()
        with patch.object(writer, 'DEFAULT_WORKSPACE', self.root), patch('sys.argv', ['write_scripts.py']):
            with redirect_stdout(io.StringIO()):
                writer.main()
        self.assertEqual((self.root / 'kor-pc98/TALK/TALK001.TP').read_bytes(), raw_tp())


if __name__ == '__main__':
    unittest.main()
