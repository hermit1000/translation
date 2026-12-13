"""Import PK Korean image replacements only where original bytes match uniquely."""

import argparse
import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path

from gspecific.nobu5.common import DEFAULT_PK_WORKSPACE, DEFAULT_WORKSPACE
from gspecific.nobu5.common import save_json as write


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--pk-workspace", type=Path, default=DEFAULT_PK_WORKSPACE)
    args = parser.parse_args()
    pk, base = args.pk_workspace.resolve(), args.workspace.resolve()
    binaries = {f.name: f.read_bytes() for f in (base / "jpn-pc98").iterdir() if f.is_file()}
    matches, skipped, copies = [], [], {}
    documents = {}
    for script in sorted((pk / "script-pc98").glob("*_kor.json")):
        source_name = script.name[:-9]
        for address, reference in read(script).get("binary_input", {}).items():
            lo, hi = (int(v, 16) for v in address.split("="))
            source_data = (pk / "jpn-pc98" / source_name).read_bytes()
            original = source_data[lo : hi + 1]
            replacement = pk / "binary_inputs-pc98" / reference
            if not replacement.is_file() or len(original) != hi - lo + 1:
                raise ValueError(f"Missing/truncated PK input: {reference}")
            if replacement.stat().st_size != len(original):
                raise ValueError(f"Replacement size mismatch: {reference}")
            hits = []
            for name, data in binaries.items():
                position = 0
                while True:
                    position = data.find(original, position)
                    if position < 0:
                        break
                    hits.append((name, position))
                    position += 1
            preferred = [hit for hit in hits if hit[0] == source_name]
            hits = preferred or hits
            if len(hits) != 1:
                skipped.append(dict(source=reference, reason="no unique original-byte match", hits=hits))
                continue
            name, start = hits[0]
            end = start + len(original) - 1
            stem = f"{start:06x}"
            target_reference = f"{name}/{stem}.kor.bin"
            target_address = f"{start:05X}={end:05X}"
            for suffix in (".kor.bin", ".kor.png", ".bg.png"):
                source = replacement.with_name(replacement.name.removesuffix(".kor.bin") + suffix)
                if source.exists():
                    target = base / "binary_inputs-pc98" / name / (stem + suffix)
                    copies[target] = source
                    if suffix.endswith(".png"):
                        copies[base / "image-pc98" / name / (stem + suffix)] = source
            paths = [base / "script-pc98" / f"{name}_{language}.json" for language in ("jpn", "kor")]
            for path in paths:
                documents.setdefault(path, read(path))
            removed = []
            for path in paths:
                for key in list(documents[path]):
                    if "=" not in key:
                        continue
                    a, b = (int(v, 16) for v in key.split("="))
                    if a <= end and b >= start:
                        if path.name.endswith("_kor.json"):
                            raise ValueError(f"Translated text overlaps image: {path} {key}")
                        removed.append(dict(address=key, text=documents[path].pop(key)))
            inputs = documents[paths[1]].setdefault("binary_input", {})
            for key, value in inputs.items():
                a, b = (int(v, 16) for v in key.split("="))
                if a <= end and b >= start and (key != target_address or value != target_reference):
                    raise ValueError(f"Conflicting image input: {name} {key}")
            inputs[target_address] = target_reference
            matches.append(
                dict(
                    source=reference,
                    source_address=address,
                    target=target_reference,
                    target_address=target_address,
                    original_sha256=digest(original),
                    replacement_sha256=digest(replacement.read_bytes()),
                    removed_text_candidates=removed,
                )
            )
    # Complete conflict checks before writing any output.
    for target, source in copies.items():
        if target.exists() and target.read_bytes() != source.read_bytes():
            raise ValueError(f"Existing edited asset differs: {target}")
    backup = base / "backup" / ("pk_image_import_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    for path in documents:
        if path.exists():
            destination = backup / path.relative_to(base)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
    for target, source in copies.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copy2(source, target)
        assert target.read_bytes() == source.read_bytes()
    for path, document in documents.items():
        write(path, document)
    for row in matches:
        name = row["target"].split("/")[0]
        lo, hi = (int(v, 16) for v in row["target_address"].split("="))
        assert digest(binaries[name][lo : hi + 1]) == row["original_sha256"]
        assert digest((base / "binary_inputs-pc98" / row["target"]).read_bytes()) == row["replacement_sha256"]
    report = dict(
        matches=matches,
        skipped=skipped,
        backup=str(backup),
        note="Original bytes and replacement sizes verified. No game binaries built or modified.",
    )
    write(base / "pk_image_import_report.json", report)
    print(f"Matched {len(matches)} image inputs; skipped {len(skipped)}; updated {len(documents)} JSON files")


if __name__ == "__main__":
    main()
