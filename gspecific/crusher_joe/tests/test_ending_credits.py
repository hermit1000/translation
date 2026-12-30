import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paths import DEFAULT_WORKSPACE, DATA_DIR
import json
from pathlib import Path
import unittest
from dialogue import documents,rebuild
from apply_dialogue_dictionary import make_encoder,CODE_ROOT

ROOT=DEFAULT_WORKSPACE


class EndingCreditsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.encoder=staticmethod(make_encoder(ROOT,CODE_ROOT/'font_table/font_table-kor-jin.json'))
        doc=json.loads((ROOT/'script-pc98/CJ_SC15C.DAG_lang.json').read_text(encoding='utf-8-sig'))
        cls.rows={row['id']:row for row in doc['entries']}
        cls.layout=json.loads((DATA_DIR/'credits_layout.json').read_text(encoding='utf-8'))

    def test_all_original_scripts_still_roundtrip(self):
        for source in (ROOT/'jpn-pc98').glob('*.DAG'):
            with self.subTest(file=source.name):
                dag,gkl=source.read_bytes(),source.with_suffix('.GKL').read_bytes()
                info,lang=documents(source.name,dag,gkl)
                self.assertEqual(rebuild(source.name,dag,gkl,info,lang),(dag,gkl))

    def test_new_visible_credit_lines_are_translated(self):
        for identifier in ('02B95','02F31','034BC','05123','064A4','06AA9','06AD3'):
            with self.subTest(id=identifier):
                self.assertNotIn(self.rows[identifier]['translation'],('','@keep'))

    def test_names_and_roles_have_consistent_columns(self):
        for identifier,layout in self.layout.items():
            row=self.rows[identifier]
            payload=self.encoder(row['translation'])
            with self.subTest(id=identifier):
                for column,name in zip((24,42),layout['names']):
                    encoded=self.encoder(name)
                    self.assertEqual(payload[column:column+len(encoded)],encoded)
                if layout.get('role'):
                    encoded=self.encoder(layout['role']+':')
                    self.assertEqual(payload[22-len(encoded):22],encoded)
                self.assertLessEqual(len(payload),row['limits']['max_columns'])

    def test_footer_fits_its_actual_320_pixel_window(self):
        for identifier in ('06AA9','06AD3'):
            self.assertEqual(len(self.encoder(self.rows[identifier]['translation'])),40)

    def test_no_untranslated_staff_rows_remain(self):
        for identifier,row in self.rows.items():
            if 0x2B60<=int(identifier,16)<=0x6AD3 and row['original'].strip('　 _'):
                self.assertNotIn(row['translation'],('','@keep'),identifier)


if __name__=='__main__':unittest.main()
