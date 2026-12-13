"""Restore all three courtier names with PK-style family/given-name spacing.

Writes JSON only; the normal build places names above BSS, below reserved stack.
"""

import argparse
import json
import struct
from pathlib import Path

from gspecific.nobu5.common import (
    DEFAULT_WORKSPACE,
    ROOT,
    register_raw_patch,
    write_script_documents,
)
from gspecific.nobu5.common import save_json as save
from gspecific.nobu5.patch_name_grant import HEADER
from gspecific.nobu5.patch_name_grant import make_patches as header_patches
from gspecific.nobu5.text_codec import encode_words
from module.font_table import FontTable
from write_script_auto import load_custom_words

STORAGE = 0x5F820
POINTERS = 0x5B15A
DS_FILE = 0x51930
NAMES = (
    ("山科言継", "{|야}{|마}{|시}{|나}|_{|토}{|키}{|츠}{|구}"),
    ("近衛前久", "{|코}{|노}{|에}|_{|사}{|키}{|히}{|사}"),
    ("菊亭晴季", "{|키}{|쿠}{|테}{|이}|_{하루}{스에}"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    w = args.workspace
    s = w / "script-pc98"
    root = ROOT
    source = (w / "jpn-pc98/MAIN.EXE").read_bytes()
    assert source[POINTERS : POINTERS + 6] == struct.pack("<3H", 0x980E, 0x9817, 0x9820)
    t = FontTable(root / "font_table/font_table-kor-jin.json", s / "custom_char.json")
    words = load_custom_words(s, "kor")
    data = bytearray()
    addresses = []
    entries = []
    for original, translated in NAMES:
        address = STORAGE + len(data)
        addresses.append(address - DS_FILE)
        encoded = encode_words(translated, words, t)
        assert encoded.count(b" ") == 1 and b"\0" not in encoded
        data += encoded + b"\0"
        entries.append(dict(jpn=original, kor=translated, offset=f"{address:05X}", bytes=len(encoded) + 1))
    assert len(data) == 29
    size = STORAGE + len(data)
    assert size + 4096 <= HEADER + 0x5897 * 16 + 0x1100
    pointers = struct.pack("<3H", *addresses)
    patches = header_patches(source, size)[:2] + [
        (POINTERS, pointers, "PK-style spaced courtier name pointers; portrait IDs unchanged")
    ]
    pending = {}
    for lang in ("jpn", "kor"):
        p = s / f"MAIN.EXE_{lang}.json"
        doc = json.loads(p.read_text("utf-8"))
        if doc.get("zero_padding"):
            start, length = (int(x, 16) for x in doc["zero_padding"].split(":"))
            assert start == len(source) and start + length <= size
        doc["zero_padding"] = f"{len(source):X}:{size - len(source):X}"
        padded = source + bytes(size - len(source))
        for start, raw, note in patches + [(STORAGE, bytes(data), "Courtier names: Yamashina, Konoe, Kikutei")]:
            register_raw_patch(doc, start, padded[start : start + len(raw)] if lang == "jpn" else raw, note)
        # Retain an explicit source-backed pair at the previously omitted original
        # Yamashina slot too. The UI now uses the spaced relocated names above.
        key = "5B13E=5B145"
        original = NAMES[0][0]
        assert source[0x5B13E:0x5B146] == original.encode("cp932")
        doc[key] = original if lang == "jpn" else NAMES[0][1].replace("|_", "")
        assert len(encode_words(NAMES[0][1].replace("|_", ""), words, t)) == 8
        pending[p] = doc
    backup = write_script_documents(pending, w, "courtier_names")
    save(
        w / "courtier_name_patch_report.json",
        dict(
            json_only=True,
            backup=str(backup),
            entries=entries,
            pointer_table=f"{POINTERS:05X}",
            storage=f"{STORAGE:05X}",
            expanded_size=size,
            reference="PK 6366A-6368B spaced names and 6365E-63663 pointers",
            portraits_unchanged=True,
            stack_bytes_preserved=4096,
        ),
    )
    print("Registered three spaced courtier names and updated their pointer table. No binaries built.")


if __name__ == "__main__":
    main()
