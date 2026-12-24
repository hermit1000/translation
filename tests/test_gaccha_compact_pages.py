import contextlib
import json
from io import StringIO
import unittest
from gspecific.gatchaman.page_storage import compact,unpack,scenario_paths
from gspecific.gatchaman.lang_encoding import rebuild
from gspecific.gatchaman.make_dialogue_dictionary import build_dictionary
from gspecific.gatchaman.apply_dialogue_dictionary import apply_dictionary
from gspecific.gatchaman.prepare_scripts import json_bytes
from gspecific.gatchaman.write_scripts import read_resource,load_font,prepare_outputs
from test_gaccha_dictionary_pages import page_resource
from test_gaccha_lang_encoding import test_workspace


class CompactTests(unittest.TestCase):
    def migrate(self,workspace):
        path,page=page_resource(workspace)
        name,raw,info,lang=read_resource(workspace,path)
        old=json.loads(page.read_text(encoding='utf-8'));new=compact(raw,lang,old)
        before,_=rebuild(name,raw,info,lang,load_font(workspace),dialogue_pages=old)
        after,_=rebuild(name,raw,info,lang,load_font(workspace),dialogue_pages=new)
        self.assertEqual(before,after)
        self.assertNotIn('source_translations',json.dumps(new))
        self.assertNotIn('entry_ids',json.dumps(new))
        page.write_bytes(json_bytes(new));path.unlink()
        return page,raw

    def test_standalone_pages_are_buildable_without_lang(self):
        with test_workspace() as workspace:
            page,raw=self.migrate(workspace)
            self.assertEqual(scenario_paths(workspace),[page])
            result=prepare_outputs(workspace,load_font(workspace))
            self.assertEqual(len(result),1)

    def test_dictionary_edit_updates_single_translation_source(self):
        with test_workspace() as workspace,contextlib.redirect_stdout(StringIO()):
            page,_=self.migrate(workspace)
            dictionary,count,_=build_dictionary(scenario_paths(workspace))
            self.assertEqual(count,1)
            self.assertEqual(list(dictionary),['あい'])
            selected=workspace/'annoying.json'
            selected.write_bytes(json_bytes({'あい':{'translated':['데이터 0을 불러왔습니다.']}}))
            self.assertEqual(apply_dictionary(workspace)['entries'],1)
            self.assertEqual(json.loads(page.read_text(encoding='utf-8'))['blocks'][0]['translation'],'데이터 0을 불러왔습니다.')
            prepare_outputs(workspace,load_font(workspace))

    def test_missing_entry_and_modified_ids_rejected(self):
        with test_workspace() as workspace:
            page,raw=self.migrate(workspace)
            doc=json.loads(page.read_text(encoding='utf-8'))
            doc['blocks'][0]['id']='dialogue:FFFFFF'
            with self.assertRaises(ValueError):unpack(raw,doc)

    def test_source_hash_tamper_rejected(self):
        with test_workspace() as workspace:
            page,raw=self.migrate(workspace)
            doc=json.loads(page.read_text(encoding='utf-8'));doc['source_sha256']='bad'
            with self.assertRaises(ValueError):unpack(raw,doc)



    def test_original_display_includes_source_newlines(self):
        from gspecific.gatchaman.page_storage import with_originals
        with test_workspace() as workspace:
            page,raw=self.migrate(workspace)
            doc=json.loads(page.read_text(encoding='utf-8'))
            shown=with_originals(raw,doc)
            self.assertEqual(shown['blocks'][0]['original'],'あ\nい')
            self.assertEqual(shown['blocks'][0]['translation'],doc['blocks'][0]['translation'])
            self.assertIn('\\n',json.dumps(shown,ensure_ascii=False))
            self.assertEqual(unpack(raw,doc),unpack(raw,shown))

    def test_original_display_cannot_be_edited(self):
        from gspecific.gatchaman.page_storage import with_originals
        with test_workspace() as workspace:
            page,raw=self.migrate(workspace)
            doc=with_originals(raw,json.loads(page.read_text(encoding='utf-8')))
            doc['blocks'][0]['original']='あい'
            with self.assertRaisesRegex(ValueError,'original'):unpack(raw,doc)


if __name__=='__main__':unittest.main()
