"""Validate and encode Duellist lang JSON into kor-pc98/DUEL.EXE."""

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from gspecific.duellist.lang_encoding import GlyphEncoder, rebuild, validate_documents
from gspecific.duellist.prepare_scripts import CODE_ROOT, DEFAULT_WORKSPACE, write_json


def write_workspace(workspace, font_path, *, check_only=False, sync_runtime=True):
    scripts = workspace / "script-pc98"
    raw = (workspace / "jpn-pc98/DUEL.EXE").read_bytes()
    info = json.loads((scripts / "DUEL.EXE_info.json").read_text(encoding="utf-8"))
    lang = json.loads((scripts / "DUEL.EXE_lang.json").read_text(encoding="utf-8"))
    validate_documents(raw, info, lang)
    custom_path = scripts / "custom_char.json"
    custom = json.loads(custom_path.read_text(encoding="utf-8")) if custom_path.exists() else {}
    encoder = GlyphEncoder(font_path, custom, lang["entries"], info["entries"])
    untranslated = deepcopy(lang)
    for entry in untranslated["entries"]:
        entry["translation"] = ""
    if rebuild(raw, info, untranslated, encoder)[0] != raw:
        raise ValueError("Untranslated executable round-trip failed")
    output, report = rebuild(raw, info, lang, encoder)
    runtime = workspace / "kor-pc98-dosbox-x"
    if sync_runtime and not check_only and not runtime.is_dir():
        raise ValueError("Missing runtime directory; run build_hdd first")
    report.update(source_roundtrip=True, font_table=str(font_path),
                  font_sha256=hashlib.sha256(font_path.read_bytes()).hexdigest(),
                  check_only=check_only, written=False, runtime_copied=False,
                  custom_characters=len(encoder.custom),
                  additional_custom_characters=len(encoder.custom) - len(custom),
                  limitation="Encoding verified; Hangul glyph rendering requires a separate font patch")
    glyph_report = dict(font_table=str(font_path), custom_characters=encoder.custom,
                        required_glyphs=dict(sorted(encoder.required.items())),
                        rendering_patched=False)
    if not check_only:
        # Every field and pointer has passed validation before any output write.
        if encoder.custom != custom:
            write_json(custom_path, encoder.custom)
        target = workspace / "kor-pc98/DUEL.EXE"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(output)
        if target.read_bytes() != output:
            raise ValueError("Saved executable verification failed")
        report["written"] = True
        if sync_runtime:
            (runtime / "DUEL.EXE").write_bytes(output)
            if (runtime / "DUEL.EXE").read_bytes() != output:
                raise ValueError("Runtime executable verification failed")
            report["runtime_copied"] = True
    if (workspace / "jpn-pc98/DUEL.EXE").read_bytes() != raw:
        raise ValueError("Original executable changed")
    write_json(workspace / "reverse/duellist/lang_write_validation.json", report)
    write_json(workspace / "reverse/duellist/font_requirements.json", glyph_report)
    print(f"Validated {report['entries']} entries; fixed fields {report['fixed_fields']}; "
          f"wrote {int(report['written'])}; runtime copied {int(report['runtime_copied'])}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--font-table", type=Path, default=CODE_ROOT / "font_table/font_table-kor-jin.json")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--sync-runtime", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()
    write_workspace(args.workspace.resolve(), args.font_table.resolve(),
                    check_only=args.check_only, sync_runtime=args.sync_runtime)


if __name__ == "__main__":
    main()
