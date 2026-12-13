"""Port PK Hangul input candidate ranges and full-width selection to base MAIN JSON."""

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

from gspecific.nobu5.common import DEFAULT_PK_WORKSPACE, DEFAULT_WORKSPACE
from gspecific.nobu5.common import save_json as save


def relative_call(address, target):
    return b"\xe8" + ((target - address - 3) & 0xFFFF).to_bytes(2, "little")


def make_patches(source, pk_source, pk_translation):
    if source[0x41740:0x41808] != pk_source[0x47AA0:0x47B68]:
        raise ValueError("Base/PK original input range tables differ")
    patches = []
    for pk_address in ("47AA0=47AA1", "47AA2=47AFA", "47AFB=47B03", "47B04=47B07", "47B08=47B5C", "47B5D=47B67"):
        lo, hi = (int(value, 16) for value in pk_address.split("="))
        start = lo - 0x6360
        target = bytes.fromhex(pk_translation[pk_address][3:].split("#")[0])
        if len(target) != hi - lo + 1:
            raise ValueError("PK range-table patch length differs")
        patches.append((start, source[start : start + len(target)], target, "PK Hangul input range table"))
    # Base has one fewer byte than PK in this block. Use an equivalent four-byte
    # width helper: INC AX; AND AL,FE; RET. The original width routine returns
    # only 1, 2 or 4; this converts those to 2, 2 or 4 respectively.
    start = 0x106F8
    expected = bytes.fromhex("8D84B10050B8068350900EE875805B5B")
    if source[start : start + len(expected)] != expected:
        raise ValueError("Unexpected base representative-character drawing code")
    target = b"\x8b\xc6\x0e" + relative_call(start + 3, 0xFFFA)
    target += b"\x0e" + relative_call(start + 7, 0xFFB6)
    target += bytes.fromhex("EB044024FEC3")
    assert len(target) == len(expected) == 16
    patches.append((start, expected, target, "Draw category representatives as full-width Hangul; local width helper"))
    start = 0x1008A
    expected = bytes.fromhex("B8100050B80601500EE872FF8BD8A1FC738B16FE73900EE8A2AA")
    if source[start : start + len(expected)] != expected:
        raise ValueError("Unexpected base input cursor code")
    # PUSH imm16/imm8 preserves the same stack arguments and frees three bytes.
    target = bytes.fromhex("6A106806010E") + relative_call(start + 6, 0x10008)
    target += relative_call(start + 9, 0x10704)
    target += bytes.fromhex("93A1FC738B16FE730E") + relative_call(start + 21, 0xAB46) + b"\x90\x90"
    assert len(target) == len(expected) == 26
    patches.append((start, expected, target, "Full-width representative cursor; retain other cursor widths"))
    start = 0x10719
    expected = bytes.fromhex("8D1E0983900EE84280")
    if source[start : start + len(expected)] != expected:
        raise ValueError("Unexpected base final input category label")
    target = bytes.fromhex("B8C294900E") + relative_call(start + 5, 0xFFB6) + b"\x90"
    assert len(target) == len(expected) == 9
    patches.append((start, expected, target, "Full-width final category label: hu"))
    for start, before, after, label in (
        (0x103E9, 0x08, 0x10, "Allow the full 16-pixel category mouse hitbox"),
        (0x103FF, 0x88, 0x90, "Include the right half of the final category column"),
    ):
        if source[start] != before:
            raise ValueError(f"Unexpected mouse-selection byte at {start:#x}")
        patches.append((start, bytes([before]), bytes([after]), label))
    return patches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--pk-workspace", type=Path, default=DEFAULT_PK_WORKSPACE)
    args = parser.parse_args()
    workspace, pk = args.workspace.resolve(), args.pk_workspace.resolve()
    source = (workspace / "jpn-pc98/MAIN.EXE").read_bytes()
    pk_source = (pk / "jpn-pc98/MAIN.EXE").read_bytes()
    pk_translation = json.loads((pk / "script-pc98/MAIN.EXE_kor.json").read_text(encoding="utf-8-sig"))
    patches = make_patches(source, pk_source, pk_translation)
    documents, originals = {}, {}
    for language in ("jpn", "kor"):
        path = workspace / "script-pc98" / f"MAIN.EXE_{language}.json"
        originals[path] = path.read_bytes()
        document = json.loads(originals[path].decode("utf-8-sig"))
        for start, before, after, label in patches:
            address = f"{start:05X}={start + len(before) - 1:05X}"
            for other in document:
                if "=" not in other or other == address:
                    continue
                lo, hi = (int(value, 16) for value in other.split("="))
                if start <= hi and start + len(before) > lo:
                    raise ValueError(f"Existing script overlaps input patch: {other}")
            code = before if language == "jpn" else after
            value = f"0x:{code.hex().upper()}#{label}"
            if address in document and document[address] != value:
                raise ValueError(f"Existing patch differs at {address}")
            document[address] = value
        documents[path] = document
    backup = workspace / "backup" / ("input_candidates_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    for path in documents:
        if path.read_bytes() != originals[path]:
            raise ValueError(f"Concurrent edit: {path}")
        backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup / path.name)
    for path, document in documents.items():
        metadata = {key: value for key, value in document.items() if "=" not in key}
        metadata.update(sorted((key, value) for key, value in document.items() if "=" in key))
        save(path, metadata)
    save(
        workspace / "input_candidates_report.json",
        dict(
            backup=str(backup),
            patches=[
                dict(
                    address=f"{start:05X}={start + len(before) - 1:05X}",
                    original=before.hex().upper(),
                    replacement=after.hex().upper(),
                    description=label,
                )
                for start, before, after, label in patches
            ],
            scope="PK-equivalent candidate ranges, category labels, cursor and mouse hitboxes. JSON only; no binaries built.",
        ),
    )
    print(f"Registered {len(patches)} patches in jpn/kor JSON; no binaries built.")


if __name__ == "__main__":
    main()
