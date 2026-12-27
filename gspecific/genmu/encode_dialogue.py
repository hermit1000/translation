"""Encode edited GENMU language JSON into NSX and fixed-size EXE slots."""

import argparse
import json
import re
import shutil
from pathlib import Path

from gspecific.genmu.extract_assets import DEFAULT_WORKSPACE, TEXT_NAMES, members
from gspecific.genmu.nsx import rebuild


PRINTF = re.compile(r"%(?:[-+ #0]*\d*(?:\.\d+)?[hlL]?[diuoxXfFeEgGcsnp]|%)")
FONT_TABLE = Path(__file__).resolve().parents[2] / "font_table" / "font_table-kor-jin.json"
CHAR_CODES = {char: bytes.fromhex(code) for code, char in
              json.loads(FONT_TABLE.read_text(encoding="utf-8")).items()}
ALIASES = {"·": "・", "／": "/"}


def encode_korean(text: str) -> bytes:
    result = bytearray()
    for char in text:
        if ord(char) < 128:
            result.extend(char.encode("ascii"))
        else:
            mapped = ALIASES.get(char, char)
            if mapped not in CHAR_CODES:
                raise ValueError(f"Character missing from Korean font table: {char!r}")
            result.extend(CHAR_CODES[mapped])
    return bytes(result)


def encode_dat(workspace: Path, archive: str) -> dict[str, bytes]:
    original = members(workspace / "jpn-pc98" / archive)
    replacements = {}
    for name in sorted(TEXT_NAMES & original.keys()):
        path = workspace / "script-pc98" / f"{archive}__{name}_lang.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        offset, raw = original[name]
        entry = doc["entries"][0]
        if (doc.get("format") != "genmu-nsx-lang-v1" or doc.get("archive") != archive
                or doc.get("member") != name or doc.get("offset") != offset
                or doc.get("size") != len(raw) or entry.get("id") != "text"
                or entry.get("source_original", entry["original"]).encode("cp932") + b"\0" != raw):
            raise ValueError(f"Source mismatch: {path}")
        translated = entry["translation"] or entry["original"]
        if PRINTF.findall(translated) != PRINTF.findall(
            entry.get("source_original", entry["original"])
        ):
            raise ValueError(f"Format placeholder changed: {path}")
        text = translated.replace("\r\n", "\n")
        if "\0" in text or "\r" in text:
            raise ValueError(f"Invalid control character: {path}")
        encoded = encode_korean(text) + b"\0"
        if encoded != raw:
            replacements[name] = encoded
    return replacements


def encode_exe(workspace: Path) -> bytes:
    source = (workspace / "jpn-pc98" / "GENM.EXE").read_bytes()
    doc = json.loads((workspace / "script-pc98" / "GENM.EXE_lang.json").read_text(encoding="utf-8"))
    if doc.get("format") != "genmu-exe-lang-v1" or doc.get("source") != "GENM.EXE":
        raise ValueError("Invalid EXE language document")
    result = bytearray(source)
    occupied = set()
    for entry in doc["entries"]:
        start, size = entry["offset"], entry["size"]
        if entry["id"] != f"{start:06X}" or start < 0 or start + size > len(source):
            raise ValueError(f"Invalid EXE offset: {entry['id']}")
        if any(i in occupied for i in range(start, start + size)):
            raise ValueError(f"Overlapping EXE entry: {entry['id']}")
        occupied.update(range(start, start + size))
        raw = entry["original"].encode("cp932") + b"\0"
        if len(raw) != size or source[start:start + size] != raw:
            raise ValueError(f"EXE source mismatch: {entry['id']}")
        translated = entry["translation"]
        if not translated:
            continue
        if PRINTF.findall(translated) != PRINTF.findall(entry["original"]):
            raise ValueError(f"EXE placeholder changed: {entry['id']}")
        encoded = encode_korean(translated.replace("\r\n", "\n")) + b"\0"
        if len(encoded) > size:
            raise ValueError(f"EXE text exceeds {size} bytes: {entry['id']}")
        result[start:start + size] = encoded.ljust(size, b"\0")
    return bytes(result)


def main():
    from gspecific.genmu.encode_images import replacements_for

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    workspace = parser.parse_args().workspace
    output = workspace / "kor-pc98"
    output.mkdir(exist_ok=True)
    results = {}
    for archive in ("GENM1.NSX", "GENM2.NSX"):
        source = (workspace / "jpn-pc98" / archive).read_bytes()
        replacements = encode_dat(workspace, archive)
        image_changes = replacements_for(workspace, archive)
        replacements.update(image_changes)
        print(f"{archive}: {len(image_changes)} edited images")
        rebuilt = rebuild(source, replacements)
        results[archive] = rebuilt
        print(archive, len(rebuilt))
    result = encode_exe(workspace)
    results["GENM.EXE"] = result
    for name, data in results.items():
        (output / name).write_bytes(data)
    print("GENM.EXE", len(result))
    runtime = workspace / "kor-pc98-dosbox-x"
    runtime.mkdir(exist_ok=True)
    for name, data in results.items():
        target = runtime / name
        shutil.copyfile(output / name, target)
        if target.read_bytes() != data:
            raise ValueError(f"Runtime copy verification failed: {target}")
        print(f"Copied and verified: {target}")


if __name__ == "__main__":
    main()
