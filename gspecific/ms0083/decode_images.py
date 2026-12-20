"""Decode CG PAC/DLZ/XLE images into standard workspace artifacts."""

import argparse
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image

from .archives import cg_members
from .common import DEFAULT_WORKSPACE, write_json
from .dlz import decode_dlz
from .xle import decode_xle


def planar_bytes(pixels, width, height):
    indices = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width)
    return b"".join(np.packbits((indices >> plane) & 1, axis=1).T.tobytes() for plane in range(4))


def images(data):
    members = list(cg_members(data))
    palettes = {}
    decoded = []
    for member in members:
        xle, _ = decode_dlz(member["data"])
        width, height, pixels, palette = decode_xle(xle)
        if palette is not None:
            palettes[member["group"]] = palette
        decoded.append(dict(member, xle=xle, width=width, height=height, pixels=pixels, palette=palette))
    for image in decoded:
        palette = image["palette"] or palettes.get(image["group"])
        image["palette_source"] = (
            "embedded" if image["palette"] is not None else "fpack-peer" if palette is not None else "grayscale"
        )
        image["display_palette"] = palette or bytes(value for value in range(16) for _ in range(3))
    return decoded


def decode_images(workspace):
    paths = sorted((workspace / "jpn-pc98/CG").glob("*.PAC"))
    if not paths:
        raise ValueError("No jpn-pc98/CG/*.PAC files found")
    report = []
    for path in paths:
        raw = path.read_bytes()
        relative = Path("CG") / path.name
        folder = workspace / "image-pc98" / relative
        folder.mkdir(parents=True, exist_ok=True)
        for image in images(raw):
            stem = f"{image['offset']:06X}"
            (folder / f"{stem}.cmp.jpn.bin").write_bytes(image["data"])
            (folder / f"{stem}.xle.jpn.bin").write_bytes(image["xle"])
            (folder / f"{stem}.pln.jpn.bin").write_bytes(planar_bytes(image["pixels"], image["width"], image["height"]))
            (folder / f"{stem}.idx.jpn.bin").write_bytes(image["pixels"])
            png = Image.frombytes("P", (image["width"], image["height"]), image["pixels"])
            png.putpalette([value * 17 for value in image["display_palette"]] + [0] * 720)
            png.save(folder / f"{stem}.jpn.png")
            meta = dict(
                format="ms0083-xle-v1",
                source_file=relative.as_posix(),
                source_sha256=hashlib.sha256(raw).hexdigest(),
                offset=image["offset"],
                group=image["group"],
                member=image["index"],
                name=image["name"],
                width=image["width"],
                height=image["height"],
                bpp=4,
                compression="dlz+xle-xor-rle",
                planar_layout="plane-major-column",
                original_size=len(image["data"]),
                decoded_size=len(image["xle"]),
                palette_source=image["palette_source"],
                palette_rgb_provisional=True,
                display_palette_rgb=[value * 17 for value in image["display_palette"]],
            )
            write_json(folder / f"{stem}.meta.json", meta)
            report.append(
                dict(file=relative.as_posix(), offset=image["offset"], width=image["width"], height=image["height"])
            )
    write_json(workspace / "reverse/ms0083/image_decode.json", report)
    return dict(archives=len(paths), images=len(report))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    print(decode_images(args.workspace.resolve()))


if __name__ == "__main__":
    main()
