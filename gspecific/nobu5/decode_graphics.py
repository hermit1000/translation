"""Decode Haouden base-game images with compatible PK codecs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image

from gspecific.nobu5.common import DEFAULT_WORKSPACE, save_json
from gspecific.nobu5pk import decode_graphics as codec
from gspecific.nobu5pk.encode_graphics import MAIN_DATE_PALETTE_8


def write_json(path, value):
    save_json(path, value, indent=2)


def extract_pack(source, input_root, output_root):
    # The base game has 22 records, unlike the PK sector table.
    data = source.read_bytes()
    starts = []
    start = 0
    while start < len(data):
        _, _, _, _, end = codec.decode_slogo_image(data, start, len(data))
        following = (end + 511) // 512 * 512
        if following > len(data):
            raise codec.DecodeError(f"truncated sector padding at {end:#x}")
        starts.append(start // 512)
        start = following
    previous = codec.PACK_SECTORS
    try:
        codec.PACK_SECTORS = tuple(starts)
        return codec.extract_pack_archive(source, input_root, output_root)
    finally:
        codec.PACK_SECTORS = previous


def extract_embedded(source, input_root, output_root):
    records = {
        "GRAPH.NB5": [
            (0x7E0, 32, 16, codec.GRAPH_KEYPAD_PALETTE_8, "out-of-range label"),
            (0xA20, 104, 100, codec.GRAPH_KEYPAD_PALETTE_8, "numeric keypad"),
        ],
        "MAIN.EXE": [(0x487E0, 144, 16, MAIN_DATE_PALETTE_8, "battle date labels")],
    }[source.name]
    data = source.read_bytes()
    directory = output_root / source.relative_to(input_root)
    directory.mkdir(parents=True, exist_ok=True)
    for start, width, height, palette, label in records:
        size = width // 8 * height * 3
        planar = data[start : start + size]
        if len(planar) != size:
            raise codec.DecodeError(f"{source.name}: truncated image at {start:#x}")
        indices = codec.decode_interleaved_planar(planar, width, height, 3)
        if codec.encode_interleaved_planar(indices, width, height, 3) != planar:
            raise codec.DecodeError(f"{source.name}: planar round-trip failed at {start:#x}")
        stem = f"{start:06x}"
        (directory / f"{stem}.pln.jpn.bin").write_bytes(planar)
        (directory / f"{stem}.idx.jpn.bin").write_bytes(indices)
        codec.save_png(directory / f"{stem}.jpn.png", indices, width, height, palette)
        write_json(
            directory / f"{stem}.meta.json",
            {
                "source": source.name,
                "offset": f"0x{start:06X}",
                "original_size": size,
                "width": width,
                "height": height,
                "planes": 3,
                "compression": "none",
                "plane_order": "BRG",
                "planar_layout": "interleaved",
                "bit_order": "msb-first",
                "stride": width // 8,
                "label": label,
                "palette": [f"#{r:02X}{g:02X}{b:02X}" for r, g, b in palette],
                "verification": "Exact image bytes matched to PK image; planar round-trip verified",
                "palette_source": "PK capture palette; base-game display colors need verification",
            },
        )
    return len(records)


def extract_open_title(source, input_root, output_root):
    """Extract the title composition; other OPEN animation records remain uncharted."""
    data = source.read_bytes()
    directory = output_root / source.name
    directory.mkdir(parents=True, exist_ok=True)
    # Verified against the user's 640x400 title capture at the placements below.
    # Opaque pixels in all three 4bpp records match that capture exactly.
    palette = [
        (0, 0, 0),
        (154, 0, 0),
        (101, 0, 0),
        (255, 0, 0),
        (0, 0, 117),
        (0, 0, 117),
        (0, 0, 117),
        (0, 0, 117),
        (0, 32, 48),
        (255, 239, 170),
        (255, 223, 117),
        (255, 186, 48),
        (223, 117, 0),
        (154, 48, 0),
        (223, 186, 207),
        (0, 0, 0),
    ]
    records = [
        (0x6600, 0, 0, "fire background upper", 3),
        (0xF400, 0, 200, "fire background lower", 3),
        (0x7FC00, 0, 40, "Nobunaga no Yabou title", 4),
        (0x87000, 0, 148, "Haouden subtitle and horizontal rules", 4),
        (0x8C000, 0, 256, "cavalry silhouettes", 4),
    ]
    decoded = {}
    for start, x, y, label, planes in records:
        if planes == 4:
            width, height, planar, indices, alpha, end = codec.decode_sopen_image(data, start)
        else:
            width, height, planar, indices, end = codec.decode_end_image(data, start)
            alpha = bytes([255]) * (width * height)
        stem = f"{start:06x}"
        if codec.encode_interleaved_planar(indices, width, height, planes) != planar:
            raise codec.DecodeError(f"OPEN image planar round-trip failed at {start:#x}")
        (directory / f"{stem}.cmp.jpn.bin").write_bytes(data[start:end])
        (directory / f"{stem}.pln.jpn.bin").write_bytes(planar)
        (directory / f"{stem}.idx.jpn.bin").write_bytes(indices)
        rgba = bytes(value for index, opacity in zip(indices, alpha) for value in (*palette[index], opacity))
        picture = Image.frombytes("RGBA", (width, height), rgba)
        picture.save(directory / f"{stem}.jpn.png")
        decoded[start] = picture
        write_json(
            directory / f"{stem}.meta.json",
            {
                "source": source.name,
                "offset": f"0x{start:06X}",
                "original_size": end - start,
                "width": width,
                "height": height,
                "planes": planes,
                "label": label,
                "compression": "sopen-rle-lz" if planes == 4 else "end-rle-lz",
                "planar_layout": "interleaved",
                "plane_order": "BRGI" if planes == 4 else "BRG",
                "bit_order": "msb-first",
                "stride": width // 8,
                "screen_position": [x, y],
                "palette": [f"#{r:02X}{g:02X}{b:02X}" for r, g, b in palette[: 1 << planes]],
                "palette_source": "User's title capture; opaque title/subtitle/cavalry pixels match exactly",
                "unknown_palette_indices": [15] if planes == 4 else [],
                "note": "Storage block, not a complete visual object; title continues across 07FC00/087000.",
            },
        )
    # Viewing aids only: keep the five original blocks unchanged for encoding.
    joined = Image.new("RGBA", (640, 216))
    joined.paste(decoded[0x7FC00], (0, 0))
    joined.paste(decoded[0x87000], (0, 108))
    joined.save(directory / "_preview_title_joined.jpn.png")
    screen = Image.new("RGBA", (640, 400), (0, 0, 0, 255))
    for start, x, y, _, _ in records:
        screen.alpha_composite(decoded[start], (x, y))
    screen.save(directory / "_preview_final.jpn.png")
    return len(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--only", nargs="+", help="Decode only these source filenames")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    source = workspace / "jpn-pc98"
    output = workspace / "image-pc98"
    output.mkdir(parents=True, exist_ok=True)
    results = []
    jobs = [
        ("END.DAT", codec.extract_end_archive),
        ("M_CHIKEI.NB5", codec.extract_map_directions),
        ("ITEM.NB5", codec.extract_item_archive),
        ("KAO.NB5", codec.extract_portrait_archive),
        ("KANJI.NB5", codec.extract_kanji),
        ("PACK.NB5", extract_pack),
        ("GRAPH.NB5", extract_embedded),
        ("MAIN.EXE", extract_embedded),
        ("OPEN.DAT", extract_open_title),
    ]
    if args.only:
        jobs = [(name, extract) for name, extract in jobs if name in args.only]
        report_path = output / "decode_report.json"
        if report_path.exists():
            results = [
                row for row in json.loads(report_path.read_text(encoding="utf-8")) if row["file"] not in args.only
            ]
    for name, extract in jobs:
        try:
            count = extract(source / name, source, output)
            results.append(dict(file=name, status="decoded", images=count))
            if name == "OPEN.DAT":
                results[-1]["status"] = "title_composition_decoded"
                results[-1]["note"] = "Other opening animation records still require extraction"
        except (codec.DecodeError, OSError, ValueError, IndexError) as error:
            results.append(dict(file=name, status="failed", error=str(error)))
        print(results[-1], flush=True)
    # PK addresses and palette references are not verified for the base executable.
    for metadata in output.rglob("*.meta.json"):
        value = json.loads(metadata.read_text(encoding="utf-8"))
        if value.get("source") != "OPEN.DAT":
            value["base_game_note"] = (
                "Decoded using PK-compatible codec. PK executable references and color palettes require base-game verification."
            )
        write_json(metadata, value)
    write_json(output / "decode_report.json", results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
