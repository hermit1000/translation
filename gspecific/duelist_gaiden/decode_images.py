"""Decode the merged Gaiden/Alpha image resources and collect their PNGs."""

import argparse
from pathlib import Path
import struct
import hashlib

from PIL import Image

from gspecific.duelist_gaiden.decode_plus_images import (
    decode_resource, decompress_acmp, decode_px, write_json, sheet,
)


def background_palette(source, stem, exe):
    bgx = source / (stem + ".BGX")
    if bgx.exists():
        return decode_px(bgx.read_bytes())[2], str(bgx), "legacy BGX palette"
    raw = decompress_acmp((source / (stem + ".SZ0")).read_bytes(), exe)
    colors = [tuple(v * 17 for v in raw[o:o + 3]) for o in range(4, 52, 3)]
    # DGP 0x49C5/0x4A44: common colors, second-player colors, first-player colors.
    palette = [(255, 255, 255)] + colors[1:12] + colors[14:16] + colors[12:14]
    return palette, str(source / (stem + ".SZ0")), "mirror-match palette; slots 12/13 depend on opponent at runtime"


def decode_background(source, destination, png_folder, exe):
    stem = source.stem
    tile_source = source.with_suffix(".BGD")
    indices_raw = decompress_acmp(source.read_bytes(), exe)
    tiles = decompress_acmp(tile_source.read_bytes(), exe)
    assert len(indices_raw) == 1024 * 224 // 4
    palette, palette_source, palette_note = background_palette(source.parent, stem, exe)
    indices = bytearray()
    for offset in range(0, len(indices_raw), 2):
        pointer = struct.unpack_from("<H", indices_raw, offset)[0]
        assert pointer % 4 == 0 and pointer + 4 <= len(tiles)
        planes = tiles[pointer:pointer + 4]
        indices.extend(sum(((value >> (7 - pixel)) & 1) << plane
                           for plane, value in enumerate(planes)) for pixel in range(8))
    image = Image.frombytes("P", (1024, 224), bytes(indices))
    image.putpalette([v for color in palette for v in color])
    folder = destination / source.name
    folder.mkdir(parents=True, exist_ok=True)
    for original in (source, tile_source):
        (folder / (original.stem + ".jpn" + original.suffix)).write_bytes(original.read_bytes())
    (folder / (stem + ".idx.jpn.bin")).write_bytes(indices)
    (folder / (stem + ".tilemap.jpn.bin")).write_bytes(indices_raw)
    (folder / (stem + ".tiles.jpn.bin")).write_bytes(tiles)
    image.save(folder / (stem + ".jpn.png"))
    png = png_folder / (source.name + "__" + stem + ".jpn.png")
    image.save(png)
    with Image.open(png) as saved:
        assert saved.tobytes() == bytes(indices)
    bgx = source.with_suffix(".BGX")
    matches = None
    if bgx.exists():
        matches = decode_px(bgx.read_bytes())[3] == bytes(indices)
        assert matches, source.name
    metadata = dict(source=str(source), tile_source=str(tile_source),
        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        format="agumix-indexed-planar-background", width=1024, height=224, bpp=4,
        palette_rgb=palette, palette_source=palette_source, palette_note=palette_note,
        matches_legacy_bgx_indices=matches, images=[dict(png=stem + ".jpn.png")])
    write_json(folder / (stem + ".meta.json"), metadata)
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path(r"C:\work_han\workspace11"))
    parser.add_argument("--sprites", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    source = workspace / "jpn-pc98"
    output_name = "gaiden-alpha" if args.sprites else "gaiden-alpha-static"
    destination = workspace / "image-pc98" / output_name
    gallery = workspace / "image-pc98/png" / output_name
    general_gallery = gallery / "general" if args.sprites else gallery
    for folder in (destination, general_gallery):
        folder.mkdir(parents=True, exist_ok=True)
    if args.sprites:
        (gallery / "sprites").mkdir(parents=True, exist_ok=True)
    exe = (workspace / "jpn-pc98-alt1/DGP.EXE").read_bytes()
    report = dict(source=str(source), sprites=args.sprites, resources=[], paired_files=[], skipped=[], failures=[])
    sprite_suffixes = (".SP2", ".SPZ", ".SZ0", ".SZ2")
    static_suffixes = (".PX", ".PXL", ".BGX", ".BGI")
    for path in sorted(source.iterdir()):
        if not path.is_file():
            continue
        if not args.sprites and path.suffix in sprite_suffixes + (".SZ1",):
            report["skipped"].append(path.name)
            continue
        if path.suffix in (".BGD", ".SZ1"):
            report["paired_files"].append(path.name)
            continue
        is_image = (path.suffix in sprite_suffixes + static_suffixes
                    or path.name in ("DGFONT.BIN", "DGLOGO1.BIN"))
        if not is_image:
            report["skipped"].append(path.name)
            continue
        png_folder = gallery / "sprites" if path.suffix in sprite_suffixes else general_gallery
        try:
            if path.suffix == ".BGI":
                metadata = decode_background(path, destination, png_folder, exe)
            else:
                metadata = decode_resource(path, destination, png_folder, exe)
            report["resources"].append(dict(source=path.name, images=len(metadata["images"]),
                                             kind="sprites" if path.suffix in sprite_suffixes else "general"))
            if metadata.get("unavailable_tail_frames"):
                report.setdefault("unavailable_tail_frames", []).append(dict(
                    source=path.name, count=metadata["unavailable_tail_frames"],
                    note=metadata["tail_note"]))
            print(path.name, len(metadata["images"]), flush=True)
        except Exception as exc:
            report["failures"].append(dict(source=path.name, error=repr(exc)))
            print("FAILED", path.name, repr(exc), flush=True)
    static_pngs = sorted(general_gallery.glob("*.jpn.png"))
    thumbs = []
    for path in static_pngs:
        with Image.open(path) as image:
            thumbnail = image.convert("RGB")
            thumbnail.thumbnail((240, 150))
            thumbs.append(thumbnail)
    if thumbs:
        sheet(thumbs, [p.name.split("__")[0] for p in static_pngs], columns=5).save(gallery / "general_overview.png")
    write_json(destination / "decode_report.json", report)
    print("TOTAL IMAGES", sum(e["images"] for e in report["resources"]),
          "FAILURES", len(report["failures"]), flush=True)


if __name__ == "__main__":
    main()
