"""Inspect Crusher Joe DAG/GKL script structure without modifying game files."""

import argparse
import json
from pathlib import Path


def labels(data):
    count = int.from_bytes(data[:2], "little")
    pos = 2
    result = []
    while pos < len(data):
        offset = int.from_bytes(data[pos:pos + 4], "little")
        end = data.index(0, pos + 4)
        name = data[pos + 4:end].decode("ascii")
        result.append((name, offset))
        pos = end + 1
    if len(result) not in (count, count + 1):
        raise ValueError("GKL entry count mismatch")
    return result


def inspect(root):
    results = []
    for dag in sorted(root.glob("*.DAG")):
        raw = dag.read_bytes()
        decoded = bytes(value ^ 0xD9 for value in raw)
        gkl = dag.with_suffix(".GKL")
        entries = labels(gkl.read_bytes())
        for name, offset in entries:
            if offset >= len(raw):
                raise ValueError(f"{gkl.name}: {name} points past DAG")
        results.append(dict(file=dag.name, bytes=len(raw), labels=len(entries),
                            dialogue_markers=decoded.count(b"\\n\r\n"),
                            pages=decoded.count(b"\\p\r\n")))
    if not results:
        raise ValueError("No DAG files found")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    rows = inspect(args.source)
    print(json.dumps(dict(files=len(rows), labels=sum(x["labels"] for x in rows),
                          dialogue_markers=sum(x["dialogue_markers"] for x in rows),
                          pages=sum(x["pages"] for x in rows), details=rows),
                     ensure_ascii=False, indent=2))
