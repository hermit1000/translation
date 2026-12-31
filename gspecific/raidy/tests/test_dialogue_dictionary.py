"""Shared dictionary grouping, conflict handling and batch write validation."""

from copy import deepcopy
from pathlib import Path
import shutil
import unittest
from uuid import uuid4
from unittest.mock import patch

from gspecific.raidy.apply_dialogue_dictionary import apply_dictionary, load_candidates
from gspecific.raidy.make_dialogue_dictionary import build_dictionary, language_paths
from gspecific.raidy.scripts import write_json
from gspecific.raidy.write_scripts import CODE_ROOT, load_json


class DialogueDictionaryTests(unittest.TestCase):
    def setUp(self):
        self.test_root = CODE_ROOT / ".tmp/raidy-dictionary-tests"
        self.workspace = self.test_root / uuid4().hex
        self.workspace.mkdir(parents=True)
        self.addCleanup(self.cleanup_workspace)
        self.documents = {}
        for suffix, name, edition, value in (("", "ZSD00", "hd", "번역 하나"),
                                             ("-cd", "ZSD", "cd", "번역 둘")):
            path = self.workspace / f"script-pc98{suffix}/{name}_lang.json"
            document = dict(format="raidy-script-lang-v1", edition=edition,
                            entries=[dict(id="A:00000", kind="text", original="same source",
                                          translation=value, voice="A001")])
            write_json(path, document)
            self.documents[path] = document
        self.dictionary = self.workspace / "annoying.json"

    def cleanup_workspace(self):
        target = self.workspace.resolve()
        self.assertTrue(target.is_relative_to(self.test_root.resolve()))
        shutil.rmtree(target)

    def test_both_editions_are_grouped_by_exact_original(self):
        dictionary, count, translated = build_dictionary(language_paths(self.workspace))
        entry = dictionary["same source"]
        self.assertEqual((count, translated, entry["reference"]), (2, 2, 2))
        self.assertEqual(entry["translated"], ["번역 하나", "번역 둘"])
        self.assertEqual(entry["editions"], ["hd", "cd"])
        self.assertIn("script-pc98/ZSD00_lang.json:A:00000", entry["references"])
        self.assertIn("script-pc98-cd/ZSD_lang.json:A:00000", entry["references"])

    def test_conflicting_candidates_are_not_chosen_automatically(self):
        write_json(self.dictionary, {"same source": dict(translated=["하나", "둘"]),
                                     "another": dict(translated=["", " 선택\n 문장 ", " 선택\n 문장 "])})
        self.assertEqual(load_candidates(self.dictionary), {"another": " 선택\n 문장 "})
        with patch("gspecific.raidy.apply_dialogue_dictionary.build_edition") as build:
            report = apply_dictionary(self.workspace, self.dictionary, dry_run=True)
            build.assert_not_called()
        self.assertEqual(report["entries"], 0)

    def test_all_editions_validate_before_any_document_is_written(self):
        write_json(self.dictionary, {"same source": dict(translated=["통일 번역"])})
        before = {path: path.read_bytes() for path in self.documents}
        with patch("gspecific.raidy.apply_dialogue_dictionary.build_edition",
                   side_effect=[{}, ValueError("CD rebuild failed")]) as build:
            with self.assertRaisesRegex(ValueError, "CD rebuild failed"):
                apply_dictionary(self.workspace, self.dictionary)
            self.assertEqual(build.call_count, 2)
        self.assertEqual({path: path.read_bytes() for path in self.documents}, before)

    def test_dry_run_then_apply_preserves_metadata_without_backups(self):
        text = "통일 번역\n 둘째 줄"
        write_json(self.dictionary, {"same source": dict(translated=[text])})
        before = {path: path.read_bytes() for path in self.documents}
        with patch("gspecific.raidy.apply_dialogue_dictionary.build_edition") as build:
            report = apply_dictionary(self.workspace, self.dictionary, dry_run=True)
            self.assertEqual(build.call_count, 2)
            self.assertEqual(report["entries"], 2)
        self.assertEqual({path: path.read_bytes() for path in self.documents}, before)
        with patch("gspecific.raidy.apply_dialogue_dictionary.build_edition") as build:
            report = apply_dictionary(self.workspace, self.dictionary)
            self.assertEqual(build.call_count, 2)
        self.assertEqual(report["files"], 2)
        for path, document in self.documents.items():
            expected = deepcopy(document)
            expected["entries"][0]["translation"] = text
            self.assertEqual(load_json(path), expected)
        self.assertFalse((self.workspace / ".tmp").exists())
        self.assertFalse(list(self.workspace.rglob("*.bak")))


if __name__ == "__main__":
    unittest.main()
