"""Extract Raidy HD/CD scripts into info/lang JSON pairs; preserve edits."""

import argparse
import json
from pathlib import Path

from gspecific.raidy.scripts import DEFAULT_WORKSPACE, create_documents, write_json


def prepare(workspace, edition):
    suffix = "-cd" if edition == "cd" else ""
    archive_name = "ZSD" if edition == "cd" else "ZSD00"
    executable_name = "ZVA21.EXE" if edition == "cd" else "ZVA.EXE"
    source = workspace / f"jpn-pc98{suffix}"
    info, lang, report = create_documents((source / archive_name).read_bytes(),
                                          (source / executable_name).read_bytes(), edition)
    info["source"] = f"jpn-pc98{suffix}/{archive_name}"
    info["executable"] = f"jpn-pc98{suffix}/{executable_name}"
    lang["source"] = info["source"]
    output = workspace / f"script-pc98{suffix}"
    documents = [(output / f"{archive_name}_info.json", info),
                 (output / f"{archive_name}_lang.json", lang)]
    for path, document in documents:
        if path.exists():
            old = json.loads(path.read_text(encoding="utf-8-sig"))
            comparison = json.loads(json.dumps(old))
            if path.name.endswith("_lang.json"):
                for entry in comparison["entries"]:
                    entry["translation"] = ""
            if comparison != document:
                raise ValueError(f"Existing document differs; refusing overwrite: {path}")
    for path, document in documents:
        if not path.exists():
            write_json(path, document)
    write_json(workspace / "reverse" / "raidy" / edition / "extraction_validation.json", report)
    print(f"{edition}: {report['entries']} entries, {report['members']} members -> {output}")
    return report


def main(default_edition="both"):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--edition", choices=("hd", "cd", "both"), default=default_edition)
    args = parser.parse_args()
    for edition in (("hd", "cd") if args.edition == "both" else (args.edition,)):
        prepare(args.workspace.resolve(), edition)


if __name__ == "__main__":
    main()
