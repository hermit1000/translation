"""Integration checks for workspace11 Alpha and workspace1 Gaiden."""

from pathlib import Path
import json
import shutil
import tempfile
import unittest

from gspecific.duelist_gaiden.prepare_scripts import (
    CODE_ROOT, DEFAULT_WORKSPACE, prepare_workspace,
    write_json, resource_names, executable_layout,
)
from gspecific.duelist_gaiden.write_scripts import write_workspace
from gspecific.duelist_gaiden.acmp import decode, encode_literals
from gspecific.fq.fq3.unpack_main import unpack

FONT = CODE_ROOT / "font_table/font_table-kor-jin.json"
SOURCE_FONT = CODE_ROOT / "font_table/font_table-jpn.json"


def copy_inputs(workspace, target):
    source = workspace / "jpn-pc98"
    output = target / "jpn-pc98"
    output.mkdir(parents=True)
    for name in (*resource_names(source), executable_layout(source)[0]):
        shutil.copyfile(source / name, output / name)


class WriterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ws = Path(self.temp.name)
        copy_inputs(DEFAULT_WORKSPACE, self.ws)
        prepare_workspace(self.ws, SOURCE_FONT)

    def run_writer(self, **kwargs):
        return write_workspace(self.ws, FONT, SOURCE_FONT, sync_runtime=False, **kwargs)

    def edit(self, name, function):
        path = self.ws / "script-pc98" / name
        obj = json.loads(path.read_text(encoding="utf-8"))
        function(obj)
        write_json(path, obj)

    def test_alpha_untranslated_files_are_identical(self):
        report = self.run_writer()
        self.assertEqual(len(report["resources"]), 5)
        self.assertIn("DGA.EXE", report["resources"])
        self.assertFalse((self.ws / "kor-pc98/DG.EXE").exists())
        for name in report["resources"]:
            output_name = report["resources"][name].get("output_name", name)
            original = (self.ws / "jpn-pc98" / name).read_bytes()
            actual = (self.ws / "kor-pc98" / output_name).read_bytes()
            if name == "DGA.EXE":
                expected = bytearray(unpack(original)[0])
                expected[0x1A3E0:0x1A3EC] = b"readme_a.doc"
                self.assertEqual(bytes(expected), unpack(actual)[0])
            else:
                self.assertEqual(original, actual)

    def test_alpha_manual_uses_ascii_output_filename(self):
        report = self.run_writer()
        manual = resource_names(self.ws / "jpn-pc98")[-1]
        self.assertEqual(report["resources"][manual]["output_name"], "README_A.DOC")
        self.assertEqual((self.ws / "kor-pc98/README_A.DOC").read_bytes(),
                         (self.ws / "jpn-pc98" / manual).read_bytes())
        executable = unpack((self.ws / "kor-pc98/DGA.EXE").read_bytes())[0]
        self.assertEqual(executable[0x1A3E0:0x1A3ED], b"readme_a.doc\0")

    def test_manual_filename_json_controls_output(self):
        self.edit("DGA.EXE_kor.json", lambda x: x.update({"1A3E0=1A3EB": "manual_a.doc"}))
        self.run_writer()
        self.assertTrue((self.ws / "kor-pc98/MANUAL_A.DOC").exists())
        executable = unpack((self.ws / "kor-pc98/DGA.EXE").read_bytes())[0]
        self.assertEqual(executable[0x1A3E0:0x1A3ED], b"manual_a.doc\0")

    def test_alpha_has_200_dialogues_and_200_immutable_voices(self):
        info = json.loads((self.ws / "script-pc98/MSG.BIN_info.json").read_text(encoding="utf-8"))
        self.assertEqual(info["slot_count"], 400)
        self.assertEqual(sum(r["id"] is not None for r in info["entries"]), 200)
        self.assertEqual(sum(r["field"].endswith("_voice") for r in info["entries"]), 200)

    def test_translated_dialogue_preserves_all_voice_references(self):
        self.edit("MSG.BIN_lang.json", lambda x: x["entries"][0].update(translation="OK"))
        self.run_writer()
        source = decode((self.ws / "jpn-pc98/MSG.BIN").read_bytes()).split(b"\0")
        output = decode((self.ws / "kor-pc98/MSG.BIN").read_bytes()).split(b"\0")[:401]
        self.assertEqual(output[0], b"OK")
        self.assertEqual(len(source), len(output))
        for slot in range(400):
            if slot % 4 >= 2:
                self.assertEqual(source[slot], output[slot])

    def test_archive_repacking_and_runtime_sync(self):
        self.edit("DEMO.TXL_lang.json", lambda x: x["entries"][0].update(translation="Short\r\n"))
        (self.ws / "kor-pc98-dosbox-x").mkdir()
        report = write_workspace(self.ws, FONT, SOURCE_FONT)
        self.assertTrue(report["runtime_copied"])
        self.assertGreater(report["resources"]["DEMO.TXL"]["changed_bytes"], 0)
        for name in report["resources"]:
            output_name = report["resources"][name].get("output_name", name)
            self.assertEqual((self.ws / "kor-pc98" / output_name).read_bytes(),
                             (self.ws / "kor-pc98-dosbox-x" / output_name).read_bytes())

    def test_fixed_exe_translation_repacked_and_other_bytes_preserved(self):
        self.edit("DGA.EXE_kor.json", lambda x: x.update({next(iter(x)): "|R|E|S|U|M|E|!|!"}))
        self.run_writer()
        old = bytearray(unpack((self.ws / "jpn-pc98/DGA.EXE").read_bytes())[0])
        old[0x1A3E0:0x1A3EC] = b"readme_a.doc"
        new = unpack((self.ws / "kor-pc98/DGA.EXE").read_bytes())[0]
        start = 0x1A382
        self.assertEqual(new[start:start + 8], b"RESUME!!")
        self.assertEqual(old[:start], new[:start])
        self.assertEqual(old[start + 8:], new[start + 8:])

    def test_check_only_writes_no_binaries(self):
        self.run_writer(check_only=True)
        self.assertFalse((self.ws / "kor-pc98").exists())

    def test_changed_source_metadata_rejected(self):
        self.edit("MSG.BIN_info.json", lambda x: x.update(sha256="0" * 64))
        with self.assertRaises(ValueError):
            self.run_writer()
        self.assertFalse((self.ws / "kor-pc98").exists())

    def test_changed_voice_metadata_rejected(self):
        self.edit("MSG.BIN_info.json", lambda x: x["entries"][2].update(original_hex="00"))
        with self.assertRaises(ValueError):
            self.run_writer()

    def test_overflow_rejected(self):
        self.edit("MSG.BIN_lang.json", lambda x: x["entries"][0].update(translation="A" * 12000))
        with self.assertRaisesRegex(ValueError, "budget exceeded"):
            self.run_writer()

    def test_wrong_fixed_length_rejected(self):
        self.edit("DGA.EXE_kor.json", lambda x: x.update({next(iter(x)): "|X"}))
        with self.assertRaisesRegex(ValueError, "fixed length"):
            self.run_writer()

    def test_staff_delimiter_rejected(self):
        self.edit("STAFF.TXT_lang.json", lambda x: x["entries"][0].update(translation="bad.page"))
        with self.assertRaisesRegex(ValueError, "delimiter"):
            self.run_writer()

    def test_prepare_preserves_translations(self):
        self.edit("MSG.BIN_lang.json", lambda x: x["entries"][0].update(translation="OK"))
        path = self.ws / "script-pc98/MSG.BIN_lang.json"
        before = path.read_bytes()
        prepare_workspace(self.ws, SOURCE_FONT)
        self.assertEqual(before, path.read_bytes())

    def test_legacy_gaiden_roundtrip(self):
        legacy = self.ws / "legacy"
        copy_inputs(Path(r"C:\work_han\workspace1"), legacy)
        prepare_workspace(legacy, SOURCE_FONT)
        report = write_workspace(legacy, FONT, SOURCE_FONT, sync_runtime=False)
        self.assertEqual(report["resources"]["MSG.BIN"]["entries"], 98)
        self.assertEqual(report["resources"]["DG.EXE"]["entries"], 60)
        for name in report["resources"]:
            self.assertEqual((legacy / "jpn-pc98" / name).read_bytes(),
                             (legacy / "kor-pc98" / name).read_bytes())

    def test_acmp_flag_word_boundaries(self):
        for size in (0, 1, 12, 14, 15, 16, 17, 31, 256, 11000):
            data = bytes(i % 256 for i in range(size))
            self.assertEqual(decode(encode_literals(data)), data)


if __name__ == "__main__":
    unittest.main()
