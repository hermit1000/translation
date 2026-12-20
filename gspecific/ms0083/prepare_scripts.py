"""Extract TP info/lang documents, preserving existing translations."""

import argparse
from pathlib import Path

from .common import DEFAULT_WORKSPACE, read_json, write_json
from .dialogue import create_documents, rebuild, validate_documents


def prepare(workspace):
    sources = sorted((workspace / "jpn-pc98/TALK").glob("*.TP"))
    if not sources:
        raise ValueError("No jpn-pc98/TALK/*.TP files found")
    pending = []
    total = 0
    for source in sources:
        name = "TALK/" + source.name
        raw = source.read_bytes()
        info, lang = create_documents(name, raw)
        if rebuild(name, raw, info, lang)[0] != raw:
            raise ValueError(f"Unchanged TP round-trip failed: {name}")
        total += len(lang["entries"])
        for folder in ("script_init-pc98", "script-pc98"):
            info_path = workspace / folder / "TALK" / (source.name + "_info.json")
            lang_path = workspace / folder / "TALK" / (source.name + "_lang.json")
            if info_path.exists() and read_json(info_path) != info:
                raise ValueError(f"Existing source metadata differs: {info_path}")
            if lang_path.exists():
                validate_documents(name, raw, info, read_json(lang_path))
            for path, document in ((info_path, info), (lang_path, lang)):
                if not path.exists():
                    pending.append((path, document))
    for path, document in pending:
        write_json(path, document)
    return dict(files=len(sources), entries=total, created_documents=len(pending))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    print(prepare(args.workspace.resolve()))


if __name__ == "__main__":
    main()
