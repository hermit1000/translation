"""Workspace paths and UTF-8/CRLF document helpers."""

import json
from pathlib import Path
import shutil

CODE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WORKSPACE = Path("C:/work_han/workspace1")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, document):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\r\n") as stream:
        stream.write(json.dumps(document, ensure_ascii=False, indent=2) + "\n")


def write_outputs(workspace, outputs):
    """Write the validated batch and copy each saved file into the runtime tree."""
    copied = 0
    for relative, data in outputs:
        target = workspace / "kor-pc98" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        runtime = workspace / "kor-pc98-dosbox-x" / relative
        runtime.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, runtime)
        copied += 1
    return copied
