"""Apply selected dialogue/UI members or EXE slots, preserving all other bytes."""
import argparse
import json
from pathlib import Path

from gspecific.genmu.encode_images import replacements_for
from gspecific.genmu.extract_assets import members
from gspecific.genmu.nsx import rebuild
from gspecific.genmu2.encode_all import encode_exe, write_verified
from gspecific.genmu2.encode_dialogue import main_for_workspace


def prepare_updates(workspace, names, exe=False):
    names = set(names)
    replacements = {}
    text_names = names - {name for name in names if name.endswith(".E16")}
    if text_names:
        # Use the established encoder so offsets, source spans and font codes
        # receive the same validation as a complete build.
        staged = main_for_workspace(workspace, check=True)
        scratch = workspace / ".tmp" / "genmu2-update.NSX"
        scratch.parent.mkdir(parents=True, exist_ok=True)
        scratch.write_bytes(staged)
        staged_members = members(scratch)
        for name in text_names:
            if name not in staged_members or not name.endswith((".DEF", ".DAT")):
                raise ValueError(f"Unsupported dialogue member: {name}")
            replacements[name] = staged_members[name][1]
    image_names = names - text_names
    if image_names:
        generated = replacements_for(workspace, "BB1.NSX")
        if not image_names <= generated.keys():
            raise ValueError(f"No edited image for: {sorted(image_names - generated.keys())}")
        replacements.update({name: generated[name] for name in image_names})
    built_exe = encode_exe(workspace) if exe else None
    exe_doc = json.loads((workspace / "script-pc98/BB.EXE_lang.json").read_text(encoding="utf-8")) if exe else None
    results = {}
    for folder in ("kor-pc98", "kor-pc98-dosbox-x"):
        destination = workspace / folder
        if not destination.is_dir():
            continue
        if replacements:
            path = destination / "BB1.NSX"
            before = members(path)
            if not replacements.keys() <= before.keys():
                raise ValueError("Target archive member inventory differs")
            output = rebuild(path.read_bytes(), replacements)
            scratch = workspace / ".tmp" / "genmu2-verify.NSX"
            scratch.parent.mkdir(parents=True, exist_ok=True)
            scratch.write_bytes(output)
            after = members(scratch)
            if before.keys() != after.keys() or any(after[name][1] != replacements.get(name, raw) for name, (_, raw) in before.items()):
                raise ValueError("Targeted member verification failed")
            results[path] = output
        if exe:
            path = destination / "BB.EXE"
            original = path.read_bytes()
            if len(original) != len(built_exe):
                raise ValueError("Target EXE size differs")
            output = bytearray(original)
            for row in exe_doc["entries"]:
                if row.get("translation"):
                    start, size = row["offset"], row["size"]
                    output[start:start + size] = built_exe[start:start + size]
            results[path] = bytes(output)
    if not results:
        raise ValueError("No existing target folders or no updates selected")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--members", nargs="*", default=[])
    parser.add_argument("--exe", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not args.members and not args.exe:
        parser.error("Select --members and/or --exe")
    results = prepare_updates(args.workspace, args.members, args.exe)
    for path, content in results.items():
        if not args.check:
            try:
                write_verified(path, content)
            except PermissionError as error:
                raise SystemExit(f"Close the emulator and retry; file is in use: {path}") from error
        print(f"{'Validated' if args.check else 'Updated'} {path} ({len(content)} bytes)")


if __name__ == "__main__":
    main()
