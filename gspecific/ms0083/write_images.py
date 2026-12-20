"""Encode edited indexed CG PNGs and rebuild PAC/FPACK archives."""

import argparse
import hashlib
from pathlib import Path

from PIL import Image

from .archives import cg_members, replace_cg
from .common import DEFAULT_WORKSPACE, read_json, write_json, write_outputs
from .decode_images import images, planar_bytes
from .dlz import decode_dlz, encode_dlz
from .xle import decode_xle, encode_xle


def write_images(workspace, check_only=False):
    outputs, artifacts, report = [], [], []
    recognized = set()
    for path in sorted((workspace / "jpn-pc98/CG").glob("*.PAC")):
        relative = Path("CG") / path.name
        folder = workspace / "image-pc98" / relative
        edits = list(folder.glob("*.kor.png"))
        if not edits:
            continue
        raw = path.read_bytes()
        source_hash = hashlib.sha256(raw).hexdigest()
        replacements = {}
        expected = {}
        for image in images(raw):
            stem = f"{image['offset']:06X}"
            edited = folder / f"{stem}.kor.png"
            if not edited.exists():
                continue
            recognized.add(edited)
            meta = read_json(folder / f"{stem}.meta.json")
            if meta.get("source_sha256") != source_hash or meta.get("offset") != image["offset"]:
                raise ValueError(f"Stale/mismatched image metadata: {edited}")
            with Image.open(edited) as png:
                if png.mode != "P" or png.size != (image["width"], image["height"]):
                    raise ValueError(f"PNG must keep indexed P mode and dimensions: {edited}")
                palette = [value * 17 for value in image["display_palette"]]
                if (png.getpalette() or [])[:48] != palette:
                    raise ValueError(f"PNG palette changed; preserve the original index meanings: {edited}")
                pixels = png.tobytes()
            if any(value > 15 for value in pixels):
                raise ValueError(f"PNG uses indices outside 0..15: {edited}")
            xle = image["xle"] if pixels == image["pixels"] else encode_xle(pixels, image["xle"])
            packed = image["data"] if xle == image["xle"] else encode_dlz(xle, image["data"])
            if decode_xle(decode_dlz(packed)[0])[2] != pixels:
                raise ValueError(f"Image recompression differs: {edited}")
            key = (image["group"], image["index"])
            replacements[key] = packed
            expected[key] = pixels
            artifacts.extend(
                (
                    (folder / f"{stem}.xle.kor.bin", xle),
                    (folder / f"{stem}.idx.kor.bin", pixels),
                    (folder / f"{stem}.pln.kor.bin", planar_bytes(pixels, image["width"], image["height"])),
                    (folder / f"{stem}.cmp.kor.bin", packed),
                    (workspace / "binary_inputs-pc98" / relative / f"{stem}.cmp.kor.bin", packed),
                )
            )
            report.append(
                dict(
                    file=relative.as_posix(),
                    offset=image["offset"],
                    original_size=len(image["data"]),
                    encoded_size=len(packed),
                    pixels_changed=pixels != image["pixels"],
                )
            )
        rebuilt = replace_cg(raw, replacements)
        for member in cg_members(rebuilt):
            key = (member["group"], member["index"])
            if key in expected and decode_xle(decode_dlz(member["data"])[0])[2] != expected[key]:
                raise ValueError("Repacked PAC member differs")
        outputs.append((relative, rebuilt))
    actual = set((workspace / "image-pc98/CG").rglob("*.kor.png"))
    if actual != recognized:
        raise ValueError(f"Unrecognized edited image paths: {actual - recognized}")
    if not report:
        raise ValueError("No image-pc98/CG/**/*.kor.png edits found; run decode_images first")
    copied = 0
    if not check_only:
        for target, data in artifacts:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        copied = write_outputs(workspace, outputs)
    write_json(workspace / "reverse/ms0083/image_validation.json", report)
    return dict(
        images=len(report), archives=len(outputs), wrote=0 if check_only else len(outputs), runtime_copied=copied
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    print(write_images(args.workspace.resolve(), args.check_only))


if __name__ == "__main__":
    main()
