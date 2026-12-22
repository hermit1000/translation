"""Decode workspace PX files into image-pc98 artifacts."""

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image

from module.pc98_image.formats.agumix_px import decode_px
from gspecific.duellist.prepare_scripts import DEFAULT_WORKSPACE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    source_root = args.workspace / "jpn-pc98"
    sources = sorted(source_root.rglob("*.PX"))
    for source in sources:
        data = source.read_bytes()
        width, height, palette, indices, bit_position = decode_px(data)
        relative = source.relative_to(source_root)
        folder = args.workspace / "image-pc98" / relative
        folder.mkdir(parents=True, exist_ok=True)
        stem = source.stem
        (folder / f"{stem}.jpn.PX").write_bytes(data)
        (folder / f"{stem}.idx.jpn.bin").write_bytes(indices)
        image = Image.frombytes("P", (width, height), indices)
        image.putpalette([channel for rgb in palette for channel in rgb])
        image.save(folder / f"{stem}.jpn.png")
        png_folder = args.workspace / "image-pc98" / "png" / relative.parent
        png_folder.mkdir(parents=True, exist_ok=True)
        image.save(png_folder / f"{stem}.jpn.png")
        metadata = {
            "source": relative.as_posix(), "offset": "0x000000",
            "original_size": len(data), "encoded_size": None,
            "stored_size": None, "padding_byte": None,
            "compression": "agumix-px-mtf-pixel-copy", "width": width,
            "height": height, "bpp": 4, "planes": None,
            "plane_order": None, "planar_layout": None,
            "bit_order": "msb-first", "palette_order": "RGB",
            "palette_rgb": palette, "consumed_bits": bit_position,
            "source_sha256": hashlib.sha256(data).hexdigest(),
        }
        text = json.dumps(metadata, ensure_ascii=False, indent=2) + "\n"
        (folder / f"{stem}.meta.json").write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    print(f"Decoded {len(sources)} PX files")


if __name__ == "__main__":
    main()
