"""Decode Steam-Heart's images; collect PNGs in OUTPUT/png.

Run from the code directory:
python -m gspecific.steamhearts.decode_images --source ../workspace1/jpn-pc98 --output ../workspace1/image-pc98
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw

from gspecific.steamhearts.image_codec import decode_gem, decode_hat, decode_hp2, decode_toy, huffman_decode

EXTENSIONS = {".TOY", ".HOY", ".GEM", ".HEM", ".HAT", ".HP2"}

DEFAULT_SOURCE = "c:/work_han/workspace2/jpn-pc98"
DEFAULT_OUTPUT = "c:/work_han/workspace2/image-pc98"


def save_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\r\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def image_for(picture):
    image = Image.frombytes("P", (picture.width, picture.height), picture.indices)
    image.putpalette([channel for rgb in picture.palette for channel in rgb])
    if "alpha" in picture.metadata:
        image = image.convert("RGBA")
        image.putalpha(Image.frombytes("L", image.size, picture.metadata["alpha"]))
    return image


def palette_for(source: Path, explicit: Path | None):
    # Companion screen palettes for previews; the live game may change them.
    companion = {"SH_CFC.HP2": "SH_CF.HEM", "SH_CTC.HP2": "SH_CT.HEM", "SH_TIC.HP2": "SH_TI.HEM"}
    candidate = explicit or (source.parent / companion[source.name] if source.name in companion else None)
    if candidate is not None:
        data = candidate.read_bytes()
        picture = decode_gem(huffman_decode(data, 1)) if candidate.suffix.upper() == ".HEM" else decode_gem(data)
        return picture.palette, str(candidate)
    return [(i * 17,) * 3 for i in range(16)], "grayscale preview; runtime palette not supplied"


def decode_file(source: Path, output: Path, relative: Path, language: str, palette_source: Path | None):
    original = source.read_bytes()
    extension = source.suffix.upper()
    unpacked = None
    if extension == ".HOY":
        unpacked = huffman_decode(original)
        pictures = [decode_toy(unpacked)]
    elif extension == ".HEM":
        unpacked = huffman_decode(original, 1)
        pictures = [decode_gem(unpacked)]
    elif extension == ".TOY":
        pictures = [decode_toy(original)]
    elif extension == ".GEM":
        pictures = [decode_gem(original)]
    elif extension == ".HAT":
        pictures = [decode_hat(original)]
    elif extension == ".HP2":
        palette, palette_name = palette_for(source, palette_source)
        pictures = decode_hp2(original, palette)
        for picture in pictures:
            picture.metadata["palette_source"] = palette_name
    else:
        raise ValueError("unsupported extension")
    artifact_dir = output / relative
    artifact_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / f"{source.stem}.{language}{source.suffix}").write_bytes(original)
    if unpacked is not None:
        (artifact_dir / f"{source.stem}.unpacked.{language}.bin").write_bytes(unpacked)
    frames = []
    flat_name = relative.as_posix().replace("/", "__")
    for picture in pictures:
        frame = picture.metadata.get("frame")
        suffix = f".{frame:04d}" if frame is not None else ""
        stem = f"{source.stem}{suffix}"
        png_name = f"{flat_name}{suffix}.{language}.png"
        image_for(picture).save(output / "png" / png_name)
        (artifact_dir / f"{stem}.idx.{language}.bin").write_bytes(picture.indices)
        if picture.planar:
            (artifact_dir / f"{stem}.pln.{language}.bin").write_bytes(picture.planar)
        metadata = dict(picture.metadata)
        alpha = metadata.pop("alpha", None)
        if alpha is not None:
            alpha_name = f"{stem}.alpha.{language}.bin"
            (artifact_dir / alpha_name).write_bytes(alpha)
            metadata["alpha_file"] = alpha_name
        metadata.update(
            width=picture.width,
            height=picture.height,
            bpp=1 if extension == ".HAT" else 4,
            source=str(source),
            source_sha256=hashlib.sha256(original).hexdigest(),
            png=f"png/{png_name}",
            palette_rgb=picture.palette,
        )
        save_json(artifact_dir / f"{stem}.meta.json", metadata)
        frames.append({"png": f"png/{png_name}", "width": picture.width, "height": picture.height})
    if len(pictures) > 1:
        columns = 4
        cell_width = max(p.width for p in pictures) + 16
        cell_height = max(p.height for p in pictures) + 30
        sheet = Image.new(
            "RGB", (columns * cell_width, ((len(pictures) + columns - 1) // columns) * cell_height), "#303030"
        )
        draw = ImageDraw.Draw(sheet)
        for index, picture in enumerate(pictures):
            x, y = (index % columns) * cell_width, (index // columns) * cell_height
            image = image_for(picture).convert("RGBA")
            sheet.paste(image, (x + 8, y + 22), image)
            draw.text((x + 8, y + 4), f"{picture.metadata['frame']:04d}", fill="white")
        sheet.save(output / "png" / f"{flat_name}.sheet.{language}.png")
    return frames


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--language", choices=("jpn", "kor"), default="jpn")
    parser.add_argument("--palette-source", type=Path, help="Gem/HEM palette for HP2 sprite previews")
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    if not source.exists():
        parser.error("source does not exist")
    source_root = source if source.is_dir() else source.parent
    if output == source_root or source_root in output.parents or output in source_root.parents:
        parser.error("output and source must be separate directory trees")
    (output / "png").mkdir(parents=True, exist_ok=True)
    files = sorted(source.rglob("*")) if source.is_dir() else [source]
    report = {"source": str(source), "output": str(output), "language": args.language, "files": [], "errors": []}
    counts = Counter()
    for path in files:
        if not path.is_file() or path.suffix.upper() not in EXTENSIONS:
            continue
        relative = path.relative_to(source_root)
        try:
            frames = decode_file(path, output, relative, args.language, args.palette_source)
            report["files"].append({"source": relative.as_posix(), "frames": frames})
            counts[path.suffix.upper()] += 1
        except (ValueError, IndexError, OSError) as error:
            report["errors"].append({"source": relative.as_posix(), "error": str(error)})
            print(f"ERROR {relative}: {error}")
    report["decoded_files"] = len(report["files"])
    report["decoded_frames"] = sum(len(item["frames"]) for item in report["files"])
    report["formats"] = dict(counts)
    report["preview_notes"] = [
        "HP2 palettes come from a supplied/companion Gem image or a marked grayscale fallback.",
        "HP2 index parsing uses the populated ascending prefix; unverified tails are recorded in frame metadata.",
        "HAT is exported as a white monochrome preview, independent of runtime palette/fades.",
    ]
    save_json(output / "decode_report.json", report)
    print(
        f"{report['decoded_files']} files, {report['decoded_frames']} frames, {len(report['errors'])} errors -> {output / 'png'}"
    )
    if report["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
