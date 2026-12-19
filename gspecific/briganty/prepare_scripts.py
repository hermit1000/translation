"""Prepare SXT info/lang documents without overwriting existing edits."""
import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gspecific.briganty.paths import CODE_ROOT, DEFAULT_WORKSPACE
from module.decoding import decode, encode
from module.font_table import FontTable
from module.script import Script
from gspecific.briganty.dialogue import ENCODING, create_documents, load_language, write_json


# These four resources decompress to machine code/data, not dialogue.
NON_DIALOGUE = {"EF.SXT", "EV03AB.SXT", "EV11AB.SXT", "EV18.SXT"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    font = FontTable(CODE_ROOT / "font_table/font_table-jpn.json")
    destination = workspace / "script-pc98"
    destination.mkdir(parents=True, exist_ok=True)
    report = []
    for source in sorted((workspace / "jpn-pc98").glob("*.SXT")):
        original = source.read_bytes()
        raw = decode(original, ENCODING)
        repacked = encode(raw, ENCODING)
        if decode(repacked, ENCODING) != raw:
            raise ValueError(f"Compression round-trip failed: {source}")
        row = dict(file=source.name, original_size=len(original), decoded_size=len(raw),
                   repacked_size=len(repacked), roundtrip=True)
        if source.name in NON_DIALOGUE:
            row["skipped"] = "resource definitions" if source.name == "EF.SXT" else "machine code/data"
            report.append(row)
            continue
        script = Script()
        script.extract_script(raw, font, length_threshold=2, check_ascii=False)
        script.encoding = ENCODING
        # Check every extracted span against the actual bytes. Commands and
        # unextracted data stay in the source binary during Script.write_script.
        for address, content in script.script.items():
            start, end = (int(v, 16) for v in address.split("="))
            rebuilt = bytes.fromhex("".join(font.get_code(c) for c in content.text))
            if rebuilt != raw[start:end + 1]:
                raise ValueError(f"Non-reversible text mapping: {source.name} {address}")
        source_json = {"encoding": ENCODING}
        source_json.update({key: value.serialize() for key, value in script.script.items()})
        # Import legacy translations only when creating a new lang document.
        legacy_path = destination / f"{source.name}_kor.json"
        old_translation = (json.loads(legacy_path.read_text(encoding="utf-8"))
                           if legacy_path.exists() else source_json)
        info, lang = create_documents(source, source_json, old_translation, font)
        info_path = destination / f"{source.name}_info.json"
        lang_path = destination / f"{source.name}_lang.json"
        if info_path.exists() and json.loads(info_path.read_text(encoding="utf-8")) != info:
            raise ValueError(f"Existing info JSON differs: {info_path}")
        if lang_path.exists():
            existing = load_language(lang_path)
            if existing["source_info"] != lang["source_info"] or [
                (entry["id"], entry["original"]) for entry in existing["entries"]
            ] != [(entry["id"], entry["original"]) for entry in lang["entries"]]:
                raise ValueError(f"Existing lang source differs: {lang_path}")
        if not info_path.exists():
            write_json(info_path, info)
        if not lang_path.exists():
            write_json(lang_path, lang)
        row["entries"] = len(script.script)
        report.append(row)
    report_path = workspace / "reverse/briganty/script_audit.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", encoding="utf-8", newline="\r\n") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    selected = [row for row in report if "entries" in row]
    print(f"Created/checked {len(selected)} info/lang documents, {sum(row['entries'] for row in selected)} entries")
    print(f"Compression round-trip: {len(report)} SXT files")
    print("Edit *_lang.json; original text and translation are shown together")


if __name__ == "__main__":
    main()
