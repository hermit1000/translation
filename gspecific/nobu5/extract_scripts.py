"""Extract base-game text candidates without using PK executable addresses."""

import argparse
import hashlib
import json
from pathlib import Path

from gspecific.nobu5.common import DEFAULT_PK_WORKSPACE, DEFAULT_WORKSPACE, ROOT
from gspecific.nobu5.common import save_json as save
from gspecific.nobu5.records import SN_REGION_COUNT, SN_REGION_END, SN_REGION_START, extract_region_records
from gspecific.nobu5.text_regions import clean_main, scenario_women
from gspecific.nobu5pk.extract_nb5_ext_scripts import load_merged_font_table
from gspecific.nobu5pk.extract_nb5_name_scripts import extract_name_entries, extract_sn_name_entries, load_known_regions
from module.font_table import FontTable
from module.script import Script


def japanese(text):
    return any(0x3041 <= ord(c) <= 0x30FA or 0x4E00 <= ord(c) <= 0x9FFF for c in text)


def encoded(text, table):
    if text.startswith("0x:"):
        return bytes.fromhex(text[3:].split("#", 1)[0])
    return bytes.fromhex("".join(table.get_codes(text)))


def checked(entries, data, table):
    result = {}
    for address, text in sorted(entries.items()):
        start, end = (int(v, 16) for v in address.split("="))
        raw = data[start : end + 1]
        try:
            match = encoded(text, table) == raw
        except (TypeError, ValueError):
            match = False
        if not match:
            text = f"0x:{raw.hex().upper()}# {text}"
        assert len(raw) == end - start + 1 and encoded(text, table) == raw
        result[address] = text
    return result


def select(entries, minimum, table):
    result = {}
    for address, content in entries.items():
        start, end = (int(v, 16) for v in address.split("="))
        text = content.text
        # Generic scans may absorb a preceding binary byte as half-width kana.
        while len(text) >= 2 and text[0] == "|" and 0xFF61 <= ord(text[1]) <= 0xFF9F:
            text = text[2:]
            start += 1
        if start < minimum or not japanese(text):
            continue
        if any(0xFF61 <= ord(c) <= 0xFF9F or 0xE000 <= ord(c) <= 0xF8FF for c in text):
            continue
        result[f"{start:05X}={end:05X}"] = text
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh-generated", action="store_true", help="Refresh only files listed as extracted in the previous report"
    )
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--pk-workspace", type=Path, default=DEFAULT_PK_WORKSPACE)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    source = workspace / "jpn-pc98"
    initial = workspace / "script_init-pc98"
    active = workspace / "script-pc98"
    table = load_merged_font_table(
        ROOT / "font_table/font_table-jpn.json", ROOT / "font_table/font_table-jpn-nb5-kanji.json"
    )
    # Preserve standard codes removed by duplicate-character extension mappings.
    base = FontTable(ROOT / "font_table/font_table-jpn.json")
    table.code2char = {**base.code2char, **table.code2char}
    table.char2code = {**table.char2code, **base.char2code}
    table.set_custom_char(json.loads((active / "custom_char.json").read_text(encoding="utf-8-sig")))
    # NUL terminates records; retaining it would merge adjacent dialogue lines.
    table.code2char_ascii.pop("00", None)
    table.code2char.pop("0000", None)
    refresh = set()
    previous_report = initial / "extraction_report.json"
    if args.refresh_generated and previous_report.exists():
        refresh = {
            v["file"]
            for v in json.loads(previous_report.read_text(encoding="utf-8"))["files"]
            if v["status"] == "extracted"
        }
    report = []
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        target = active / (str(relative) + "_jpn.json")
        if target.exists() and str(relative) not in refresh:
            report.append(dict(file=str(relative), status="existing_preserved"))
            continue
        key = 0xA5 if path.name == "STR1.NB5" else 0xB4 if path.name.startswith("SN") else 0
        raw = path.read_bytes()
        data = bytes(v ^ key for v in raw)
        script = Script()
        script.extract_script(bytearray(data), table, 2, check_ascii=True)
        candidates = checked({a: c.text for a, c in script.script.items()}, data, table)
        metadata = {"encoding": f"xor:0x{key:02X}"} if key else {}
        save(initial / (str(relative) + "_jpn.json"), {**metadata, **candidates})
        selected = {}
        method = "initial_candidates_only"
        if path.name.startswith("S") and path.name.endswith("T.NB5"):
            selected = extract_name_entries(raw, path)
            method = "fixed_name_records"
        elif path.name.startswith("SN") and path.suffix == ".NB5":
            selected = extract_sn_name_entries(raw, path, load_known_regions(ROOT / "name_db/region_db.json"))
            selected = {
                address: text
                for address, text in selected.items()
                if not (
                    int(address.split("=")[0], 16) < SN_REGION_END and int(address.split("=")[1], 16) >= SN_REGION_START
                )
            }
            selected.update(extract_region_records(data))
            selected.update(scenario_women(data))
            method = f"name_records_{SN_REGION_COUNT}_regions_and_princess_fields"
        elif path.name == "MAIN.EXE":
            selected = clean_main(data, table, args.pk_workspace, script.script)
            method = "structural_names_and_source_verified_text"
        elif path.name in ("OPEN.EXE", "STR1.NB5"):
            minimum = {"OPEN.EXE": 0x15000, "STR1.NB5": 0x132}[path.name]
            selected = select(script.script, minimum, table)
            method = "Japanese_text_candidates_in_observed_data_region"
        selected = checked(selected, data, table)
        if selected:
            save(target, {**metadata, **selected})
        report.append(
            dict(
                file=str(relative),
                status="extracted",
                encoding=metadata.get("encoding"),
                initial_entries=len(candidates),
                selected_entries=len(selected),
                method=method,
                sha256=hashlib.sha256(raw).hexdigest(),
            )
        )
        print(f"{relative}: initial={len(candidates)}, selected={len(selected)}", flush=True)
    save(
        initial / "extraction_report.json",
        {
            "note": "Unreviewed text candidates, not a complete dialogue inventory. All selected entries reproduce source bytes. No translations generated. Existing work preserved.",
            "extension_font": "KANJI.NB5 is byte-identical to workspace5; shared NB5 glyph table used.",
            "files": report,
        },
    )


if __name__ == "__main__":
    main()
