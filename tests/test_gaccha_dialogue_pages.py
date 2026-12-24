import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0,r'C:\work_han\translation')
from gspecific.gatchaman.dialogue import encode_jis, parse_script
from gspecific.gatchaman.dialogue_pages import blocks_document, groups, rebuild_pages, wrap, merge_text
from gspecific.gatchaman.lang_encoding import encode_words


def command(op,*args):return struct.pack('<'+'H'*(2+len(args)),0,op,*args)


class LayoutTests(unittest.TestCase):
    def entries(self,raw,values):
        records=parse_script(raw)
        return [dict(id=r.id,kind=r.kind,translation=v) for r,v in zip([r for r in records if r.text is not None],values)]

    def rebuild(self,raw,values,text=None):
        entries=self.entries(raw,values)
        doc=blocks_document('SC_001.DAT',raw,entries)
        if text is not None:doc['blocks'][0]['translation']=text
        return rebuild_pages(raw,entries,doc,lambda t:encode_words(t,None))

    def test_short_rows_merge(self):
        raw=encode_jis('あ')+command(0x3b)+encode_jis('い')+command(0x3a)
        output,report=self.rebuild(raw,['あ','い'])
        self.assertNotIn(0x3b,[r.opcode for r in parse_script(output)])
        self.assertEqual(report['dialogue_layout'][0]['lines'],['あ い'])

    def test_full_row_uses_automatic_wrap(self):
        raw=encode_jis('あ')+command(0x3a)
        output,_=self.rebuild(raw,['あ'],'あ'*18+'\nい')
        self.assertEqual([r.opcode for r in parse_script(output)],[None,0x3a])

    def test_quoted_continuations_and_width(self):
        lines=wrap('「'+'あ'*30+' '+'い'*20+'」')
        self.assertTrue(all(len(line)<=18 for line in lines))
        self.assertTrue(all(line.startswith(' ') for line in lines[1:]))
        self.assertEqual(''.join(line.strip() for line in lines),'「'+'あ'*30+'い'*20+'」')

    def test_manual_newline(self):
        self.assertEqual(wrap('あ\nい'),['あ','い'])

    def test_preserve_non_layout_commands(self):
        raw=encode_jis('あ')+command(0x3b)+encode_jis('い')+command(0x3a)+command(0x44,40)+command(0x21,2)+encode_jis('う')+command(0x38)
        out,_=self.rebuild(raw,['あ','い','う'])
        before=[(r.opcode,r.args) for r in parse_script(raw) if r.opcode not in (None,0x3b)]
        after=[(r.opcode,r.args) for r in parse_script(out) if r.opcode not in (None,0x3b)]
        self.assertEqual(before,after)

    def test_relocated_branch_after_removed_break(self):
        body=encode_jis('あ')+command(0x3b)+encode_jis('い')
        tail=6+len(body)
        raw=command(1,tail//2)+body+command(0x78)
        out,_=self.rebuild(raw,['あ','い'])
        records=parse_script(out)
        self.assertEqual(records[0].args[-1]*2,records[-1].start)
        self.assertLess(len(out),len(raw))

    def test_branch_to_internal_line_not_removed(self):
        raw=command(1,6)+encode_jis('あ')+command(0x3b)+encode_jis('い')+command(0x78)
        out,_=self.rebuild(raw,['あ','い'])
        records=parse_script(out)
        target=records[0].args[-1]*2
        self.assertEqual(next(r for r in records if r.start==target).text,'い')

    def test_stale_source_rejected(self):
        raw=encode_jis('あ')+command(0x78);entries=self.entries(raw,['あ'])
        doc=blocks_document('SC_001.DAT',raw,entries)
        entries[0]['translation']='い'
        with self.assertRaisesRegex(ValueError,'stale'):
            rebuild_pages(raw,entries,doc,lambda t:encode_words(t,None))

    def test_page_after_four_short_manual_lines(self):
        raw=encode_jis('あ')+command(0x3a)
        out,_=self.rebuild(raw,['あ'],'あ\nい\nう\nえ\nお')
        ops=[r.opcode for r in parse_script(out) if r.opcode is not None]
        self.assertEqual(ops,[0x3b,0x3b,0x3b,0x38,0x3a])

    def test_no_extra_page_after_automatic_page(self):
        raw=encode_jis('あ')+command(0x3a)
        out,_=self.rebuild(raw,['あ'],'\n'.join(['あ'*18]*4+['い']))
        self.assertNotIn(0x38,[r.opcode for r in parse_script(out)])

    def test_punctuation_spacing(self):
        self.assertEqual(merge_text(['「또 나타났군.','저게 바로','거북 로봇이다.」']),'「또 나타났군.저게 바로 거북 로봇이다.」')



    def test_closing_quote_only_indents_first_and_following_rows(self):
        lines=wrap('당장 그 여자를 납치하도록 부하들을 보내겠습니다.」')
        self.assertTrue(all(line.startswith(' ') and not line.startswith('  ') for line in lines))
        self.assertTrue(all(len(line)<=18 for line in lines))
        self.assertEqual(''.join(line.strip().replace(' ','') for line in lines),'당장그여자를납치하도록부하들을보내겠습니다.」')

    def test_open_quote_does_not_indent_first_row(self):
        self.assertFalse(wrap('「죄송합니다.총재 X 님.')[0].startswith(' '))

    def test_plain_text_stays_unindented(self):
        self.assertTrue(all(not line.startswith(' ') for line in wrap('가나다라 '*12)))



    def test_closed_quote_does_not_indent_following_narration(self):
        for opening, closing in [('「','」'),('『','』')]:
            lines=wrap(opening+'자,자! 어서 가라!'+closing+'\n(이 몸이 총재 Z라니! 드디어 운이 트이는구나!)')
            self.assertTrue(all(not line.startswith(' ') for line in lines))
            self.assertTrue(all(len(line)<=18 for line in lines))

    def test_quote_scope_changes_across_manual_lines(self):
        self.assertEqual(wrap('『첫 줄\n다음 줄』\n서술문'),['『첫 줄',' 다음 줄』','서술문'])

    def test_continuation_then_narration(self):
        self.assertEqual(wrap('연속 대사』\n서술문'),[' 연속 대사』','서술문'])


if __name__=='__main__':unittest.main()
