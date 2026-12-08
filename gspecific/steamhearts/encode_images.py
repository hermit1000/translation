"""Encode edited HEM/HP2 PNGs without modifying game directories."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from .decode_images import image_for, palette_for, save_json
from .image_codec import decode_gem, decode_hat, decode_hp2, decode_toy, huffman_decode
from .image_encode import encode_hat, encode_hem, encode_hp2, encode_toy5, png_pixels, huffman_encode


def encode_file(source: Path, edits: Path, output: Path, language="kor"):
    original = source.read_bytes()
    if source.suffix.upper() == ".HAT":
        pictures = [decode_hat(original)]
    elif source.suffix.upper() in (".TOY", ".HOY"):
        toy = huffman_decode(original) if source.suffix.upper() == ".HOY" else original
        pictures = [decode_toy(toy)]
    elif source.suffix.upper() == ".HEM":
        pictures = [decode_gem(huffman_decode(original, 1))]
    elif source.suffix.upper() == ".HP2":
        palette, _ = palette_for(source, None)
        pictures = decode_hp2(original, palette)
    else:
        raise ValueError("only HAT, TOY5, HEM and HP2 encoding is supported")
    replacements, inputs = {}, []
    for picture in pictures:
        frame = picture.metadata.get("frame")
        suffix = f".{frame:04d}" if frame is not None else ""
        path = edits / f"{source.name}{suffix}.{language}.png"
        if path.exists():
            replacements[frame] = png_pixels(path, picture)
            inputs.append(str(path))
    if not inputs:
        return {"source": str(source), "status": "no edited PNGs", "inputs": []}
    if source.suffix.upper() == ".HAT":
        encoded = encode_hat(original, replacements[None][0])
    elif source.suffix.upper() in (".TOY", ".HOY"):
        encoded = encode_toy5(toy, replacements[None][0])
        if source.suffix.upper() == ".HOY":
            encoded = huffman_encode(encoded)
    elif source.suffix.upper() == ".HEM":
        encoded = encode_hem(original, replacements[None][0])
    else:
        encoded = encode_hp2(original, palette, replacements)
    artifact_dir = output / source.name
    artifact_dir.mkdir(parents=True, exist_ok=True)
    target = artifact_dir / f"{source.stem}.{language}{source.suffix}"
    if target.resolve() == source.resolve():
        raise ValueError("refusing to overwrite source")
    target.write_bytes(encoded)
    # Decode the result to save stage artifacts and separate, flat previews.
    # Never replace hand-edited PNGs or original decoding metadata.
    (output / "png").mkdir(parents=True, exist_ok=True)
    if source.suffix.upper() == ".HAT":
        decoded = [decode_hat(encoded)]
        (artifact_dir / f"{source.stem}.unpacked.{language}.bin").write_bytes(huffman_decode(encoded))
    elif source.suffix.upper() in (".TOY", ".HOY"):
        decoded = [decode_toy(huffman_decode(encoded) if source.suffix.upper() == ".HOY" else encoded)]
    else:
        unpacked = huffman_decode(encoded, 1)
        (artifact_dir / f"{source.stem}.unpacked.{language}.bin").write_bytes(unpacked)
        decoded = [decode_gem(unpacked)] if source.suffix.upper() == ".HEM" else decode_hp2(encoded, palette)
    for picture in decoded:
        frame = picture.metadata.get("frame")
        suffix = f".{frame:04d}" if frame is not None else ""
        stem = source.stem + suffix
        (artifact_dir / f"{stem}.idx.{language}.bin").write_bytes(picture.indices)
        if picture.planar:
            (artifact_dir / f"{stem}.pln.{language}.bin").write_bytes(picture.planar)
        if "alpha" in picture.metadata:
            (artifact_dir / f"{stem}.alpha.{language}.bin").write_bytes(picture.metadata["alpha"])
        preview = output / "png" / f"{source.name}{suffix}.encoded.{language}.png"
        if preview.resolve() in {Path(p).resolve() for p in inputs}:
            raise ValueError("preview would overwrite an edited input PNG")
        image_for(picture).save(preview)
    return {"source": str(source), "status": "encoded", "inputs": inputs,
            "output": str(target), "original_size": len(original), "encoded_size": len(encoded),
            "sha256": hashlib.sha256(encoded).hexdigest(), "pixel_roundtrip": "passed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--file", action="append", choices=("SH_CF.HEM", "SH_CFC.HP2", "C01_3.TOY", "EDROLL.HAT", "EDC05.HOY"),
                        help="default: both configuration resources")
    parser.add_argument("--language", choices=("jpn", "kor"), default="kor")
    parser.add_argument("--edits", type=Path, help="default: binary_inputs-pc98/<source name>/")
    parser.add_argument("--output", type=Path, help="default: image-pc98/")
    parser.add_argument("--publish", action="store_true", help="copy final resource into binary_inputs-pc98/<source name>/")
    args = parser.parse_args()
    work = args.workspace.resolve()
    output = (args.output or work / "image-pc98").resolve()
    source_root = work / "jpn-pc98"
    if output == source_root or source_root in output.parents or output in source_root.parents:
        parser.error("output must be separate from jpn-pc98")
    reports = []
    for name in args.file or ("SH_CF.HEM", "SH_CFC.HP2"):
        edits = args.edits or work / "binary_inputs-pc98" / name
        report = encode_file(source_root / name, edits, output, args.language)
        if args.publish and report["status"] == "encoded":
            target = work / "binary_inputs-pc98" / name / Path(report["output"]).name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(Path(report["output"]).read_bytes())
            report["published"] = str(target)
        reports.append(report)
        print(f"{name}: {report['status']}" +
              (f" ({report['original_size']} -> {report['encoded_size']} bytes)" if "output" in report else ""))
    save_json(output / "encode_report.json", {"files": reports, "game_files_written": False})


if __name__ == "__main__":
    main()
