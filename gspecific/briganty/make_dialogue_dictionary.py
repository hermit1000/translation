"""Collect exact original/translation pairs from Briganty *_lang.json files."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.briganty.paths import DEFAULT_WORKSPACE
from gspecific.briganty.dialogue import load_language, write_json



def build_dictionary(paths: list[Path]) -> tuple[dict, int, int]:
    dictionary = {}
    entries = translated = 0
    for path in paths:
        document = load_language(path)
        for item in document["entries"]:
            original, value = item["original"], item["translation"]
            entries += 1
            translated += bool(value.strip())
            entry = dictionary.setdefault(original, dict(count=0, reference=0, translated=[], references=[]))
            entry["reference"] += 1
            entry["references"].append(f"{path.name}:{item['id']}")
            if value not in entry["translated"]:
                entry["translated"].append(value)
                entry["count"] = len(entry["translated"])
    return dictionary, entries, translated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    paths = sorted((workspace / "script-pc98").glob("*.SXT_lang.json"))
    if not paths:
        parser.error("No *.SXT_lang.json files found; run prepare_scripts first")
    output = args.output_dir.resolve() if args.output_dir else workspace
    dictionary, entries, translated = build_dictionary(paths)
    conflicts = {key: {"translated": value["translated"]}
                 for key, value in dictionary.items() if value["count"] > 1}
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "dictionary.json", dictionary)
    write_json(output / "annoying.json", conflicts)
    print(f"lang files: {len(paths)}; entries: {entries}; translated: {translated}")
    print(f"dictionary keys: {len(dictionary)}; conflicting keys: {len(conflicts)}")
    print(f"wrote {output / 'dictionary.json'} and {output / 'annoying.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
