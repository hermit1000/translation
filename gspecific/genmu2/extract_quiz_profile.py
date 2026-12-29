"""Extract GENMU II quiz and profile text without changing source files."""
import argparse
import json
import re
import struct
from pathlib import Path

from gspecific.genmu.extract_assets import members, write_json

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    root = parser.parse_args().workspace
    for name, (base, data) in members(root / "jpn-pc98/BB1.NSX").items():
        if not (name.startswith(("QUIZ", "SPQUIZ")) or name == "PROFILE.DEF"):
            continue
        entries = []

        def add(start, end, **metadata):
            raw = data[start:end]
            text = raw.decode("cp932")
            assert text.encode("cp932") == raw
            entries.append(dict(id=f"{len(entries):04d}", offset=start,
                                size=len(raw), original=text, translation="", **metadata))

        if name == "PROFILE.DEF":
            # Quoted descriptions may span lines; names and measurements are unquoted.
            for m in re.finditer(rb'"([^\"]*)"|([^\r\n\x1a]+)', data):
                if m.group(1) is not None:
                    add(m.start(1), m.end(1), role="description")
                elif m.group(2).strip() not in (b"*", b"+"):
                    add(m.start(2), m.end(2), role="profile")
        elif name == "SPQUIZ2.DAT":
            assert data == b"\x02\x00\x01\x00"  # Numeric data only, no text.
        else:
            count = struct.unpack_from("<H", data)[0]
            offsets = list(struct.unpack_from(f"<{count}I", data, 2))
            assert offsets[0] == 2 + count * 4
            assert offsets == sorted(set(offsets))
            for q, start in enumerate(offsets):
                end = offsets[q + 1] if q + 1 < count else len(data)
                special = name.startswith("SP")
                pos = start + int(special)
                fields = 3 if name == "SPQUIZ1.DAT" else 1 if special else 5
                for field in range(fields):
                    stop = data.index(b"\0", pos, end)
                    role = "choice" if name == "SPQUIZ1.DAT" else "question" if field == 0 else "choice"
                    add(pos, stop, question=q, field=field, role=role)
                    pos = stop + 1
                assert pos == end or (name == "SPQUIZ1.DAT" and q == count - 1 and data[pos:] == b"\x02\x02\x02")
        out = root / "script-pc98" / f"BB1.NSX__{name}_lang.json"
        doc = dict(format="genmu2-nsx-lang-v1", archive="BB1.NSX", member=name,
                   offset=base, size=len(data), encoding="cp932", entries=entries)
        if out.exists():
            old = json.loads(out.read_text(encoding="utf-8"))
            expected = {key: old.get(key) for key in doc if key != "entries"}
            expected["entries"] = [
                {key: ("" if key == "translation" else previous.get(key)) for key in current}
                for previous, current in zip(old["entries"], entries)
            ]
            assert len(old["entries"]) == len(entries) and expected == doc, f"Existing source differs: {out}"
        else:
            write_json(out, doc)
        print(f"{name}: {len(entries)} entries (byte round-trip verified)")


if __name__ == "__main__":
    main()
