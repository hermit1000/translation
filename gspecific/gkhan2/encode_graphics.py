"""Encode binary_inputs-pc98 PNGs and optionally register write-script inputs.

python -m gspecific.gkhan2.encode_graphics --files PACDATA.DAT --write-scripts
"""

import argparse
import json
from pathlib import Path

from gspecific.gkhan2.decode_graphics import write_json
from gspecific.gkhan2.pc98_image_codec import ARCHIVES, encode_frame, read_frames


def encode_archive(workspace: Path, name: str, write_scripts: bool = False) -> int:
    source = workspace / "jpn-pc98" / name
    original = source.read_bytes()
    frames = {frame.offset: frame for frame in read_frames(original)}
    inputs = workspace / "binary_inputs-pc98" / name
    artifacts = workspace / "image-pc98" / name
    jobs = []
    for png in sorted(inputs.glob("*.kor.png")):
        stem = png.name.removesuffix(".kor.png")
        try:
            offset = int(stem, 16)
        except ValueError as error:
            raise ValueError(f"{png}: filename must be a hexadecimal offset") from error
        if offset not in frames:
            raise ValueError(f"{png}: not a verified image boundary")
        record, planar, pixels, size = encode_frame(png, frames[offset])
        jobs.append((frames[offset], png, record, planar, pixels, size))
    if not jobs:
        print(f"{name}: no Korean PNGs")
        return 0
    result = bytearray(original)
    entries = []
    replacements = {}
    for frame, png, record, planar, pixels, size in jobs:
        end = frame.offset + frame.stored_size
        result[frame.offset:end] = record
        filename = f"{frame.stem}.cmp.kor.bin"
        replacements[f"{frame.offset:05X}={end - 1:05X}"] = f"{name}/{filename}"
        entries.append({"png": png.name, "offset": f"0x{frame.offset:06X}",
                        "encoded_size": size, "stored_size": frame.stored_size,
                        "padding_size": frame.stored_size - size})
    if len(result) != len(original):
        raise ValueError(f"{name}: archive size changed")
    # Validate all records at the unchanged offsets, including untouched images.
    actual_frames = {frame.offset: frame for frame in read_frames(bytes(result))}
    if actual_frames.keys() != frames.keys():
        raise ValueError(f"{name}: image offsets changed")
    expected = {frame.offset: planar for frame, _, _, planar, _, _ in jobs}
    for offset, frame in actual_frames.items():
        if frame.planar != expected.get(offset, frames[offset].planar):
            raise ValueError(f"{name}: archive verification failed at {offset:06X}")
    documents = None
    if write_scripts:
        script_dir = workspace / "script-pc98"
        jp_path = script_dir / f"{name}_jpn.json"
        ko_path = script_dir / f"{name}_kor.json"
        jp = json.loads(jp_path.read_text(encoding="utf-8")) if jp_path.exists() else {}
        ko = json.loads(ko_path.read_text(encoding="utf-8")) if ko_path.exists() else {}
        if {key for key in jp if "=" in key} != {key for key in ko if "=" in key}:
            raise ValueError(f"{name}: Japanese/Korean script addresses differ")
        binary_inputs = ko.setdefault("binary_input", {})
        for key, value in replacements.items():
            start, end = (int(part, 16) for part in key.split("="))
            for existing in list(binary_inputs) + [key for key in ko if "=" in key]:
                a, b = (int(part, 16) for part in existing.split("="))
                if existing != key and a <= end and b >= start:
                    raise ValueError(f"{name}: overlapping script input {existing}")
            if key in ko:
                raise ValueError(f"{name}: text overlaps image input {key}")
            binary_inputs[key] = value
        ko["binary_input"] = dict(sorted(binary_inputs.items(), key=lambda item: int(item[0].split("=")[0], 16)))
        documents = (jp_path, jp, ko_path, ko)
    artifacts.mkdir(parents=True, exist_ok=True)
    for frame, png, record, planar, pixels, size in jobs:
        (inputs / f"{frame.stem}.cmp.kor.bin").write_bytes(record)
        (artifacts / f"{frame.stem}.pln.kor.bin").write_bytes(planar)
        (artifacts / f"{frame.stem}.idx.kor.bin").write_bytes(pixels)
    output = workspace / "kor-pc98" / name
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(result)
    write_json(artifacts / "encode_log.json", {"source": name, "entries": entries})
    if documents:
        jp_path, jp, ko_path, ko = documents
        jp_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(jp_path, jp)
        write_json(ko_path, ko)
    for entry in entries:
        print(f"{name}/{entry['png']}: {entry['encoded_size']}/{entry['stored_size']} bytes")
    return len(jobs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path("C:/work_han/workspace2"))
    parser.add_argument("--files", nargs="+", choices=ARCHIVES, default=list(ARCHIVES))
    parser.add_argument("--write-scripts", action="store_true", help="Register blocks in *_kor.json binary_input")
    args = parser.parse_args()
    for name in args.files:
        encode_archive(args.workspace, name, args.write_scripts)


if __name__ == "__main__":
    main()
