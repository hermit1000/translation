"""Apply unique Raidy dictionary translations to FD/HD and CD language JSON."""

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.raidy.make_dialogue_dictionary import language_paths, load_language
from gspecific.raidy.scripts import DEFAULT_WORKSPACE, write_json
from gspecific.raidy.write_scripts import CODE_ROOT, build_edition, load_json


def load_candidates(path):
    document = load_json(path)
    if not isinstance(document, dict):
        raise ValueError("Dictionary must be a JSON object")
    candidates = {}
    for original, entry in document.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("translated"), list):
            raise ValueError(f"Expected a translated array for dictionary key: {original!r}")
        if any(not isinstance(value, str) for value in entry["translated"]):
            raise ValueError(f"Dictionary translations must be strings: {original!r}")
        values = list(dict.fromkeys(value for value in entry["translated"] if value.strip()))
        if len(values) == 1:
            candidates[original] = values[0]
    return candidates


def plan_updates(paths, candidates):
    updates = []
    for path in paths:
        before = path.read_bytes()
        document = load_language(path)
        changed = []
        for entry in document["entries"]:
            candidate = candidates.get(entry["original"])
            if candidate is not None and candidate != entry["translation"]:
                entry["translation"] = candidate
                changed.append(entry["id"])
        if changed:
            updates.append((path, document, changed, before))
    return updates


def validate_updates(workspace, updates, font_path):
    for edition in ("hd", "cd"):
        documents = [document for _, document, _, _ in updates if document["edition"] == edition]
        if not documents:
            continue
        main = next((d for d in documents if d["format"] == "raidy-script-lang-v1"), None)
        messages = next((d for d in documents if d["format"] == "raidy-exe-lang-v1"), None)
        build_edition(workspace, edition, font_path, lang_document=main, message_document=messages)


def apply_dictionary(workspace, dictionary, *, dry_run=False, font_path=None):
    candidates = load_candidates(dictionary)
    updates = plan_updates(language_paths(workspace), candidates)
    # Validate both editions in memory before writing either language document.
    validate_updates(workspace, updates, font_path or CODE_ROOT / "font_table/font_table-kor-jin.json")
    for path, _, _, before in updates:
        if path.read_bytes() != before:
            raise ValueError(f"Language document changed during validation; retry: {path}")
    if not dry_run:
        for path, document, _, _ in updates:
            write_json(path, document)
    report = dict(files=len(updates), entries=sum(len(ids) for _, _, ids, _ in updates),
                  candidates=len(candidates), dry_run=dry_run,
                  updates=[dict(path=path.relative_to(workspace).as_posix(), ids=ids)
                           for path, _, ids, _ in updates])
    write_json(workspace / "reverse/raidy/dictionary_apply_validation.json", report)
    action = "would update" if dry_run else "updated"
    print(f"{action} {report['entries']} entries in {report['files']} files; usable keys: {len(candidates)}")
    for path, _, identifiers, _ in updates:
        print(f"{path.parent.name}/{path.name}: {', '.join(identifiers)}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--dictionary", type=Path, help="default: workspace/annoying.json")
    parser.add_argument("--font-table", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="validate without writing language JSON")
    mode.add_argument("--apply", action="store_true", help="write changes (also the default)")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    dictionary = args.dictionary.resolve() if args.dictionary else workspace / "annoying.json"
    apply_dictionary(workspace, dictionary, dry_run=args.dry_run, font_path=args.font_table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
