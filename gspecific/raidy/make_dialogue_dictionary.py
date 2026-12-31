"""Collect exact original/translation pairs across Raidy FD/HD and CD editions."""

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.raidy.scripts import DEFAULT_WORKSPACE, write_json
from gspecific.raidy.write_scripts import load_json


def language_paths(workspace):
    paths = []
    for suffix, archive, executable in (("", "ZSD00", "ZVA.EXE"), ("-cd", "ZSD", "ZVA21.EXE")):
        folder = workspace / f"script-pc98{suffix}"
        main = folder / f"{archive}_lang.json"
        if not main.is_file():
            raise FileNotFoundError(f"Missing language document: {main}; run prepare_scripts first")
        paths.append(main)
        messages = folder / f"{executable}_lang.json"
        if messages.is_file():
            paths.append(messages)
    return paths


def load_language(path):
    document = load_json(path)
    expected_edition = "cd" if path.parent.name == "script-pc98-cd" else "hd"
    if (not isinstance(document, dict) or document.get("format") not in
            ("raidy-script-lang-v1", "raidy-exe-lang-v1") or
            document.get("edition") != expected_edition or not isinstance(document.get("entries"), list)):
        raise ValueError(f"Invalid Raidy language document: {path}")
    identifiers = set()
    for entry in document["entries"]:
        if not isinstance(entry, dict) or any(not isinstance(entry.get(key), str)
                                              for key in ("id", "original", "translation")):
            raise ValueError(f"Invalid language entry: {path}")
        if entry["id"] in identifiers:
            raise ValueError(f"Duplicate entry ID: {path}:{entry['id']}")
        identifiers.add(entry["id"])
    return document


def build_dictionary(paths):
    dictionary = {}
    entries = translated = 0
    for path in paths:
        document = load_language(path)
        for item in document["entries"]:
            original, value = item["original"], item["translation"]
            entries += 1
            translated += bool(value.strip()) and value != "@keep"
            entry = dictionary.setdefault(original, dict(count=0, reference=0, translated=[],
                                                         references=[], editions=[]))
            entry["reference"] += 1
            entry["references"].append(f"{path.parent.name}/{path.name}:{item['id']}")
            if document["edition"] not in entry["editions"]:
                entry["editions"].append(document["edition"])
            if value not in entry["translated"]:
                entry["translated"].append(value)
                entry["count"] = len(entry["translated"])
    return dictionary, entries, translated


def make_dictionary(workspace, output_dir=None):
    paths = language_paths(workspace)
    dictionary, entries, translated = build_dictionary(paths)
    conflicts = {key: dict(translated=value["translated"], references=value["references"],
                            editions=value["editions"])
                 for key, value in dictionary.items() if value["count"] > 1}
    output = output_dir or workspace
    write_json(output / "dictionary.json", dictionary)
    write_json(output / "annoying.json", conflicts)
    print(f"lang files: {len(paths)}; entries: {entries}; translated: {translated}")
    print(f"dictionary keys: {len(dictionary)}; conflicting keys: {len(conflicts)}")
    print(f"wrote {output / 'dictionary.json'} and {output / 'annoying.json'}")
    return dict(files=len(paths), entries=entries, keys=len(dictionary), conflicts=len(conflicts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    make_dictionary(args.workspace.resolve(), args.output_dir.resolve() if args.output_dir else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
