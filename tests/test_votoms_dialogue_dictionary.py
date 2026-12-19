from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

from gspecific.votoms.apply_dialogue_dictionary import load_candidates, plan_updates, validate_updates
from gspecific.votoms.dialogue import create_documents
from gspecific.votoms.make_dialogue_dictionary import build_dictionary
from gspecific.votoms.prepare_exe_scripts import CODE_ROOT
from module.font_table import FontTable


class VotomsDictionaryTests(unittest.TestCase):
    def test_counts_references_and_distinct_translations(self):
        document = {'entries': [dict(id=str(i), original='原文', translation=t)
                                for i, t in enumerate(['번역', '번역', '', '@keep'])]}
        with patch('gspecific.votoms.make_dialogue_dictionary.load_language', return_value=document):
            dictionary, count, translated = build_dictionary([Path('A.DAT_lang.json')])
        self.assertEqual((count, translated), (4, 2))
        self.assertEqual(dictionary['原文']['translated'], ['번역', '', '@keep'])
        self.assertEqual(dictionary['原文']['reference'], 4)
        self.assertEqual(len(dictionary['原文']['references']), 4)

    def test_only_unique_nonempty_candidates_including_explicit_keep(self):
        path = MagicMock()
        path.read_text.return_value = json.dumps({
            'a': {'translated': ['', '번역', '번역']},
            'b': {'translated': ['하나', '둘']},
            'c': {'translated': ['@keep']},
            'd': {'translated': [' ', '']},
        })
        self.assertEqual(load_candidates(path), {'a': '번역', 'c': '@keep'})

    def test_overwrites_translation_without_changing_other_fields(self):
        _, document = create_documents('TEST.DAT', '[000]文章。a'.encode('cp932'))
        document['entries'][0]['translation'] = '이전'
        original = deepcopy(document)
        with patch('gspecific.votoms.apply_dialogue_dictionary.load_language', return_value=document):
            updates, count = plan_updates([Path('TEST.DAT_lang.json')], {'文章。': '새 번역'})
        self.assertEqual(count, 1)
        self.assertEqual(updates[0][1]['entries'][0]['translation'], '새 번역')
        document['entries'][0]['translation'] = '이전'
        self.assertEqual(document, original)

    def validate_fixture(self, raw, name, text):
        info, document = create_documents(name, raw)
        document['entries'][0]['translation'] = text
        path = MagicMock()
        path.name = name + '_lang.json'
        path.with_name.return_value.read_text.return_value = json.dumps(info)
        workspace = MagicMock()
        workspace.__truediv__.return_value.__truediv__.return_value.read_bytes.return_value = raw
        font = FontTable(CODE_ROOT / 'font_table/font_table-kor-jin.json')
        validate_updates(workspace, [(path, document, ['0'])], font)

    def test_rebuild_rejects_missing_placeholder(self):
        with self.assertRaisesRegex(ValueError, 'Placeholder mismatch'):
            self.validate_fixture('[000]文章@MPN0だ。a'.encode('cp932'), 'TEST.DAT', '번역')

    def test_rebuild_rejects_oversized_tx(self):
        with self.assertRaisesRegex(ValueError, '16x7'):
            self.validate_fixture(('説明。' + '\u3000' * 300 + '\x1a').encode('cp932'), 'TEST.TX', '가' * 113)

    def test_rebuild_accepts_valid_translation(self):
        self.validate_fixture('[000]文章。a'.encode('cp932'), 'TEST.DAT', '새 번역이다.')


if __name__ == '__main__':
    unittest.main()
