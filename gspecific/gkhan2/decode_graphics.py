"""Decode verified PC-98 graphics: python -m gspecific.gkhan2.decode_graphics."""

import argparse
import json
from pathlib import Path

from gspecific.gkhan2.pc98_image_codec import ARCHIVES, decode_planar, read_frames


def write_json(path: Path, value: object) -> None:
    with path.open("w", encoding="utf-8", newline="\r\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def decode_archive(source: Path, output: Path) -> int:
    data = source.read_bytes()
    frames = read_frames(data)
    output.mkdir(parents=True, exist_ok=True)
    for frame in frames:
        stem = output / frame.stem
        image, pixels = decode_planar(frame.planar, frame.width, frame.height)
        image.save(f"{stem}.jpn.png")
        Path(f"{stem}.cmp.jpn.bin").write_bytes(data[frame.offset:frame.offset + frame.encoded_size])
        Path(f"{stem}.pln.jpn.bin").write_bytes(frame.planar)
        Path(f"{stem}.idx.jpn.bin").write_bytes(pixels)
        write_json(Path(f"{stem}.meta.json"), {
            "source": source.name, "offset": f"0x{frame.offset:06X}",
            "original_size": frame.encoded_size, "stored_size": frame.stored_size,
            "padding_byte": 0, "header_size": 4, "width": frame.width,
            "height": frame.height, "bpp": 3, "layout": "interleaved",
            "compression": "koei-0x96-vertical-copy", "literal_rows": 2,
            "vertical_copy_rows": 2, "palette": image.getpalette()[:24],
        })
    print(f"{source.name}: {len(frames)} images")
    return len(frames)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path("C:/work_han/workspace2"))
    parser.add_argument("--files", nargs="+", choices=ARCHIVES, default=list(ARCHIVES))
    args = parser.parse_args()
    for name in args.files:
        decode_archive(args.workspace / "jpn-pc98" / name, args.workspace / "image-pc98" / name)


if __name__ == "__main__":
    main()
