"""Fill reviewed MAIN/SN text gaps; preserve translations and write JSON only.

This repeatable repair reads the current sources and PK translations directly.
It does not depend on an earlier audit report or temporary migration files.
"""

import argparse
from pathlib import Path

from gspecific.nobu5.common import (
    DEFAULT_PK_WORKSPACE,
    DEFAULT_WORKSPACE,
    ROOT,
    load_json,
    save_json,
    write_script_documents,
)
from gspecific.nobu5.fill_regions import plan_region_updates
from gspecific.nobu5.text_codec import encode_words
from gspecific.nobu5.text_regions import VERIFIED_MAIN_UI, decode_text
from module.font_table import FontTable
from write_script_auto import load_custom_words


def fill_main_text(source, jpn, kor, tables, words):
    """Return edited copies; validate all four slots before any file is written."""
    jpn, kor = jpn.copy(), kor.copy()
    targets = {
        0x59528: "플레이어|%|d{은-는}|␂",
        0x5A0C9: "|%|s|_님|,|␂",
        0x5BC8C: "정치",
        0x5C132: "의|␂|␊|C|2|%|s|␊|C|0가|␂내린|_듯합니다.|␀",
    }
    changes = []
    for start, end, expected, description in VERIFIED_MAIN_UI:
        raw = source[start:end]
        if raw != expected.encode("cp932") or source[end : end + 1] != b"\0":
            raise ValueError(f"Unexpected MAIN source or terminator at {start:05X}")
        key = f"{start:05X}={end - 1:05X}"
        if (key in jpn) != (key in kor):
            raise ValueError(f"MAIN jpn/kor key mismatch: {key}")
        for other in jpn:
            if "=" not in other or other == key:
                continue
            lo, hi = (int(value, 16) for value in other.split("="))
            if start <= hi and lo < end:
                raise ValueError(f"Existing MAIN entry overlaps {key}: {other}")
        original = jpn.get(key, decode_text(raw, tables["jpn"]))
        if encode_words(original, words["jpn"], tables["jpn"]) != raw:
            raise ValueError(f"MAIN source round-trip mismatch: {key}")
        current = kor.get(key, original)
        if current != original:
            if len(encode_words(current, words["kor"], tables["kor"])) != end - start:
                raise ValueError(f"Existing MAIN translation length mismatch: {key}")
            continue
        target = targets[start]
        if len(encode_words(target, words["kor"], tables["kor"])) != end - start:
            raise ValueError(f"MAIN translation length mismatch: {key}")
        jpn[key], kor[key] = original, target
        changes.append(dict(file="MAIN.EXE", address=key, description=description, jpn=original, kor=target))
    return jpn, kor, changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--pk-workspace", type=Path, default=DEFAULT_PK_WORKSPACE)
    parser.add_argument("--dry-run", action="store_true", help="Validate and report counts without writing files")
    args = parser.parse_args()
    workspace, pk = args.workspace.resolve(), args.pk_workspace.resolve()
    scripts = workspace / "script-pc98"
    documents, originals, regions, skipped, stats = plan_region_updates(workspace, pk)
    paths = {lang: scripts / f"MAIN.EXE_{lang}.json" for lang in ("jpn", "kor")}
    originals.update({path: path.read_bytes() for path in paths.values()})
    tables = {
        lang: FontTable(ROOT / "font_table" / filename, scripts / "custom_char.json")
        for lang, filename in [("jpn", "font_table-jpn.json"), ("kor", "font_table-kor-jin.json")]
    }
    words = {lang: load_custom_words(scripts, lang) for lang in tables}
    jpn, kor, main_changes = fill_main_text(
        (workspace / "jpn-pc98/MAIN.EXE").read_bytes(), load_json(paths["jpn"]), load_json(paths["kor"]), tables, words
    )
    documents.update({paths["jpn"]: jpn, paths["kor"]: kor})
    # A second run leaves the JSON and existing reports untouched.
    changed = {path: doc for path, doc in documents.items() if doc != load_json(path)}
    backup = None
    if changed and not args.dry_run:
        backup = write_script_documents(changed, workspace, "PK_coverage_apply", originals=originals)
        save_json(
            workspace / "PK_text_coverage_apply_report.json",
            dict(
                backup=str(backup),
                main_changes=main_changes,
                region_changes=regions,
                skipped=skipped,
                statistics=dict(stats),
                binaries_built=False,
            ),
        )
    print(
        f"MAIN changes: {len(main_changes)}; region changes: {len(regions)}; "
        f"skipped: {len(skipped)}; changed files: {len(changed)}; dry run: {args.dry_run}"
    )


if __name__ == "__main__":
    main()
