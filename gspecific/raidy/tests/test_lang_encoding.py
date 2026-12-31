"""Run from a Raidy workspace; no copyrighted fixture data is embedded here."""

from copy import deepcopy
from pathlib import Path
import unittest

from gspecific.raidy.lang_encoding import caption_text, validate_documents
from gspecific.raidy.scripts import archive_members, decode_member
from gspecific.raidy.verify_scripts import verify_original_label_resolver
from gspecific.raidy.write_scripts import build_edition, CODE_ROOT


class CaptionControlTests(unittest.TestCase):
    def test_wrapped_indent_preserves_existing_spaces(self):
        from gspecific.raidy.lang_encoding import indent_text_fragment
        self.assertEqual(indent_text_fragment("abcdEF", 0, 4, False), ("abcd EF", 3, False))
        self.assertEqual(indent_text_fragment("abcd EF", 0, 4, False), ("abcd EF", 3, False))
        self.assertEqual(indent_text_fragment(" EF", 0, 4, True), (" EF", 3, False))
        self.assertEqual(indent_text_fragment("EF", 0, 4, True), (" EF", 3, False))
        self.assertEqual(indent_text_fragment("AB\nEF", 0, 25, False), ("AB\n EF", 3, False))
        self.assertEqual(indent_text_fragment("AB\n EF", 0, 25, False), ("AB\n EF", 3, False))

    def test_narration_trims_only_line_start_spaces(self):
        from gspecific.raidy.lang_encoding import indent_text_fragment
        self.assertEqual(indent_text_fragment(" AB C\n  DE", 0, 30, True, indent=False),
                         ("AB C\nDE", 2, False))
        self.assertEqual(indent_text_fragment("abcd  EF", 0, 4, True, indent=False),
                         ("abcdEF", 2, False))
        self.assertEqual(indent_text_fragment("\u3000 EF", 0, 30, True, indent=False),
                         ("EF", 2, False))

    def test_input_waits_are_removed_without_touching_text_or_control_arguments(self):
        body = bytes.fromhex("70030400ff02030400020901020300")
        preview, strings = caption_text(body)
        self.assertEqual(preview, bytes.fromhex("70030400ff020304000901020300"))
        self.assertEqual(strings, [bytes.fromhex("020304")])

    def test_two_text_pages_do_not_erase_the_first_caption(self):
        preview, _ = caption_text(bytes.fromhex("7003ff010002007003ff03000200"))
        self.assertEqual(preview, bytes.fromhex("7003ff0100007006ff030000"))


class WorkspaceEncodingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = Path.cwd()
        if not (cls.workspace / "jpn-pc98-cd/ZVA21.EXE").is_file():
            raise unittest.SkipTest("Run from the workspace containing original Raidy files")
        font = CODE_ROOT / "font_table/font_table-kor-jin.json"
        cls.builds = [build_edition(cls.workspace, edition, font) for edition in ("hd", "cd")]

    def test_ending_title_is_centered_in_both_editions(self):
        for build in self.builds:
            entry = next(e for e in build["normalized"]["entries"] if e["id"] == "TF06.ZSD:00108")
            label = next(e for e in build["report"]["centered_title_menu"] if e["id"] == entry["id"])
            self.assertEqual(label["width"], len(entry["translation"]) * 16)
            self.assertEqual(label["x"] * 2 + label["width"], 640)
            member = next(m for m in archive_members(build["output"]) if m["name"] == "TF06.ZSD")
            data, _ = decode_member(build["output"][member["start"]:member["end"]])
            prefix = b"\x71" + label["x"].to_bytes(2, "big") + bytes.fromhex("00b4010fff")
            self.assertEqual(data.count(prefix), 1)

    def test_all_translations_and_cd_captions_are_encoded(self):
        for build in self.builds:
            report = build["report"]
            expected = sum(e["translation"] not in ("", "@keep") for e in build["layout_lang"]["entries"])
            self.assertEqual(report["translated"], expected)
            self.assertEqual(report["translated"] + report["kept"], report["entries"])
            self.assertTrue(report["source_roundtrip"])
            self.assertEqual(report["voice_caption_branches"], 1251 if build["edition"] == "cd" else 0)
            self.assertEqual(build["source"].read_bytes(), build["original"])
            self.assertLess(max(m["encoded_bytes"] for m in report["members"]), 65536)

    def test_explicit_newline_encodes_control_and_indented_caption(self):
        from gspecific.raidy.lang_encoding import GlyphEncoder, normalize_dialogue_indent, rebuild
        from gspecific.raidy.write_scripts import load_json
        from gspecific.raidy.scripts import ScriptReader
        for build in self.builds:
            info = load_json(self.workspace / f"script-pc98{build['suffix']}" / f"{build['name']}_info.json")
            lang = deepcopy(build["normalized"])
            key = "START.ZSD:00020" if build["edition"] == "cd" else "START.ZSD:00023"
            entry = next(e for e in lang["entries"] if e["id"] == key)
            entry["translation"] = "「첫째\n둘째」"
            layout, _ = normalize_dialogue_indent(lang, info, build["original"], build["executable_original"])
            entry = next(e for e in layout["entries"] if e["id"] == key)
            self.assertEqual(entry["translation"], "「첫째\n 둘째」")
            encoder = GlyphEncoder(CODE_ROOT / "font_table/font_table-kor-jin.json")
            expected = encoder.encode("「첫째") + b"\0\x06\xff" + encoder.encode(" 둘째」")
            self.assertEqual(encoder.encode_text(entry["translation"]), expected)
            output, report = rebuild(build["original"], build["executable_original"], info, layout, encoder)
            member = next(m for m in archive_members(output) if m["name"] == "START.ZSD")
            decoded, _ = decode_member(output[member["start"]:member["end"]])
            self.assertIn(expected + b"\0", decoded)
            self.assertFalse(ScriptReader(build["executable_original"], build["edition"]).scan(decoded)[1]["labels_inside_instructions"])
            self.assertGreater(verify_original_label_resolver(build["executable_original"], decoded, build["edition"]), 0)
            if build["edition"] == "cd":
                plan = next(p for p in report["voice_caption_plans"] if p["member"] == "START.ZSD" and p["voice"] == "A004")
                caption = decoded[plan["new_start"]:]
                self.assertTrue(caption.startswith(b"\x72\x01\x70\x03\x04\x00\xff" + expected))
            with self.assertRaises(ValueError):
                encoder.encode_speaker("이름\n이름")
            with self.assertRaises(ValueError):
                encoder.encode_text("문장\t문장")

    def test_fragment_spacing_is_explicit_and_idempotent(self):
        from gspecific.raidy.lang_encoding import normalize_fragment_spacing
        from gspecific.raidy.write_scripts import load_json
        for build in self.builds:
            info = load_json(self.workspace / f"script-pc98{build['suffix']}" / f"{build['name']}_info.json")
            lang = deepcopy(build["normalized"])
            entries = {e["id"]: e for e in lang["entries"]}
            # These two strings are separated by an input wait but no newline.
            entries["TF01.ZSD:00061"]["translation"] = "\u300c\uc5c7\uff1f"
            normalized, changes = normalize_fragment_spacing(lang, info, build["original"])
            after = {e["id"]: e for e in normalized["entries"]}
            self.assertEqual(after["TF01.ZSD:00061"]["translation"], "\u300c\uc5c7\uff1f ")
            self.assertTrue(any(c["id"] == "TF01.ZSD:00061" for c in changes))
            # Explicit newline after this fragment must not gain a space.
            self.assertEqual(after["TF01.ZSD:00074"], entries["TF01.ZSD:00074"])
            again, changes = normalize_fragment_spacing(normalized, info, build["original"])
            self.assertEqual(again, normalized)
            self.assertEqual(changes, [])

    def test_narration_wrap_removes_space_without_editing_translation(self):
        from gspecific.raidy.lang_encoding import normalize_dialogue_indent
        from gspecific.raidy.write_scripts import load_json
        for build in self.builds:
            lang = deepcopy(build["normalized"])
            logical = {e["id"]: e for e in lang["entries"]}
            key = "TF01.ZSD:00113"
            text = "가" * 30 + "  나\n  다"
            logical[key]["translation"] = text
            info = load_json(self.workspace / f"script-pc98{build['suffix']}" / f"{build['name']}_info.json")
            result, _ = normalize_dialogue_indent(lang, info, build["original"], build["executable_original"])
            layout = {e["id"]: e for e in result["entries"]}
            expected = "가" * 30 + "나\n다"
            self.assertEqual(layout[key]["translation"], expected)
            self.assertEqual(logical[key]["translation"], text)

    def test_dialogue_indent_is_layout_only_and_skips_item_windows(self):
        from gspecific.raidy.lang_encoding import normalize_dialogue_indent
        from gspecific.raidy.write_scripts import load_json
        for build in self.builds:
            info = load_json(self.workspace / f"script-pc98{build['suffix']}" / f"{build['name']}_info.json")
            logical = {e["id"]: e for e in build["normalized"]["entries"]}
            layout = {e["id"]: e for e in build["layout_lang"]["entries"]}
            # Opening dialogue calls the wide-frame preset after a narrow menu.
            opening = (20, 21) if build["edition"] == "cd" else (23, 24)
            for number in opening:
                key = f"START.ZSD:{number:05d}"
                self.assertEqual(layout[key], logical[key])
            self.assertTrue(layout["TF01.ZSD:00063"]["translation"].startswith(" "))
            self.assertEqual(layout["TF01.ZSD:00339"], logical["TF01.ZSD:00339"])
            for entry in build["report"]["dialogue_indent_encoding_edits"]:
                self.assertEqual(logical[entry["id"]]["translation"], entry["before"])
                self.assertIn(entry["window_cells"], (20, 30))
            again, changes = normalize_dialogue_indent(build["layout_lang"], info, build["original"], build["executable_original"])
            self.assertEqual(again, build["layout_lang"])
            self.assertEqual(changes, [])

    def test_original_x86_resolves_all_rebuilt_labels(self):
        for build in self.builds:
            suffix = build["suffix"]
            executable = (self.workspace / f"jpn-pc98{suffix}" /
                          ("ZVA21.EXE" if suffix else "ZVA.EXE")).read_bytes()
            for member in archive_members(build["output"]):
                decoded, envelope = decode_member(build["output"][member["start"]:member["end"]])
                if envelope["kind"] == "xor-byte":
                    self.assertGreater(verify_original_label_resolver(executable, decoded, build["edition"]), 0)

    def test_choice_window_has_room_before_native_auto_wrap(self):
        from unicorn import Uc, UC_ARCH_X86, UC_MODE_16
        from unicorn.x86_const import UC_X86_REG_CS, UC_X86_REG_DS, UC_X86_REG_SP
        cd = next(b for b in self.builds if b["edition"] == "cd")
        executable = cd["executable_original"]
        code = executable[int.from_bytes(executable[8:10], "little") * 16:]
        for right, expected_y in ((144, 340), (160, 320)):
            machine = Uc(UC_ARCH_X86, UC_MODE_16)
            machine.mem_map(0, 0x100000)
            machine.mem_write(0x10000, code)
            machine.reg_write(UC_X86_REG_CS, 0x1000)
            machine.reg_write(UC_X86_REG_DS, 0x2000)
            machine.reg_write(UC_X86_REG_SP, 0xff00)
            for at, value in ((0x1e6c, 16), (0x2066, 128), (0x2068, 320),
                              (0x206a, 80), (0x206e, right), (0x2070, 400)):
                machine.mem_write(0x20000 + at, value.to_bytes(2, "little"))
            machine.emu_start(0x11ed4, 0x11f06, count=1000)
            self.assertEqual(int.from_bytes(machine.mem_read(0x22068, 2), "little"), expected_y)
        for build in self.builds:
            fitted = build["report"]["fitted_choice_windows"]
            target = next(c for c in fitted if "TF01.ZSD:00064" in c["ids"])
            self.assertEqual(target["original_width"], 96)
            self.assertEqual(target["width"], 112)

    def test_item_descriptions_fit_the_clear_rectangle(self):
        from gspecific.raidy.scripts import ScriptReader
        for build in self.builds:
            self.assertEqual(len(build["report"]["item_text_regions"]), 180)
            reader = ScriptReader(build["executable_original"], build["edition"])
            checked = 0
            for member in archive_members(build["output"]):
                if not member["name"].startswith("TF"):
                    continue
                data, _ = decode_member(build["output"][member["start"]:member["end"]])
                spans, structure = reader.scan(data)
                for instruction in structure["instructions"]:
                    at, end = instruction["start"], instruction["end"]
                    if data[at:end] != bytes.fromhex("3a0f0000b0008c00d00046"):
                        continue
                    following = [s for s in spans if s["start"] >= end][:2]
                    self.assertEqual(len(following), 2)
                    for span in following:
                        self.assertEqual(data[span["start"] - 6], 0x71)
                        self.assertLessEqual((span["end"] - span["start"]) // 2 * 16, 208)
                    checked += 1
            self.assertEqual(checked, 180)

    def test_choice_menu_with_two_condition_tables_is_fitted(self):
        from gspecific.raidy.scripts import ScriptReader
        tables = bytes.fromhex("4a060a01080a0120ff4a070b01010b0104ff")
        for build in self.builds:
            target = next(c for c in build["report"]["fitted_choice_windows"]
                          if "TF04.ZSD:00224" in c["ids"])
            self.assertEqual(target["condition_tables"], 2)
            self.assertEqual((target["original_width"], target["width"]), (96, 112))
            member = next(m for m in archive_members(build["output"]) if m["name"] == "TF04.ZSD")
            data, _ = decode_member(build["output"][member["start"]:member["end"]])
            at = data.index(tables)
            self.assertEqual(data[at - 10:at], bytes.fromhex("82004001220070005000"))
            reader = ScriptReader(build["executable_original"], build["edition"])
            _, structure = reader.scan(data)
            following = [i for i in structure["instructions"] if i["start"] > at]
            select = next(i for i in following if i["opcode"] == 0xAA)
            restore = next(i for i in following if i["start"] > select["start"] and i["opcode"] == 0x12)
            self.assertEqual(data[select["start"]:select["end"]], bytes.fromhex("aa0058012c0097015d"))
            self.assertEqual(data[restore["start"]:restore["end"]], bytes.fromhex("12004801220060"))

    def test_ending_choice_without_condition_table_is_fitted(self):
        from gspecific.raidy.scripts import ScriptReader
        for build in self.builds:
            target = next(c for c in build["report"]["fitted_choice_windows"]
                          if "TF06.ZSD:00070" in c["ids"])
            self.assertEqual(target["condition_tables"], 0)
            self.assertEqual((target["original_width"], target["width"]), (192, 224))
            member = next(m for m in archive_members(build["output"]) if m["name"] == "TF06.ZSD")
            data, _ = decode_member(build["output"][member["start"]:member["end"]])
            at = data.index(bytes.fromhex("820040012200e0003c0072017003ff"))
            _, structure = ScriptReader(build["executable_original"], build["edition"]).scan(data)
            following = [i for i in structure["instructions"] if i["start"] > at]
            select = next(i for i in following if i["opcode"] == 0xAA)
            restore = next(i for i in following if i["start"] > select["start"] and i["opcode"] == 0x12)
            self.assertEqual(data[select["start"]:select["end"]], bytes.fromhex("aa0058012c01070149"))
            self.assertEqual(data[restore["start"]:restore["end"]], bytes.fromhex("120048012200d0"))

    def test_native_speaker_loader_keeps_every_name_terminated(self):
        from unicorn import Uc, UC_ARCH_X86, UC_MODE_16
        from unicorn.x86_const import UC_X86_REG_CS, UC_X86_REG_DS, UC_X86_REG_DX, UC_X86_REG_CX
        executable = (self.workspace / "jpn-pc98-cd/ZVA21.EXE").read_bytes()
        code = executable[int.from_bytes(executable[8:10], "little") * 16:]
        self.assertEqual(code[0x5190:0x5195], bytes.fromhex("b8d61e8ec0"))
        for build in self.builds:
            member = next(m for m in archive_members(build["output"]) if m["name"] == "NAME_F0.ZSD")
            names, _ = decode_member(build["output"][member["start"]:member["end"]])
            rows = names[:-1].split(b"\0")[:-1]
            self.assertEqual(len(rows), 10)
            self.assertTrue(all(len(row) <= 10 for row in rows))
            machine = Uc(UC_ARCH_X86, UC_MODE_16)
            machine.mem_map(0, 0x100000)
            machine.mem_write(0x10000, code)
            machine.mem_write(0x50000, names)
            machine.reg_write(UC_X86_REG_CS, 0x1000)
            machine.reg_write(UC_X86_REG_DS, 0x5000)
            machine.reg_write(UC_X86_REG_DX, 0x1100)
            machine.reg_write(UC_X86_REG_CX, 11)
            machine.emu_start(0x15190, 0x151a5, count=10000)
            for index, row in enumerate(rows):
                loaded = bytes(machine.mem_read(0x1ed60 + 0x1100 + index * 11, 11))
                self.assertEqual(loaded.split(b"\0")[0], row)

    def test_caption_drawing_does_not_interrupt_native_audio_preparation(self):
        build = next(b for b in self.builds if b["edition"] == "cd")
        decoded_members = {}
        for member in archive_members(build["output"]):
            decoded_members[member["name"]] = decode_member(build["output"][member["start"]:member["end"]])[0]
        for plan in build["report"]["voice_caption_plans"]:
            data = decoded_members[plan["member"]]
            sequence = bytes.fromhex(plan["native_audio_sequence_hex"])
            start = plan["new_start"]
            self.assertEqual(sequence, b"\x66" + plan["voice"].encode("ascii") + b"\x00\x00\x67")
            stop = data.index(sequence, start)
            self.assertEqual(data[stop + len(sequence):stop + len(sequence) + 3], b"\x70\x02\x00")

    def test_only_the_cd_fifo_call_order_is_patched(self):
        for build in self.builds:
            original, output = build["executable_localized"], build["executable_output"]
            patch = build["report"]["voice_fifo_patch"]
            if build["edition"] == "hd":
                self.assertIsNone(patch)
                self.assertEqual(original, output)
            else:
                start = patch["offset"]
                end = start + len(bytes.fromhex(patch["before_hex"]))
                self.assertEqual(len(original), len(output))
                self.assertEqual(original[:start], output[:start])
                self.assertEqual(original[end:], output[end:])
                self.assertEqual(original[start:end].hex(), patch["before_hex"])
                self.assertEqual(output[start:end].hex(), patch["after_hex"])

    def test_embedded_save_messages_preserve_slots_and_controls(self):
        for build in self.builds:
            source, output = build["executable_original"], build["executable_localized"]
            messages = build["report"]["embedded_messages"]
            self.assertEqual(len(messages), 8)
            self.assertTrue(any(m["translation"] == "저장했습니다." for m in messages))
            allowed = set()
            for message in messages:
                start = message["start"]
                end = start + message["exact_bytes"]
                self.assertEqual(output[start:end].hex(), message["encoded_hex"])
                self.assertEqual(output[end], 0)
                self.assertEqual(output[end:end + 3], source[end:end + 3])
                allowed.update(range(start, end))
            self.assertTrue(all(a == b or index in allowed for index, (a, b) in enumerate(zip(source, output))))

    def test_immutable_original_fields_are_checked(self):
        import json
        build = self.builds[0]
        info = json.loads((self.workspace / "script-pc98/ZSD00_info.json").read_text(encoding="utf-8"))
        lang = deepcopy(build["normalized"])
        lang["entries"][0]["original"] += "changed"
        executable = (self.workspace / "jpn-pc98/ZVA.EXE").read_bytes()
        with self.assertRaises(ValueError):
            validate_documents(build["original"], executable, info, lang, "hd")


if __name__ == "__main__":
    unittest.main()
