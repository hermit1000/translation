"""Build a single-directory HDD runtime from the two extracted disks."""

import argparse
import hashlib
import json
from pathlib import Path

from gspecific.duellist.prepare_scripts import DEFAULT_WORKSPACE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    source = workspace / "jpn-pc98"
    runtime = workspace / "kor-pc98-dosbox-x"
    # The original open routine (EXE file offset 0x35D6) tries the current
    # directory before falling back to B:. Preserve Disk A's duplicate files.
    selected = {}
    folders = [source] if (source / "DUEL.EXE").is_file() else [
        source / "Disk A", source / "Disk B"]
    for folder in folders:
        for path in sorted(folder.iterdir()):
            if path.is_file():
                selected.setdefault(path.name.upper(), path)
    if "DUEL.EXE" not in selected:
        raise ValueError("Extracted Disk A / Disk B files are required")
    runtime.mkdir(parents=True, exist_ok=True)
    manifest = []
    for name, original in selected.items():
        patched = workspace / "kor-pc98" / name
        content = (patched if patched.is_file() else original).read_bytes()
        target = runtime / name
        # DUEL.DAT holds user settings; retain an existing runtime save.
        if name != "DUEL.DAT" or not target.exists():
            target.write_bytes(content)
        manifest.append({
            "file": name, "source": original.relative_to(workspace).as_posix(),
            "patch": patched.relative_to(workspace).as_posix() if patched.is_file() else None,
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        })
    report = workspace / "reverse" / "hdd_manifest.json"
    report.parent.mkdir(exist_ok=True)
    text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    report.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    print(f"HDD runtime: {runtime} ({len(selected)} files)")


if __name__ == "__main__":
    main()
