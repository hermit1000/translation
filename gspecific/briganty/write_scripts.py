"""Validate or write variable-length Briganty SXT dialogue from *_lang.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.briganty.paths import CODE_ROOT, DEFAULT_WORKSPACE
from module.decoding import decode, encode
from module.font_table import FontTable
from gspecific.briganty.dialogue import ENCODING, load_language, rebuild, write_json


def rebuild_document(workspace: Path, path: Path, document: dict, font) -> tuple[bytes, dict]:
    info_name = document["source_info"]
    expected = path.name.replace("_lang.json", "_info.json")
    if info_name != expected:
        raise ValueError(f"Unexpected source_info: {path.name}")
    info = json.loads(path.with_name(info_name).read_text(encoding="utf-8"))
    source_name = path.name.removesuffix("_lang.json")
    if info["source_file"] != source_name:
        raise ValueError(f"Unexpected source_file: {path.name}")
    original = (workspace / "jpn-pc98" / source_name).read_bytes()
    try:
        raw, details = rebuild(original, info, document, font)
    except ValueError as exc:
        raise ValueError(f"{path.name}: {exc}") from exc
    return raw, dict(file=source_name, original_bytes=len(decode(original, ENCODING)),
                     output_bytes=len(raw), **details)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--check-only", action="store_true", help="validate without writing game binaries")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    paths = sorted((workspace / "script-pc98").glob("*.SXT_lang.json"))
    if not paths:
        parser.error("No *.SXT_lang.json files found")
    font = FontTable(CODE_ROOT / "font_table/font_table-kor-jin.json",
                     custom_char_path=workspace / "script-pc98/custom_char.json")
    results, outputs = [], []
    totals = dict(total=0, translated=0, empty=0, kept=0)
    print(f"{'File':<16} {'Translation':>12} {'Done/Total':>12} {'Empty':>7} {'@keep':>7}")
    # Validate the complete batch before changing any game binary.
    for path in paths:
        document = load_language(path)
        entries = document["entries"]
        empty = sum(entry["translation"] == "" for entry in entries)
        kept = sum(entry["translation"] == "@keep" for entry in entries)
        translated = len(entries) - empty - kept
        percent = translated / len(entries) * 100 if entries else 0.0
        progress = dict(total=len(entries), translated=translated, empty=empty, kept=kept, percent=percent)
        for key in totals:
            totals[key] += progress[key]
        source_name = path.name.removesuffix("_lang.json")
        print(f"{source_name:<16} {percent:>11.2f}% {translated:>5}/{len(entries):<6} {empty:>7} {kept:>7}", flush=True)
        raw, report = rebuild_document(workspace, path, document, font)
        report["translation_progress"] = progress
        results.append(report)
        if not args.check_only:
            original = (workspace / "jpn-pc98" / report["file"]).read_bytes()
            packed = original if raw == decode(original, ENCODING) else bytes(encode(raw, ENCODING))
            if decode(packed, ENCODING) != raw:
                raise ValueError(f"Recompression mismatch: {path.name}")
            outputs.append((workspace / "kor-pc98" / report["file"], packed))
    for path, packed in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(packed)
    runtime = workspace / "kor-pc98-dosbox-x"
    if not args.check_only and runtime.is_dir():
        shutil.copytree(workspace / "kor-pc98", runtime, dirs_exist_ok=True)
        print(f"copied kor-pc98 files to: {runtime}")
    report_path = workspace / "reverse/briganty/lang_validation.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    totals["percent"] = totals["translated"] / totals["total"] * 100 if totals["total"] else 0.0
    write_json(report_path, dict(files=results, translation_progress=totals))
    print(f"{'Total':<16} {totals['percent']:>11.2f}% "
          f"{totals['translated']:>5}/{totals['total']:<6} {totals['empty']:>7} {totals['kept']:>7}")
    print(f"validated {len(results)} files; wrote {len(outputs)} SXT files")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
