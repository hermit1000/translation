import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paths import DEFAULT_WORKSPACE, DATA_DIR
import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import apply_dialogue_dictionary as apply_tool
from make_dialogue_dictionary import build_dictionary, write_json

ROOT = DEFAULT_WORKSPACE


class DictionaryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='dictionary-test-', dir=ROOT)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def fixture(self):
        for name in ('jpn-pc98/CJ_CONF.DAG','jpn-pc98/CJ_CONF.GKL',
                     'script-pc98/CJ_CONF.DAG_info.json','script-pc98/CJ_CONF.DAG_lang.json'):
            target = self.root/name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/name, target)
        path = self.root/'script-pc98/CJ_CONF.DAG_lang.json'
        document = json.loads(path.read_text(encoding='utf-8'))
        row = next(row for row in document['entries'] if row['kind']=='menu')
        return path, row['original']

    def run_main(self, *extra):
        argv = ['apply_dialogue_dictionary.py','--workspace',str(self.root), *extra]
        with patch('sys.argv',argv), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return apply_tool.main()

    def test_group_both_sections_without_stripping_whitespace(self):
        path = self.root/'sample.DAG_lang.json'
        write_json(path, dict(format='crusher-joe-dag-lang-v2',
            paragraphs=[dict(id='A',original='same',translation='first')],
            entries=[dict(id='B',original='same',translation='second'),
                     dict(id='C',original=' same',translation='first')]))
        dictionary, count, translated = build_dictionary([path])
        self.assertEqual((count,translated),(3,3))
        self.assertEqual(dictionary['same']['translated'], ['first','second'])
        self.assertEqual(dictionary['same']['reference'], 2)
        self.assertEqual(len(dictionary),2)
        self.assertIn(':paragraphs:A',dictionary['same']['references'][0])

    def test_ignore_conflicts_empty_and_keep(self):
        path = self.root/'annoying.json'
        write_json(path, {'a':{'translated':['x','x','']},
                         'b':{'translated':['x','y']},
                         'c':{'translated':['@keep']},
                         'd':{'translated':['@keep','x']},
                         'e':{'translated':['',' ']}})
        self.assertEqual(apply_tool.load_candidates(path), {'a':'x'})

    def test_dry_run_does_not_write(self):
        path, original = self.fixture()
        before = path.read_bytes()
        write_json(self.root/'annoying.json',{original:{'translated':['사전시험']}})
        self.assertEqual(self.run_main('--dry-run'),0)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(list(self.root.glob('dialogue_dictionary_backup_*.zip')))

    def test_apply_preserves_structure_without_backup(self):
        path, original = self.fixture()
        before = json.loads(path.read_text(encoding='utf-8'))
        write_json(self.root/'annoying.json',{original:{'translated':['사전시험']}})
        self.assertEqual(self.run_main('--apply'),0)
        after = json.loads(path.read_text(encoding='utf-8'))
        for row in before['entries']:
            if row['original']==original:row['translation']='사전시험'
        self.assertEqual(before,after)
        self.assertFalse(list(self.root.glob('dialogue_dictionary_backup_*.zip')))
        self.assertFalse((self.root/'kor-pc98').exists())

    def test_reject_overflow_before_writing(self):
        path, original = self.fixture()
        before = path.read_bytes()
        write_json(self.root/'annoying.json',{original:{'translated':['가'*200]}})
        with self.assertRaises(SystemExit) as error:self.run_main('--apply')
        self.assertEqual(error.exception.code,2)
        self.assertEqual(path.read_bytes(),before)
        self.assertFalse(list(self.root.glob('dialogue_dictionary_backup_*.zip')))


if __name__=='__main__':unittest.main()
