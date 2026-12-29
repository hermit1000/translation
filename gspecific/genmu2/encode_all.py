"""Build GENMU II dialogue, edited E16 images, and BB.EXE strings together."""
import argparse
import json
import os
from pathlib import Path

from gspecific.genmu.encode_dialogue import encode_korean
from gspecific.genmu.encode_images import replacements_for
from gspecific.genmu.extract_assets import members
from gspecific.genmu.nsx import rebuild
from gspecific.genmu2 import encode_dialogue


def encode_exe(workspace):
    source = (workspace / "jpn-pc98/BB.EXE").read_bytes()
    doc = json.loads((workspace / "script-pc98/BB.EXE_lang.json").read_text(encoding="utf-8"))
    if doc.get("format") != "genmu2-exe-lang-v1" or doc.get("source") != "BB.EXE":
        raise ValueError("Invalid BB.EXE document")
    output = bytearray(source)
    previous_end = 0
    for row in sorted(doc["entries"], key=lambda item: item["offset"]):
        start, size = row["offset"], row["size"]
        if row["id"] != f"{start:06X}" or start < previous_end:
            raise ValueError(f"Invalid or overlapping EXE entry: {row['id']}")
        previous_end = start + size
        if source[start:previous_end] != row["original"].encode("cp932") + b"\0":
            raise ValueError(f"Source mismatch: {row['id']}")
        if not row.get("translation"):
            continue
        encoded = encode_korean(row["translation"]) + b"\0"
        if len(encoded) > size:
            raise ValueError(f"EXE translation exceeds slot: {row['id']} ({len(encoded)}>{size})")
        output[start:previous_end] = encoded.ljust(size, b"\0")
    return bytes(output)


def write_verified(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_bytes(content)
    if temp.read_bytes() != content:
        raise ValueError(f"Write verification failed: {path}")
    os.replace(temp, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    workspace = args.workspace
    # Stage dialogue first, then rebuild from that archive with edited images.
    # The dialogue encoder validates the source entries and font mapping.
    staged = encode_dialogue.main_for_workspace(workspace, check=True)
    results = {}
    for number in range(1, 5):
        archive = f"BB{number}.NSX"
        original = (workspace / "jpn-pc98" / archive).read_bytes()
        edits = replacements_for(workspace, archive)
        base = staged if number == 1 else original
        result = rebuild(base, edits) if edits else base
        results[archive] = result
        print(f"{archive}: {len(edits)} edited images")
    results["BB.EXE"] = encode_exe(workspace)
    if args.check:
        print("All inputs validated; no files written")
        return
    for name, content in results.items():
        destination = workspace / "kor-pc98" / name
        write_verified(destination, content)
        if name.endswith(".NSX"):
            entries = members(destination)
            if not entries:
                raise ValueError(f"Empty NSX: {name}")
        dosbox = workspace / "kor-pc98-dosbox-x" / name
        if dosbox.parent.is_dir():
            write_verified(dosbox, content)
        print(f"Wrote and copied {name}")


if __name__ == "__main__":
    main()
