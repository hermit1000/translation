import unittest
from gspecific.gatchaman.battle_layout import layout_battle_text


class BattleLayoutTests(unittest.TestCase):
    def test_unquoted_fills_15_cells_and_skips_boundary_spaces(self):
        self.assertEqual(layout_battle_text('가'*15+'   나'),'가'*15+'나')

    def test_unquoted_preserves_middle_word_spaces(self):
        self.assertEqual(layout_battle_text('가 나 다'),'가 나 다')

    def test_quoted_continuation_has_exactly_one_space(self):
        result=layout_battle_text('「'+'가'*14+'   나'*0+'나'*20+'」')
        rows=[result[i:i+15] for i in range(0,len(result),15)]
        self.assertEqual(rows[0],'「'+'가'*14)
        self.assertTrue(all(row.startswith(' ') and not row.startswith('  ') for row in rows[1:]))
        self.assertEqual(result.replace(' ',''),'「'+'가'*14+'나'*20+'」')

    def test_quoted_existing_boundary_spaces_are_not_doubled(self):
        result=layout_battle_text('「'+'가'*14+'\u3000_   나」')
        self.assertEqual(result[15:],' 나」')

    def test_recalculates_later_boundaries_after_removing_spaces(self):
        result=layout_battle_text('가'*15+' '+'나'*15+'\u3000 '+'다')
        self.assertEqual(result,'가'*15+'나'*15+'다')

    def test_unquoted_first_prefix_is_preserved_for_composed_messages(self):
        self.assertEqual(layout_battle_text(' 의 피해'),' 의 피해')

    def test_blank_slot_and_short_text_preserved(self):
        self.assertEqual(layout_battle_text(' '),' ')
        self.assertEqual(layout_battle_text('「가」'),'「가」')


if __name__=='__main__':unittest.main()
