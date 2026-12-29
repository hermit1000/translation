"""Extract CP932 dialogue and UI strings from GENMU II BB.EXE."""
import argparse
import json
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    workspace = parser.parse_args().workspace
    data = (workspace / "jpn-pc98/BB.EXE").read_bytes()
    entries = []
    for match in re.finditer(rb'[\x20-\x7e\x80-\xff\n\r\t]{5,}\x00', data):
        raw = match.group()[:-1]
        try:
            original = raw.decode("cp932")
        except UnicodeDecodeError:
            continue
        if sum("\u3040" <= char <= "\u30ff" for char in original) < 2:
            continue
        if original.encode("cp932") != raw:
            continue
        start = match.start()
        entries.append(dict(id=f"{start:06X}", offset=start, size=len(raw) + 1,
                            original=original, translation=""))
    output = workspace / "script-pc98/BB.EXE_lang.json"
    known = {row["offset"] for row in entries}
    for start in (0xFFFE, 0x114C4, 0x12143, 0x117E4, 0x117E9, 0x117F2, 0x117F9, 0x118BC, 0x118C1, 0x118CA, 0x118D1, 0x11812, 0x1182C, 0x11853, 0x1186E):
        if start not in known:
            end = data.index(0, start)
            entries.append(dict(id=f"{start:06X}", offset=start, size=end-start+1,
                                original=data[start:end].decode("cp932"), translation=""))
    entries.sort(key=lambda row: row["offset"])
    document = dict(format="genmu2-exe-lang-v1", source="BB.EXE",
                    encoding="cp932", entries=entries)
    if output.exists():
        old = json.loads(output.read_text(encoding="utf-8"))
        previous = {row["id"]: row for row in old["entries"]}
        if set(previous) != {row["id"] for row in entries}:
            raise ValueError("EXE string inventory changed")
        for row in entries:
            before = previous[row["id"]]
            if row["original"] != before["original"] or row["size"] != before["size"]:
                raise ValueError(f"Source changed at {row['id']}")
            row["translation"] = before["translation"]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Extracted {len(entries)} BB.EXE strings to {output}")


if __name__ == "__main__":
    main()
