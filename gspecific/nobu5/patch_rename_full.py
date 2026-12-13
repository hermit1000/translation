"""Register full family/given-name input using the PK's two-stage rename flow.

Only JSON is written. The existing name-grant helper and 4096-byte stack survive.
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
from gspecific.nobu5.patch_name_grant import HEADER
from gspecific.nobu5.patch_name_grant import make_patches as grant_patches

HELPER = 0x5F790
HOOK = 0x10933
HOOK_END = 0x10945
DISPLAY = 0xFF44
DISPLAY_END = 0xFF74
SELECTED = 0x7196
BUFFER = 0xD1BA
PERSON_TABLE = 0xDA56
COPY = 0x947F
CLOSE = 0x2C189
FULL_NAME = 0xE8E2
INPUT = 0x10955


def helper_code():
    code = bytearray()
    segment = (HELPER - HEADER) // 16

    def far_call(target, callee_segment):
        offset = target - HEADER - callee_segment * 16
        assert 0 <= offset <= 0xFFFF
        return_ip = len(code) + 15
        code.extend(
            bytes.fromhex("0E5A81EA")
            + struct.pack("<H", segment - callee_segment)
            + b"\x0e\x68"
            + struct.pack("<H", return_ip)
            + b"\x52\x68"
            + struct.pack("<H", offset)
            + b"\xcb"
        )

    # Save the accepted family name (3 fullwidth characters / 7 bytes with NUL).
    code.extend(bytes.fromhex("538D47021E50BB") + struct.pack("<H", BUFFER) + bytes.fromhex("B80700"))
    far_call(COPY, 0)
    code.extend(bytes.fromhex("5B53"))
    far_call(CLOSE, 0x1F2E)
    code.extend(b"\xa1" + struct.pack("<H", SELECTED))
    far_call(DISPLAY, 0)
    code.extend(bytes.fromhex("B80300"))
    far_call(INPUT, 0)
    code.extend(bytes.fromhex("0AC07400"))
    branch = len(code) - 1
    # Given-name cancel bypasses the second write, retaining the existing name.
    code.extend(bytes.fromhex("5B8D47091E50BB") + struct.pack("<H", BUFFER) + bytes.fromhex("B80700"))
    far_call(COPY, 0)
    code.append(0xCB)
    cancel = len(code)
    code.extend(bytes.fromhex("5BCB"))
    code[branch] = cancel - (branch + 1)
    code.extend(b"NB5_RENAME_GIVEN_V1")
    return bytes(code)


def make_patches(source, expanded_size=None):
    assert source[HOOK:HOOK_END] == bytes.fromhex("8D47021E508D1EBAD1B80700900EE83B8BCB")
    assert source[DISPLAY : DISPLAY + 6] == bytes.fromhex("558BEC504040")
    assert source[COPY : COPY + 3] == bytes.fromhex("558BEC")
    assert source[CLOSE : CLOSE + 5] == bytes.fromhex("560EE8DD00")
    assert source[INPUT : INPUT + 6] == bytes.fromhex("558BEC83EC04")
    helper = helper_code()
    size = max(HELPER + len(helper), expanded_size or 0)
    # Existing 0x1100 initial SP provides >= 4096 bytes above both helpers.
    stack_top = HEADER + 0x5897 * 16 + 0x1100
    assert size + 4096 <= stack_top
    segment = (HELPER - HEADER) // 16
    hook = bytes.fromhex("0E5805") + struct.pack("<H", segment) + bytes.fromhex("50680000CB")
    hook += b"\x90" * (HOOK_END - HOOK - len(hook))
    redraw = bytearray(
        bytes.fromhex("568BF0D1E08BD88B9F") + struct.pack("<H", PERSON_TABLE) + bytes.fromhex("8BC60EE8")
    )
    displacement = FULL_NAME - (DISPLAY + len(redraw) + 2)
    redraw += struct.pack("<h", displacement) + bytes.fromhex("5ECB")
    redraw += b"\x90" * (DISPLAY_END - DISPLAY - len(redraw))
    return [
        *grant_patches(source, size)[:2],
        (DISPLAY, bytes(redraw), "PK full-name redraw after family/given-name edits"),
        (HOOK, hook, "PK two-stage rename: family then given name"),
        (HELPER, helper, "Full rename helper; given-name cancel keeps the existing given name"),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    w = args.workspace
    s = w / "script-pc98"
    source = (w / "jpn-pc98/MAIN.EXE").read_bytes()
    existing = json.loads((s / "MAIN.EXE_jpn.json").read_text("utf-8"))
    size = max(HELPER + len(helper_code()), expanded_source_size(source, existing))
    patches = make_patches(source, size)
    pending = {}
    for lang in ("jpn", "kor"):
        path = s / f"MAIN.EXE_{lang}.json"
        doc = json.loads(path.read_text("utf-8"))
        start, length = (int(x, 16) for x in doc["zero_padding"].split(":"))
        assert start == len(source) and start + length <= size
        doc["zero_padding"] = f"{start:X}:{size - start:X}"
        padded = source + bytes(size - len(source))
        for start, raw, note in patches:
            register_raw_patch(doc, start, padded[start : start + len(raw)] if lang == "jpn" else raw, note)
        pending[path] = doc
    backup = write_script_documents(pending, w, "full_rename")
    save(
        w / "full_rename_patch_report.json",
        dict(
            json_only=True,
            backup=str(backup),
            reference="PK MAIN.EXE 11442, 11E80, helper 66DF0-66E74",
            display=f"{DISPLAY:05X}",
            hook=f"{HOOK:05X}",
            helper=f"{HELPER:05X}",
            helper_bytes=len(helper_code()),
            expanded_size=size,
            stack_bytes_preserved=4096,
            cancel_behavior="Cancel first input: unchanged. Cancel second input: keep accepted family and existing given name.",
        ),
    )
    print("Registered full family/given-name rename and redraw patches. No game binaries written.")


if __name__ == "__main__":
    main()
