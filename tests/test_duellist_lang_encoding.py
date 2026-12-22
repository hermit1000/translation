"""Synthetic EXE tests; no game binary is distributed with these tests."""

import struct
import unittest

from gspecific.duellist.lang_encoding import GlyphEncoder, encode_entry, rebuild, valid_code
from gspecific.duellist.prepare_scripts import CODE_ROOT, DATA_BASE, POOLS, create_documents


def synthetic_exe():
    data = bytearray(0x18C7E)
    data[:2] = b"MZ"
    data[0x200:0x207] = bytes.fromhex("b83a098ed88ec0")
    for _, table_start, table_end, start, end in POOLS:
        first = b"AB\xf0CD\0"
        data[start:start + len(first)] = first
        second = start + len(first)
        data[second:end] = b"X" * (end - second - 1) + b"\0"
        for index, position in enumerate(range(table_start, table_end, 2)):
            struct.pack_into("<H", data, position, (start if index < 2 else second) - DATA_BASE)
    tables = (
        (0x14C79, [(0x14C85, 16), (0x14C98, 16), (0x14CAB, 16), (0x14CBE, 16)]),
        (0x14CCF, [(0x14CD9, 16), (0x14CEC, 16), (0x14CFF, 16)]),
        (0x14D10, [(0x14D24, 12), (0x14D33, 12), (0x14D42, 12), (0x14D51, 12),
                   (0x14D60, 12), (0x14D6F, 12), (0x14D7E, 12), (0x14D8D, 12)]),
        (0x14D9A, [(0x14DA8, 14), (0x14DB9, 13), (0x14DC9, 12),
                   (0x14DD8, 10), (0x14DF4, 12)]),
    )
    for table, fields in tables:
        struct.pack_into("<H", data, table, len(fields))
        for i, (start, size) in enumerate(fields):
            struct.pack_into("<H", data, table + 2 + 2 * i, start - 2 - DATA_BASE)
            data[start:start + size] = b"A" * size
    for start, size in ((0x14C70, 7), (0x14DE5, 12), (0x14E01, 24)):
        data[start:start + size] = b"A" * size
    data[0x14C77] = ord("0")  # Runtime credit digit outside the editable field.
    data[0x14E19] = ord("$")
    return bytes(data)


class DuellistEncodingTests(unittest.TestCase):
    def setUp(self):
        self.raw = synthetic_exe()
        self.info, self.lang, _ = create_documents(self.raw)
        self.font_path = CODE_ROOT / "font_table/font_table-kor-jin.json"

    def encode(self):
        font = GlyphEncoder(self.font_path, {}, self.lang["entries"], self.info["entries"])
        return rebuild(self.raw, self.info, self.lang, font)

    def test_untranslated_roundtrip(self):
        self.assertEqual(self.encode()[0], self.raw)

    def test_pool_budget_is_shared(self):
        self.lang["entries"][0]["translation"] = "A longer first line\nSecond line"
        self.lang["entries"][1]["translation"] = "Shorter second string"
        output, report = self.encode()
        first, second = self.info["entries"][:2]
        new_second = first["start"] + len(self.lang["entries"][0]["translation"]) + 1
        for position in first["pointer_offsets"]:
            self.assertEqual(struct.unpack_from("<H", output, position)[0], first["start"] - DATA_BASE)
        for position in second["pointer_offsets"]:
            self.assertEqual(struct.unpack_from("<H", output, position)[0], new_second - DATA_BASE)
        self.assertEqual(output[0x14C77], ord("0"))
        self.assertEqual(output[0x14E19], ord("$"))
        self.assertEqual(len(output), len(self.raw))
        self.assertTrue(report["non_text_bytes_unchanged"])

    def test_pool_overflow_rejected(self):
        self.lang["entries"][0]["translation"] = "A" * 2086
        with self.assertRaisesRegex(ValueError, "pool overflow"):
            self.encode()

    def test_fixed_fields_require_exact_bytes(self):
        entry = next(e for e in self.lang["entries"] if e["id"] == "fixed:14C70")
        for value in ("short", "too long!"):
            entry["translation"] = value
            with self.assertRaisesRegex(ValueError, "Fixed byte length differs"):
                self.encode()
        entry["translation"] = "TOKENS "
        self.assertEqual(self.encode()[0][0x14C70:0x14C77], b"TOKENS ")

    def test_modified_limits_rejected(self):
        self.lang["limits"]["dialogue"]["max_pool_bytes"] += 1
        with self.assertRaisesRegex(ValueError, "limits have changed"):
            self.encode()

    def test_unknown_placeholder_rejected(self):
        self.lang["entries"][0]["translation"] = "{0}"
        with self.assertRaisesRegex(ValueError, "placeholders differ"):
            self.encode()

    def test_full_line_followed_by_newline_counts_both_wraps(self):
        entry = dict(self.lang["entries"][0], translation="A" * 72 + "\nB",
                     limits=dict(max_halfwidth_columns=72, max_lines=2))
        encoder = GlyphEncoder(self.font_path, {}, [entry], self.info["entries"])
        with self.assertRaisesRegex(ValueError, "Too many display lines"):
            encode_entry(entry, self.info["entries"][0], encoder)

    def test_japanese_and_korean_glyph_collision_is_remapped_stably(self):
        entries = [{"translation": "辻켬"}]
        first = GlyphEncoder(self.font_path, {}, entries, self.info["entries"])
        japanese, korean = first.character("辻"), first.character("켬")
        self.assertNotEqual(japanese, korean)
        self.assertEqual(first.custom[japanese.hex().upper()], "辻")
        self.assertTrue(all(valid_code(code) for code in first.custom))
        second = GlyphEncoder(self.font_path, first.custom, entries, self.info["entries"])
        self.assertEqual(second.character("辻"), japanese)
        self.assertEqual(second.custom, first.custom)


if __name__ == "__main__":
    unittest.main()
