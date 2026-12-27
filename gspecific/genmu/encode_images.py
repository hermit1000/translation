"""Encode edited indexed PNGs to E16 members; preserve untouched images."""

import argparse
import struct
from pathlib import Path

from PIL import Image

from gspecific.genmu.extract_assets import DEFAULT_WORKSPACE, members
from gspecific.genmu.nsx import rebuild
from module.compress.lzss_briganty import LZSS_Briganty


def replacements_for(workspace: Path, archive: str) -> dict[str, bytes]:
    original = members(workspace / "jpn-pc98" / archive)
    result = {}
    codec = LZSS_Briganty()
    for name in original:
        if not name.endswith(".E16"):
            continue
        stem = name[:-4]
        edit = workspace / "image-pc98" / archive / stem / f"{stem}.kor.png"
        final_edit = workspace / "binary_inputs-pc98" / f"{archive}__{stem}.kor.png"
        if final_edit.exists():
            edit = final_edit
        if not edit.exists():
            continue
        source = codec.decompress(original[name][1])
        width, height = struct.unpack_from("<HH", source)
        planar_size = width * height // 2
        if len(source) < 4 + planar_size or width % 8:
            raise ValueError(f"Unsupported E16 layout: {name}")
        with Image.open(edit) as image:
            if image.size != (width, height):
                raise ValueError(f"Expected indexed {width}x{height} PNG: {edit}")
            if image.mode == "P":
                indices = image.tobytes()
            else:
                reference = workspace / "image-pc98" / archive / stem / f"{stem}.jpn.png"
                restored = workspace / "binary_inputs-pc98" / f"{archive}__{stem}.jpn.png"
                if restored.exists():
                    reference = restored
                with Image.open(reference) as preview:
                    if preview.mode != "P":
                        raise ValueError(f"Palette reference must be indexed: {reference}")
                    palette = preview.getpalette()
                    used = sorted(set(preview.tobytes()))
                colors = {}
                # Prefer indices actually present in the reference when colors repeat.
                for i in used + list(range(16)):
                    if i < 16:
                        colors.setdefault(tuple(palette[i * 3:i * 3 + 3]), i)
                rgba = image.convert("RGBA")
                values = []
                for red, green, blue, alpha in rgba.getdata():
                    if alpha != 255 or (red, green, blue) not in colors:
                        raise ValueError(f"Pixel is outside the original opaque palette: {edit}")
                    values.append(colors[(red, green, blue)])
                indices = bytes(values)
        if max(indices) > 15:
            raise ValueError(f"Palette index exceeds 15: {edit}")
        stride = width // 8
        planar = bytearray(planar_size)
        for y in range(height):
            for x in range(width):
                value = indices[y * width + x]
                for plane in range(4):
                    if value & (1 << plane):
                        planar[(y * 4 + plane) * stride + x // 8] |= 0x80 >> (x % 8)
        unpacked = source[:4] + planar + source[4 + planar_size:]
        if unpacked != source:
            packed = codec.compress(unpacked)
            if codec.decompress(packed) != unpacked:
                raise ValueError(f"E16 round-trip failed: {name}")
            result[name] = packed
    return result


def main():
    from gspecific.genmu.encode_dialogue import encode_dat

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    workspace = parser.parse_args().workspace
    for archive in ("GENM1.NSX", "GENM2.NSX"):
        source = (workspace / "jpn-pc98" / archive).read_bytes()
        output = workspace / "kor-pc98" / archive
        output.parent.mkdir(exist_ok=True)
        changes = encode_dat(workspace, archive)
        image_changes = replacements_for(workspace, archive)
        changes.update(image_changes)
        output.write_bytes(rebuild(source, changes))
        print(f"Encoded {len(image_changes)} changed images: {output}")


if __name__ == "__main__":
    main()
