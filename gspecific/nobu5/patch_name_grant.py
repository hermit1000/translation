"""Register PK-equivalent leading-space handling for one-character name grants.

JSON only: the normal writer expands MAIN using source zero_padding metadata.
"""

import argparse
import json
import struct
from pathlib import Path

from gspecific.nobu5.common import (
    DEFAULT_WORKSPACE,
    expanded_source_size,
    register_raw_patch,
    write_script_documents,
)
from gspecific.nobu5.common import save_json as save

HEADER = 0x6E00
CODE_SEGMENT = 0x1F2E
HOOK = 0x28655
RETURN = 0x28664
HELPER = 0x5F770
ORIGINAL = bytes.fromhex("8B364ECD83C6098BFB83C7098D5EF8")
HELPER_CODE = bytes.fromhex("8B364ECD83C609803C207501468BFB83C709803D207501478D5EF8CB")


def make_patches(source, expanded_size=None):
    assert source[HOOK:RETURN] == ORIGINAL
    assert struct.unpack_from("<H", source, 0x10)[0] == 0x1000
    assert source[0x7487:0x748D] == bytes.fromhex("BF42CAB940DE")
    ds = 0x4AB3
    # The startup REP STOSB clears [CA42, DE40), immediately before helper.
    assert HEADER + ds * 16 + 0xDE40 == HELPER
    assert len(HELPER_CODE) < 0x100
    helper_segment = (HELPER - HEADER) // 16
    delta = helper_segment - CODE_SEGMENT
    return_ip = RETURN - (HEADER + CODE_SEGMENT * 16)
    # Synthetic far call uses current CS, so no new MZ relocation is needed.
    hook = (
        b"\x0e\x68"
        + struct.pack("<H", return_ip)
        + b"\x0e\x5a\x81\xc2"
        + struct.pack("<H", delta)
        + bytes.fromhex("526A00CB90")
    )
    assert len(hook) == RETURN - HOOK
    size = max(HELPER + len(HELPER_CODE), expanded_size or 0)
    pages = (size + 511) // 512
    return [
        (2, struct.pack("<HH", size % 512, pages), "MZ size including name-grant helper"),
        (0x10, struct.pack("<H", 0x1100), "Reserve helper below the original 4096-byte stack"),
        (HOOK, hook, "PK name grant: skip leading halfwidth space in donor and recipient names"),
        (HELPER, HELPER_CODE, "Name-grant helper: initialize SI/DI after optional single leading space"),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    w = args.workspace
    s = w / "script-pc98"
    source = (w / "jpn-pc98/MAIN.EXE").read_bytes()
    existing = json.loads((s / "MAIN.EXE_jpn.json").read_text("utf-8"))
    size = max(HELPER + len(HELPER_CODE), expanded_source_size(source, existing))
    patches = make_patches(source, size)
    padding = f"{len(source):X}:{size - len(source):X}"
    pending = {}
    for lang in ("jpn", "kor"):
        path = s / f"MAIN.EXE_{lang}.json"
        doc = json.loads(path.read_text("utf-8"))
        if doc.get("zero_padding") not in (None, padding):
            raise ValueError("Existing expansion conflicts")
        doc["zero_padding"] = padding
        for start, raw, note in patches:
            original = (source + bytes(size - len(source)))[start : start + len(raw)]
            register_raw_patch(doc, start, original if lang == "jpn" else raw, note)
        pending[path] = doc
    backup = write_script_documents(pending, w, "name_grant_patch")
    save(
        w / "name_grant_patch_report.json",
        dict(
            json_only=True,
            backup=str(backup),
            reference="PK MAIN.EXE 2E415 hook and 66EAA helper; identical donor/recipient leading-space rule",
            hook=f"{HOOK:05X}",
            helper=f"{HELPER:05X}",
            helper_bytes=len(HELPER_CODE),
            expanded_size=size,
            original_size=len(source),
            stack_bytes_preserved=4096,
        ),
    )
    print("Registered name-grant helper, MZ size/SP and expansion in both MAIN JSON files. No game binaries written.")


if __name__ == "__main__":
    main()
