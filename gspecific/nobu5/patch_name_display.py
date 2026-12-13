"""Register PK-equivalent name-spacing fixes and replace untranslated clan glyphs."""

import argparse
import json
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path

from gspecific.nobu5.common import DEFAULT_WORKSPACE, ROOT
from gspecific.nobu5.common import save_json as save
from gspecific.nobu5.text_codec import encode_words
from module.font_table import FontTable
from write_script_auto import load_custom_words

PATCHES = ((0x9874, 0xBC, 0xBE), (0x9878, 0xBE, 0xC0), (0x987B, 3, 1), (0x9884, 0xBC, 0xBE))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    scripts = workspace / "script-pc98"
    source = (workspace / "jpn-pc98/MAIN.EXE").read_bytes()
    if source[0x986D:0x9872] != bytes.fromhex("3D0400751E"):
        raise ValueError("Unexpected four-byte name formatting branch")
    table = FontTable(ROOT / "font_table/font_table-kor-jin.json", scripts / "custom_char.json")
    words = load_custom_words(scripts, "kor")
    replacements = {
        "{長宗:초소}{我:카}{部:베}": "{초소}{|카}{|베}␀",
        "{香宗:코소}{我:카}{部:베}": "{|코}{|소}{|카}{|베}␀",
    }
    documents, originals, changes = {}, {}, []
    for path in sorted(scripts.glob("*_kor.json")):
        if path.name.startswith("custom_word"):
            continue
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        for address, value in list(document.items()):
            if "=" not in address or not isinstance(value, str) or value not in replacements:
                continue
            target = replacements[value]
            lo, hi = (int(v, 16) for v in address.split("="))
            if len(encode_words(target, words, table)) != hi - lo + 1:
                raise ValueError(f"Name replacement length mismatch: {path.name} {address}")
            originals.setdefault(path, path.read_bytes())
            document[address] = target
            changes.append(dict(file=path.name, address=address, before=value, after=target))
            documents[path] = document
    for language in ("jpn", "kor"):
        path = scripts / f"MAIN.EXE_{language}.json"
        document = documents.get(path)
        if document is None:
            document = json.loads(path.read_text(encoding="utf-8-sig"))
        originals.setdefault(path, path.read_bytes())
        for offset, before, after in PATCHES:
            if source[offset] != before:
                raise ValueError(f"Unexpected source byte at {offset:#x}")
            address = f"{offset:05X}={offset:05X}"
            byte = before if language == "jpn" else after
            value = f"0x:{byte:02X}#PK-style four-byte name spacing: move two spaces after the complete name"
            for other in document:
                if "=" not in other or other == address:
                    continue
                lo, hi = (int(v, 16) for v in other.split("="))
                if lo <= offset <= hi:
                    raise ValueError(f"Overlapping code patch: {path.name} {other}")
            if address in document and document[address] != value:
                raise ValueError(f"Existing spacing patch differs: {path.name} {address}")
            document[address] = value
        documents[path] = document
    backup = workspace / "backup" / ("name_display_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    for path in documents:
        if path.read_bytes() != originals[path]:
            raise ValueError(f"Concurrent file edit: {path}")
        backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup / path.name)
    for path, document in documents.items():
        metadata = {key: value for key, value in document.items() if "=" not in key}
        metadata.update(sorted((key, value) for key, value in document.items() if "=" in key))
        save(path, metadata)
    save(
        workspace / "name_display_report.json",
        dict(
            backup=str(backup),
            name_replacements=changes,
            files=dict(Counter(row["file"] for row in changes)),
            spacing_patches=[
                dict(address=f"{offset:05X}", before=f"{before:02X}", after=f"{after:02X}")
                for offset, before, after in PATCHES
            ],
            reference="PK MAIN.EXE A349/A34D/A350/A359; base routine 9859-9893",
            note="JSON only. Real routine emulation verifies that four-byte names remain contiguous, with the same two spaces appended. Other name lengths remain unchanged.",
        ),
    )
    print(f"Replaced {len(changes)} clan-name entries and registered four code-byte patches; no binaries built.")


if __name__ == "__main__":
    main()
