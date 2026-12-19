"""Manually apply unique dictionary candidates, overwriting existing translations."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.briganty.paths import CODE_ROOT, DEFAULT_WORKSPACE
from module.font_table import FontTable
from gspecific.briganty.dialogue import limits_for, load_language, validate_translation, write_json



def load_candidates(path: Path) -> dict[str, str]:
    document = json.loads(path.read_text(encoding="utf-8"))
    candidates = {}
    for original, entry in document.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("translated"), list):
            continue
        values = list(dict.fromkeys(v for v in entry["translated"] if isinstance(v, str) and v.strip()))
        if len(values) == 1:
            candidates[original] = values[0]
    return candidates


def plan_updates(paths: list[Path], candidates: dict[str, str], font=None) -> tuple[list, int]:
    updates = []
    total = 0
    for path in paths:
        document = load_language(path)
        limits = limits_for(document)
        changed = []
        for entry in document["entries"]:
            candidate = candidates.get(entry["original"])
            if candidate is None or candidate == entry["translation"]:
                continue
            try:
                validate_translation(entry["original"], candidate, limits, font)
            except ValueError as exc:
                raise ValueError(f"{path.name}:{entry['id']}: {exc}") from exc
            entry["translation"] = candidate
            changed.append(entry["id"])
        if changed:
            updates.append((path, document, changed))
            total += len(changed)
    return updates, total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--dictionary", type=Path, help="default: workspace/annoying.json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="preview without writing")
    mode.add_argument("--apply", action="store_true", help="write changes (also the default)")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    paths = sorted((workspace / "script-pc98").glob("*.SXT_lang.json"))
    if not paths:
        parser.error("No *.SXT_lang.json files found")
    path = args.dictionary.resolve() if args.dictionary else workspace / "annoying.json"
    font = FontTable(CODE_ROOT / "font_table/font_table-kor-jin.json",
                     custom_char_path=workspace / "script-pc98/custom_char.json")
    candidates = load_candidates(path)
    updates, total = plan_updates(paths, candidates, font)
    # Check source identity and aggregate file size for every affected file
    # before writing any translation document.
    from gspecific.briganty.write_scripts import rebuild_document
    for target, document, _ in updates:
        rebuild_document(workspace, target, document, font)
    if not args.dry_run:
        for target, document, _ in updates:
            write_json(target, document)
    action = "would update" if args.dry_run else "updated"
    print(f"{action} {total} entries in {len(updates)} files; usable dictionary keys: {len(candidates)}")
    for target, _, identifiers in updates:
        print(f"{target.name}: {', '.join(identifiers)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
