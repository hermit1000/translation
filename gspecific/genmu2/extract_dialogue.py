"""Extract GENMU II dialogue, using the reference NSX reader."""
import argparse
import json
import re
from pathlib import Path

from gspecific.genmu.extract_assets import members, write_json


def dialogue_matches(data):
    # Only a quote at the end of the record terminates dialogue. Literal
    # embedded ASCII quotes (for example "welcome ") belong to the text.
    return re.finditer(rb'^(?:[SC] )?"(.*?)"\r?$', data, re.M | re.S)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    workspace = parser.parse_args().workspace
    archive = "BB1.NSX"
    source = members(workspace / "jpn-pc98" / archive)
    total = 0
    for name in ("CHRINT.DEF", "VISUAL.DEF"):
        archive_offset, data = source[name]
        entries = []
        for match in dialogue_matches(data):
            raw = match.group(1)
            original = raw.decode("cp932")
            assert original.encode("cp932") == raw
            entries.append({"id": f"{len(entries):04d}",
                            "offset": match.start(1), "size": len(raw),
                            "original": original, "translation": ""})
        assert entries
        document = {"format": "genmu2-nsx-lang-v1", "archive": archive,
                    "member": name, "offset": archive_offset,
                    "size": len(data), "encoding": "cp932", "entries": entries}
        output = workspace / "script-pc98" / f"{archive}__{name}_lang.json"
        if output.exists():
            existing = json.loads(output.read_text(encoding="utf-8"))
            previous = {e["offset"]: e for e in existing["entries"]}
            assert len(previous) == len(existing["entries"])
            assert len({e["id"] for e in existing["entries"]}) == len(existing["entries"])
            # Historical merged records retained their original IDs. Keep
            # those IDs while validating the actual source span and text.
            for entry in entries:
                if entry["offset"] in previous:
                    entry["id"] = previous[entry["offset"]]["id"]
            expected = {key: existing.get(key) for key in document if key != "entries"}
            keys = entries[0].keys()
            expected["entries"] = [{key: ("" if key == "translation" else e.get(key)) for key in keys} for e in existing["entries"]]
            assert expected == document, f"Existing source differs: {output}"
        else:
            write_json(output, document)
        saved = json.loads(output.read_text(encoding="utf-8"))
        for entry in saved["entries"]:
            assert entry["original"].encode("cp932") == data[entry["offset"]:entry["offset"] + entry["size"]]
        total += len(entries)
        print(f"{name}: {len(entries)} entries")
    print(f"Verified {total} dialogue entries")


if __name__ == "__main__":
    main()
