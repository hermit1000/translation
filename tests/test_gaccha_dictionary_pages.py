import contextlib
from io import StringIO
import json
import struct
import unittest
from gspecific.gatchaman.apply_dialogue_dictionary import apply_dictionary
from gspecific.gatchaman.make_dialogue_dictionary import build_dictionary
from gspecific.gatchaman.dialogue import encode_jis
from gspecific.gatchaman.dialogue_pages import blocks_document
from gspecific.gatchaman.lang_encoding import rebuild
from gspecific.gatchaman.prepare_scripts import json_bytes
from gspecific.gatchaman.write_scripts import load_font, read_resource
from test_gaccha_lang_encoding import NAME, add_resource, test_workspace


RAW=encode_jis('あ')+struct.pack('<2H',0,0x3b)+encode_jis('い')+struct.pack('<2H',0,0x3a)


def page_resource(workspace,name='SC_001.DAT'):
    path=add_resource(workspace,name,RAW)
    lang=json.loads(path.read_text(encoding='utf-8'))
    for entry,value in zip(lang['entries'],['데이터 0을','불러왔습니다']):entry['translation']=value
    path.write_bytes(json_bytes(lang))
    page_path=path.with_name(name+'_pages.json')
    pages=blocks_document(name,RAW,lang['entries'])
    page_path.write_bytes(json_bytes(pages))
    return path,page_path


class PageDictionaryTests(unittest.TestCase):
    def test_default_only_reads_annoying_even_if_dictionary_is_invalid(self):
        with test_workspace() as workspace,contextlib.redirect_stdout(StringIO()):
            lang,page=page_resource(workspace)
            (workspace/'dictionary.json').write_text('invalid JSON: must not be read',encoding='utf-8')
            (workspace/'annoying.json').write_bytes(json_bytes({'あい':{'translated':['우선 적용.']}}))
            self.assertEqual(apply_dictionary(workspace)['entries'],1)
            self.assertEqual(json.loads(page.read_text(encoding='utf-8'))['blocks'][0]['translation'],'우선 적용.')

    def test_default_skips_ambiguous_annoying_without_dictionary_fallback(self):
        with test_workspace() as workspace,contextlib.redirect_stdout(StringIO()):
            lang,page=page_resource(workspace)
            (workspace/'dictionary.json').write_bytes(json_bytes({'あい':{'translated':['기본 수정.']},'無':{'translated':['가','나']}}))
            (workspace/'annoying.json').write_bytes(json_bytes({'あい':{'translated':['가','나']}}))
            before=page.read_bytes()
            self.assertEqual(apply_dictionary(workspace)['entries'],0)
            self.assertEqual(page.read_bytes(),before)

    def test_dictionary_uses_one_page_not_old_rows(self):
        with test_workspace() as workspace:
            lang,page=page_resource(workspace)
            dictionary,count,translated=build_dictionary([lang])
            self.assertEqual((count,translated),(1,1))
            self.assertEqual(list(dictionary),['あい'])
            self.assertEqual(dictionary['あい']['translated'],['데이터 0을 불러왔습니다'])
            self.assertIn('_pages.json:',dictionary['あい']['references'][0])

    def test_apply_changes_page_only_and_remains_encodable(self):
        with test_workspace() as workspace,contextlib.redirect_stdout(StringIO()):
            lang,page=page_resource(workspace);before=lang.read_bytes()
            dictionary=workspace/'dictionary.json'
            dictionary.write_bytes(json_bytes({'あい':{'translated':['데이터 0을 불러왔습니다.']},'あ':{'translated':['덮어쓰기 금지']}}))
            original_page=page.read_bytes()
            self.assertEqual(apply_dictionary(workspace,dictionary,dry_run=True)['entries'],1)
            self.assertEqual(page.read_bytes(),original_page)
            self.assertEqual(apply_dictionary(workspace,dictionary)['entries'],1)
            self.assertEqual(lang.read_bytes(),before)
            name,raw,info,doc=read_resource(workspace,lang)
            pages=json.loads(page.read_text(encoding='utf-8'))
            self.assertEqual(pages['blocks'][0]['translation'],'데이터 0을 불러왔습니다.')
            rebuild(name,raw,info,doc,load_font(workspace),dialogue_pages=pages)

    def test_invalid_combined_batch_leaves_pages_and_lang_untouched(self):
        with test_workspace() as workspace,contextlib.redirect_stdout(StringIO()):
            lang,page=page_resource(workspace)
            name_path=add_resource(workspace,'SC_002.DAT',NAME)
            files=[lang,page,name_path];before=[p.read_bytes() for p in files]
            dictionary=workspace/'dictionary.json'
            dictionary.write_bytes(json_bytes({'あい':{'translated':['수정.']},'あ':{'translated':['가'*16]}}))
            with self.assertRaises(ValueError):apply_dictionary(workspace,dictionary)
            self.assertEqual([p.read_bytes() for p in files],before)

    def test_stale_page_is_rejected(self):
        with test_workspace() as workspace:
            lang,page=page_resource(workspace)
            doc=json.loads(lang.read_text(encoding='utf-8'));doc['entries'][0]['translation']='변경'
            lang.write_bytes(json_bytes(doc))
            with self.assertRaisesRegex(ValueError,'stale'):build_dictionary([lang])

    def test_keep_page_preserves_original_bytes(self):
        with test_workspace() as workspace,contextlib.redirect_stdout(StringIO()):
            lang,page=page_resource(workspace)
            dictionary=workspace/'dictionary.json';dictionary.write_bytes(json_bytes({'あい':{'translated':['@keep']}}))
            apply_dictionary(workspace,dictionary)
            name,raw,info,doc=read_resource(workspace,lang)
            pages=json.loads(page.read_text(encoding='utf-8'))
            out,_=rebuild(name,raw,info,doc,load_font(workspace),dialogue_pages=pages)
            self.assertEqual(out,raw)


if __name__=='__main__':unittest.main()
