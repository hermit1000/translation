"""Shared paths, JSON I/O and script patch registration for base Haouden."""

import json
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WORKSPACE = ROOT.parent / "workspace6"
DEFAULT_PK_WORKSPACE = ROOT.parent / "workspace5"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_json(path, value, *, indent=4):
    """Write the project's UTF-8/CRLF JSON format."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\r\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=indent)
        stream.write("\n")


def sorted_script(document):
    """Keep metadata first and script addresses in their original address order."""
    result = {key: value for key, value in document.items() if "=" not in key}
    result.update(sorted((key, value) for key, value in document.items() if "=" in key))
    return result


def decoded_binary(path, document):
    raw = path.read_bytes()
    encoding = document.get("encoding", "")
    if encoding.startswith("xor:"):
        key = int(encoding.split(":")[1], 0)
        return bytes(value ^ key for value in raw)
    return raw


def expanded_source_size(source, document):
    """Read zero_padding without dropping space reserved by another patch."""
    if not document.get("zero_padding"):
        return len(source)
    start, length = (int(value, 16) for value in document["zero_padding"].split(":"))
    if start != len(source) or length < 0:
        raise ValueError("Source length does not match zero_padding")
    return start + length


def register_raw_patch(document, start, raw, note):
    """Register one raw byte range, rejecting overlap with other script entries."""
    if not raw:
        raise ValueError("Empty patch")
    end = start + len(raw) - 1
    address = f"{start:05X}={end:05X}"
    for other in document:
        if "=" not in other or other == address:
            continue
        lo, hi = (int(value, 16) for value in other.split("="))
        if start <= hi and lo <= end:
            raise ValueError(f"Overlapping patch: {other}")
    document[address] = "0x:" + raw.hex().upper() + "# " + note


def write_script_documents(documents, workspace, prefix, *, originals=None):
    """Check concurrent edits, back up every input, then save sorted scripts."""
    if originals is not None:
        for path in documents:
            if path.read_bytes() != originals[path]:
                raise ValueError(f"Concurrent file edit: {path}")
    backup = workspace / "backup" / (prefix + "_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    backup.mkdir(parents=True)
    for path in documents:
        shutil.copy2(path, backup / path.name)
    for path, document in documents.items():
        save_json(path, sorted_script(document))
    return backup
