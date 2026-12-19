"""Export conversation-preserving AI bundles and import completed translations."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys
import uuid

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.briganty.paths import CODE_ROOT, DEFAULT_WORKSPACE
from module.font_table import FontTable
from gspecific.briganty.dialogue import (
    limits_for, load_language, validate_translation, write_json,
)
from gspecific.briganty.write_scripts import rebuild_document


FORMAT = "briganty-translation-bundle-v1"
MANIFEST_FORMAT = "briganty-translation-manifest-v1"


def fingerprint(bundle: dict) -> str:
    """Freeze source identity and ordering while allowing translation edits."""
    skeleton = copy.deepcopy(bundle)
    for file in skeleton["files"]:
        for dialogue in file["dialogues"]:
            for entry in dialogue["entries"]:
                entry.pop("translation", None)
    return hashlib.sha256(json.dumps(skeleton, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def iter_entries(bundle: dict):
    for file in bundle["files"]:
        for dialogue in file["dialogues"]:
            for entry in dialogue["entries"]:
                yield file, entry


def file_dialogues(workspace: Path, path: Path) -> tuple[dict, list[dict]]:
    document = load_language(path)
    info = json.loads(path.with_name(document["source_info"]).read_text(encoding="utf-8"))
    # Export must also work for drafts that need translation/layout repairs.
    source_only = copy.deepcopy(document)
    for entry in source_only["entries"]:
        entry["translation"] = ""
    raw, _ = rebuild_document(workspace, path, source_only, None)
    entries = {entry["id"]: entry for entry in document["entries"]}
    records = iter(info["records"])
    current = next(records, None)
    position = start = 0
    boundaries = []
    while position < len(raw):
        byte = raw[position]
        if 0x81 <= byte <= 0x9F or 0xE0 <= byte <= 0xEF:
            position += 2
            continue
        if byte == ord("q"):
            boundaries.append((start, position + 1))
            start = position + 1
        position += 1
    if start < len(raw):
        boundaries.append((start, len(raw)))
    dialogues = []
    for start, end in boundaries:
        selected = []
        while current is not None and int(current["offset"], 16) < end:
            selected.append(copy.deepcopy(entries[current["id"]]))
            current = next(records, None)
        if selected:
            dialogues.append(dict(id=f"block:{start:05X}", entries=selected))
    if current is not None:
        raise ValueError(f"Unassigned source entries: {path.name}")
    metadata = dict(source_file=path.name, source_info=document["source_info"],
                    source_sha256=info["source_sha256"], limits=limits_for(document))
    return metadata, dialogues


def export_bundles(workspace: Path, output: Path, target: int = 100) -> dict:
    if target < 1:
        raise ValueError("Target entry count must be positive")
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"Output directory is not empty; choose a new directory to protect filled bundles: {output}")
    paths = sorted((workspace / "script-pc98").glob("*.SXT_lang.json"))
    if not paths:
        raise ValueError("No *.SXT_lang.json files found")
    partitions, pending = [], []
    count = 0
    for path in paths:
        metadata, dialogues = file_dialogues(workspace, path)
        for dialogue in dialogues:
            size = len(dialogue["entries"])
            if pending and count + size > target and abs(count - target) <= abs(count + size - target):
                partitions.append(pending)
                pending, count = [], 0
            pending.append((metadata, dialogue))
            count += size
            if count >= target:
                partitions.append(pending)
                pending, count = [], 0
    if pending:
        partitions.append(pending)
    if not partitions:
        raise ValueError("No dialogue entries found")
    export_id = uuid.uuid4().hex
    manifest = dict(format=MANIFEST_FORMAT, export_id=export_id, bundles={})
    planned, index = [], []
    for number, partition in enumerate(partitions, 1):
        identifier = f"bundle_{number:03d}"
        files = []
        for metadata, dialogue in partition:
            if not files or files[-1]["source_file"] != metadata["source_file"]:
                files.append(dict(metadata, dialogues=[]))
            files[-1]["dialogues"].append(dialogue)
        bundle = dict(format=FORMAT, export_id=export_id, bundle_id=identifier, files=files)
        flat = list(iter_entries(bundle))
        manifest["bundles"][identifier] = dict(
            structure_sha256=fingerprint(bundle),
            base_translations=[entry["translation"] for _, entry in flat],
        )
        planned.append((output / f"{identifier}.json", bundle))
        index.append(dict(file=f"{identifier}.json", entries=len(flat),
                          dialogues=len(partition), source_files=[file["source_file"] for file in files]))
    output.mkdir(parents=True, exist_ok=True)
    for path, bundle in planned:
        write_json(path, bundle)
    write_json(output / "_manifest.json", manifest)
    summary = dict(format="briganty-translation-index-v1", export_id=export_id,
                   target_entries=target, total_entries=sum(item["entries"] for item in index),
                   bundles=index)
    write_json(output / "index.json", summary)
    return summary


def plan_import(workspace: Path, paths: list[Path], manifest: dict, font) -> tuple[list, dict]:
    if manifest.get("format") != MANIFEST_FORMAT:
        raise ValueError("Unexpected translation manifest format")
    documents, baselines, changed = {}, {}, {}
    errors, seen_bundles, seen_entries = [], set(), set()
    filled = unchanged = 0
    for path in paths:
        bundle = json.loads(path.read_text(encoding="utf-8-sig"))
        identifier = bundle.get("bundle_id")
        if bundle.get("format") != FORMAT or bundle.get("export_id") != manifest["export_id"]:
            raise ValueError(f"Bundle format/export identity mismatch: {path.name}")
        if identifier not in manifest["bundles"] or identifier in seen_bundles:
            raise ValueError(f"Unknown or repeated bundle: {identifier}")
        seen_bundles.add(identifier)
        snapshot = manifest["bundles"][identifier]
        if fingerprint(bundle) != snapshot["structure_sha256"]:
            raise ValueError(f"Source fields/order were edited or entries are missing: {path.name}")
        flat = list(iter_entries(bundle))
        if len(flat) != len(snapshot["base_translations"]):
            raise ValueError(f"Manifest entry count mismatch: {path.name}")
        for (file, incoming), base in zip(flat, snapshot["base_translations"]):
            name, entry_id = file["source_file"], incoming["id"]
            if name != Path(name).name or "\\" in name or not name.endswith(".SXT_lang.json"):
                raise ValueError(f"Invalid source file name: {name}")
            key = (name, entry_id)
            if key in seen_entries:
                raise ValueError(f"Repeated translation target: {name}:{entry_id}")
            seen_entries.add(key)
            if name not in documents:
                target = workspace / "script-pc98" / name
                document = load_language(target)
                documents[name] = document
                baselines[name] = {entry["id"]: entry for entry in document["entries"]}
                info = json.loads(target.with_name(document["source_info"]).read_text(encoding="utf-8"))
                if document["source_info"] != file["source_info"] or info["source_sha256"] != file["source_sha256"]:
                    raise ValueError(f"Source identity changed since export: {name}")
                if limits_for(document) != file["limits"]:
                    raise ValueError(f"Dialogue limits changed since export: {name}")
            target_entry = baselines[name].get(entry_id)
            if target_entry is None or target_entry["original"] != incoming["original"]:
                raise ValueError(f"Source entry changed since export: {name}:{entry_id}")
            value = incoming.get("translation")
            if not isinstance(value, str):
                errors.append(dict(file=name, id=entry_id, error="translation must be a string"))
                continue
            if value == "":
                continue  # Empty AI slots must never erase an existing translation.
            filled += 1
            current = target_entry["translation"]
            if value == current:
                unchanged += 1
                continue
            if current != base:
                errors.append(dict(file=name, id=entry_id, error="Translation changed locally since export",
                                   current=current, incoming=value))
                continue
            try:
                validate_translation(incoming["original"], value, file["limits"], font)
            except ValueError as exc:
                errors.append(dict(file=name, id=entry_id, error=str(exc)))
                continue
            target_entry["translation"] = value
            changed.setdefault(name, []).append(entry_id)
    if not errors:
        for name, identifiers in changed.items():
            try:
                rebuild_document(workspace, workspace / "script-pc98" / name, documents[name], font)
            except ValueError as exc:
                errors.append(dict(file=name, error=str(exc)))
    report = dict(bundles=len(paths), filled_entries=filled, unchanged_entries=unchanged,
                  changed_entries=sum(map(len, changed.values())), errors=errors,
                  changed_files=changed)
    updates = [(workspace / "script-pc98" / name, documents[name]) for name in changed]
    return updates, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    export = commands.add_parser("export", help="export about 100 text entries without splitting q blocks")
    export.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    export.add_argument("--output-dir", type=Path)
    export.add_argument("--target-entries", type=int, default=100)
    load = commands.add_parser("import", help="import nonempty completed translations into *_lang.json")
    load.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    load.add_argument("--input", type=Path, help="one bundle JSON or a directory; default: translation_bundles")
    load.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    if args.action == "export":
        output = args.output_dir.resolve() if args.output_dir else workspace / "translation_bundles"
        summary = export_bundles(workspace, output, args.target_entries)
        counts = [item["entries"] for item in summary["bundles"]]
        print(f"exported {summary['total_entries']} entries in {len(counts)} bundles ({min(counts)}..{max(counts)} entries)")
        print(f"output: {output}")
        return 0
    source = args.input.resolve() if args.input else workspace / "translation_bundles"
    paths = sorted(source.glob("bundle_*.json")) if source.is_dir() else [source]
    if not paths:
        parser.error("No bundle_*.json files found")
    manifest_path = (source if source.is_dir() else source.parent) / "_manifest.json"
    if not manifest_path.exists():
        manifest_path = workspace / "translation_bundles/_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    font = FontTable(CODE_ROOT / "font_table/font_table-kor-jin.json",
                     custom_char_path=workspace / "script-pc98/custom_char.json")
    report_path = workspace / "reverse/briganty/bundle_import_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        updates, report = plan_import(workspace, paths, manifest, font)
    except (ValueError, KeyError, TypeError) as exc:
        report = dict(errors=[dict(error=str(exc))], changed_entries=0)
        write_json(report_path, report)
        print(f"Import rejected: {exc}")
        return 1
    write_json(report_path, report)
    if report["errors"]:
        print(f"Import rejected: {len(report['errors'])} validation errors; see {report_path}")
        return 1
    if not args.dry_run:
        for target, document in updates:
            write_json(target, document)
    action = "would import" if args.dry_run else "imported"
    print(f"{action} {report['changed_entries']} entries in {len(updates)} lang files")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
