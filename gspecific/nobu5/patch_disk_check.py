"""Apply the PK-style disk-prompt bypass to the base-game disk-check wrapper."""

import argparse
import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path

from gspecific.nobu5.common import DEFAULT_WORKSPACE
from gspecific.nobu5.common import save_json as save

OFFSET = 0xFD6E
ORIGINAL = bytes.fromhex("558BEC83EC")
PATCH = bytes.fromhex("B001CA0400")  # mov al,1; retf 4
SIGNATURE = bytes.fromhex("558BEC83EC025053578BFAC646FF0190")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    source_path = workspace / "jpn-pc98/MAIN.EXE"
    source = source_path.read_bytes()
    if source[OFFSET : OFFSET + len(SIGNATURE)] != SIGNATURE or source[0xFE33:0xFE36] != bytes.fromhex("CA0400"):
        raise ValueError("Unexpected MAIN.EXE disk-check wrapper or far-return convention")
    address = "0FD6E=0FD72"
    comment = "Skip disk-swap validation for the complete mounted game directory; PK-style AL=1, RETF 4"
    documents = {}
    for language, value in (("jpn", ORIGINAL), ("kor", PATCH)):
        path = workspace / "script-pc98" / f"MAIN.EXE_{language}.json"
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        entry = f"0x:{value.hex().upper()}#{comment}"
        for key in document:
            if "=" not in key:
                continue
            lo, hi = (int(v, 16) for v in key.split("="))
            if lo < OFFSET + len(PATCH) and hi >= OFFSET and key != address:
                raise ValueError(f"Overlapping existing script entry: {path.name} {key}")
        if address in document and document[address] != entry:
            raise ValueError(f"Existing patch differs: {path.name} {address}")
        document[address] = entry
        metadata = {key: value for key, value in document.items() if "=" not in key}
        metadata.update(sorted((key, value) for key, value in document.items() if "=" in key))
        documents[path] = metadata
    binaries = {}
    for folder in ("kor-pc98", "kor-pc98-dosbox-x"):
        path = workspace / folder / "MAIN.EXE"
        if not path.is_file():
            continue
        before = path.read_bytes()
        if len(before) != len(source) or before[OFFSET : OFFSET + 5] not in (ORIGINAL, PATCH):
            raise ValueError(f"Unexpected executable version or patch bytes: {path}")
        after = before[:OFFSET] + PATCH + before[OFFSET + 5 :]
        binaries[path] = (before, after)
    backup = workspace / "backup" / ("disk_check_patch_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    for path in [*documents, *binaries]:
        destination = backup / path.relative_to(workspace)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
    for path, document in documents.items():
        save(path, document)
    rows = []
    for path, (before, after) in binaries.items():
        path.write_bytes(after)
        actual = path.read_bytes()
        assert actual == after and actual[:OFFSET] == before[:OFFSET] and actual[OFFSET + 5 :] == before[OFFSET + 5 :]
        rows.append(dict(file=str(path.relative_to(workspace)), before_sha256=sha(before), after_sha256=sha(actual)))
    assert source_path.read_bytes() == source
    save(
        workspace / "disk_check_patch_report.json",
        {
            "address": address,
            "original": ORIGINAL.hex().upper(),
            "patch": PATCH.hex().upper(),
            "source_sha256": sha(source),
            "backup": str(backup),
            "binaries": rows,
            "reference": "PK MAIN.EXE patch at 0x111F8 uses the same MOV AL,1 / RETF 4 stub",
            "scope": "Bypass disk-validation/prompt wrapper; preserve all other translated/image bytes",
            "runtime_validation": "Requires restarting the game; running process memory is unchanged",
        },
    )
    print(f"Updated 2 JSON files and {len(binaries)} executables; backup: {backup}")


if __name__ == "__main__":
    main()
