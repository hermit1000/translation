"""Apply unique MS0083 dictionary candidates after full TP rebuild validation."""

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.ms0083.common import CODE_ROOT, DEFAULT_WORKSPACE, read_json, write_json
from gspecific.ms0083.make_dialogue_dictionary import load_language
from gspecific.ms0083.write_scripts import rebuild_document, text_encoder


def load_candidates(path):
    document = read_json(path)
    if not isinstance(document, dict):
        raise ValueError("Dictionary must be a JSON object")
    candidates = {}
    for original, entry in document.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("translated"), list):
            continue
        values = list(dict.fromkeys(value for value in entry["translated"] if isinstance(value, str) and value.strip()))
        if len(values) == 1:
            candidates[original] = values[0]
    return candidates


def plan_updates(paths, candidates):
    updates = []
    total = 0
    for path in paths:
        document = load_language(path)
        changed = []
        for entry in document["entries"]:
            candidate = candidates.get(entry["original"])
            if candidate is None or candidate == entry["translation"]:
                continue
            entry["translation"] = candidate
            changed.append(entry["id"])
        if changed:
            updates.append((path, document, changed))
            total += len(changed)
    return updates, total


def validate_updates(workspace, updates, encoder):
    for path, document, _ in updates:
        try:
            rebuild_document(workspace, path, document, encoder)
        except ValueError as error:
            raise ValueError(f"{path.name}: {error}") from error


def apply_dictionary(workspace, dictionary, *, dry_run=False, encoding="kor-jin", font_path=None):
    paths = sorted((workspace / "script-pc98/TALK").glob("*.TP_lang.json"))
    if not paths:
        raise ValueError("No script-pc98/TALK/*.TP_lang.json files found")
    candidates = load_candidates(dictionary)
    updates, total = plan_updates(paths, candidates)
    encoder = None
    if any(entry["translation"] not in ("", "@keep") for _, document, _ in updates for entry in document["entries"]):
        encoder = text_encoder(encoding, font_path or CODE_ROOT / "font_table/font_table-kor-jin.json", workspace)
    # Validate the entire changed batch before saving any language document.
    validate_updates(workspace, updates, encoder)
    if not dry_run:
        for path, document, _ in updates:
            write_json(path, document)
    action = "would update" if dry_run else "updated"
    print(f"{action} {total} entries in {len(updates)} files; usable dictionary keys: {len(candidates)}")
    for path, _, identifiers in updates:
        print(f"{path.name}: {', '.join(identifiers)}")
    return dict(files=len(updates), entries=total, candidates=len(candidates), dry_run=dry_run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--dictionary", type=Path, help="default: workspace/annoying.json")
    parser.add_argument("--encoding", choices=("kor-jin", "cp932"), default="kor-jin")
    parser.add_argument("--font-table", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="preview without writing")
    mode.add_argument("--apply", action="store_true", help="write changes (also the default)")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    dictionary = args.dictionary.resolve() if args.dictionary else workspace / "annoying.json"
    apply_dictionary(workspace, dictionary, dry_run=args.dry_run, encoding=args.encoding, font_path=args.font_table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
