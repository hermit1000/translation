import re
import unittest

from gspecific.genmu2.text_layout import format_dialogue, validate_profile_names, width
from gspecific.genmu2.extract_dialogue import dialogue_matches


class LayoutTests(unittest.TestCase):
    def test_embedded_ascii_quotes_are_part_of_record(self):
        data = b'*\r\nC "speaker says "welcome " again\r\n  next line"\r\nS "second"\r\n'
        matches = list(dialogue_matches(data))
        self.assertEqual([m.group(1) for m in matches], [b'speaker says "welcome " again\r\n  next line', b'second'])
        self.assertEqual(matches[0].start(1), data.index(b'speaker'))

    def test_mixed_width(self):
        self.assertEqual(width("가 A"), 4)

    def test_chrint_indent_and_idempotence(self):
        source = "화자「" + "한글 words 여러 단어가 이어지는 대사예요. " * 5 + "끝.」"
        result = format_dialogue(source, "CHRINT.DEF")
        lines = result.split("\r\n")
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(width(line) <= 48 for line in lines))
        self.assertTrue(all(line.startswith(" " * 6) for line in lines[1:]))
        self.assertEqual(re.sub(r"\s", "", source), re.sub(r"\s", "", result))
        self.assertEqual(format_dialogue(result, "CHRINT.DEF"), result)

    def test_visual_spaces_and_boundaries(self):
        source = "「" + "한글과 ASCII 섞인 대사야. " * 8 + "끝.」"
        result = format_dialogue(source, "VISUAL.DEF")
        self.assertNotRegex(result, r"[\r\n]")
        column = 0
        for char in result:
            self.assertLessEqual(column + width(char), 68)
            column = (column + width(char)) % 68
        # Every continuation starts at the same two-column indentation.
        column = 0
        row_start = False
        spaces = 0
        for char in result:
            if row_start and char != " ":
                self.assertGreaterEqual(spaces, 2)
                row_start = False
            if row_start and char == " ":
                spaces += 1
            column = (column + width(char)) % 68
            if column == 0:
                row_start, spaces = True, 0
        self.assertEqual(re.sub(r"\s", "", source), re.sub(r"\s", "", result))
        self.assertEqual(format_dialogue(result, "VISUAL.DEF"), result)

    def test_long_word_requires_editorial_decision(self):
        with self.assertRaises(ValueError):
            format_dialogue("「" + "가" * 50 + "」", "CHRINT.DEF")

    def test_profile_name_limit(self):
        validate_profile_names({"entries": [{"id": "0", "original": "原文", "translation": "가" * 10}]})
        for text in ("가" * 11, "가\r\n나"):
            with self.assertRaises(ValueError):
                validate_profile_names({"entries": [{"id": "0", "original": "原文", "translation": text}]})


if __name__ == "__main__":
    unittest.main()
