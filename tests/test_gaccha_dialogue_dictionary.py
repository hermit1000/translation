import contextlib
from io import StringIO
import json
import unittest

from gspecific.gatchaman.apply_dialogue_dictionary import apply_dictionary, load_candidates
from gspecific.gatchaman.make_dialogue_dictionary import build_dictionary
from gspecific.gatchaman.prepare_scripts import json_bytes
from test_gaccha_lang_encoding import NAME, SCENARIO, add_resource, test_workspace


class GacchaDictionaryTests(unittest.TestCase):
    def test_exact_original_conflicts_references_and_keep(self):
        with test_workspace() as workspace:
            first = add_resource(workspace, 'SC_001.DAT', SCENARIO)
            second = add_resource(workspace, 'SC_002.DAT', SCENARIO)
            for path, value in ((first, '가'), (second, '나')):
                doc = json.loads(path.read_text(encoding='utf-8'))
                doc['entries'][0]['translation'] = value
                doc['entries'][1]['translation'] = '@keep'
                path.write_bytes(json_bytes(doc))
            dictionary, count, translated = build_dictionary([first, second])
            self.assertEqual((count, translated), (4, 2))
            self.assertEqual(dictionary['あ']['translated'], ['가', '나'])
            self.assertEqual(dictionary['あ']['count'], 2)
            self.assertEqual(dictionary['あ']['reference'], 2)
            self.assertEqual(len(dictionary['あ']['references']), 2)
            self.assertEqual(dictionary['い']['translated'], ['@keep'])

    def test_candidate_deduplication_and_ambiguous_skip(self):
        with test_workspace() as workspace:
            path = workspace / 'annoying.json'
            path.write_bytes(json_bytes({
                'あ': {'translated': ['', '가', '가']},
                'い': {'translated': ['가', '나']},
                'う': {'translated': ['@keep']},
                'え': {'translated': ['', ' ']},
            }))
            self.assertEqual(load_candidates(path), {'あ': '가', 'う': '@keep'})

    def test_dry_run_apply_and_original_files_preserved(self):
        with test_workspace() as workspace, contextlib.redirect_stdout(StringIO()):
            paths = [add_resource(workspace, name, SCENARIO) for name in ('SC_001.DAT', 'SC_002.DAT')]
            dictionary = workspace / 'dictionary.json'
            dictionary.write_bytes(json_bytes({'あ': {'translated': ['한글']}, 'い': {'translated': ['@keep']}}))
            before = [path.read_bytes() for path in paths]
            preview = apply_dictionary(workspace, dictionary, dry_run=True)
            self.assertEqual(preview['entries'], 4)
            self.assertEqual(before, [path.read_bytes() for path in paths])
            report = apply_dictionary(workspace, dictionary)
            self.assertEqual(report['entries'], 4)
            for path in paths:
                entries = json.loads(path.read_text(encoding='utf-8'))['entries']
                self.assertEqual([e['translation'] for e in entries], ['한글', '@keep'])
            self.assertFalse((workspace / 'kor-pc98').exists())
            self.assertEqual((workspace / 'jpn-pc98/SC_001.DAT').read_bytes(), SCENARIO)

    def test_entire_dictionary_batch_validates_before_any_json_write(self):
        with test_workspace() as workspace, contextlib.redirect_stdout(StringIO()):
            first = add_resource(workspace, 'SC_001.DAT', SCENARIO)
            second = add_resource(workspace, 'SC_002.DAT', NAME)
            dictionary = workspace / 'annoying.json'
            dictionary.write_bytes(json_bytes({'あ': {'translated': ['가' * 16]}}))
            before = [first.read_bytes(), second.read_bytes()]
            with self.assertRaisesRegex(ValueError, 'slot'):
                apply_dictionary(workspace, dictionary)
            self.assertEqual([first.read_bytes(), second.read_bytes()], before)


if __name__ == '__main__':
    unittest.main()
