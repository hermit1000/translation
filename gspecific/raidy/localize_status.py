"""Compose the status label from an existing bitmap font, preserving UI pixels."""

import argparse
from pathlib import Path

from PIL import Image

from module.font_image import return_img_roi
from module.font_table import FontTable
from gspecific.raidy.scripts import DEFAULT_WORKSPACE, sha256, write_json


CODE_ROOT = Path(__file__).resolve().parents[2]


def build(workspace, font_bitmap):
    source = workspace / "binary_inputs-pc98/BASE.jpn.png"
    font_table = FontTable(CODE_ROOT / "font_table/font_table-kor-jin.json")
    with Image.open(source) as original, Image.open(font_bitmap) as font:
        if original.mode != "P" or original.size != (640, 400) or font.size != (2048, 2048):
            raise ValueError("Unexpected indexed UI or font bitmap dimensions")
        result = original.copy()
        palette = original.getpalette()
        if palette[:3] != [0, 0, 0] or palette[15:18] != [136, 85, 34]:
            raise ValueError("Expected original black/chestnut palette slots")
        glyphs = []
        mask = Image.new("L", (32, 16), 0)
        for index, character in enumerate("상태"):
            code = font_table.get_code(character)
            y0, y1, x0, x1 = return_img_roi(code)
            tile = font.crop((x0, y0, x1, y1)).convert("L")
            ink = tile.point(lambda value: 255 if value == 0 else 0)
            if not ink.getbbox():
                raise ValueError(f"Empty bitmap glyph: {character}")
            mask.paste(ink, (index * 16, 0))
            glyphs.append(dict(character=character, code=code, font_box=[x0, y0, x1, y1]))
        # White is the original flat status-panel background. Use its palette
        # index rather than RGB quantization; all other palette entries survive.
        region = (24, 168, 64, 190)
        white = original.getpixel((24, 168))
        if palette[white * 3:white * 3 + 3] != [255, 255, 255]:
            raise ValueError("Status background is not white")
        result.paste(white, region)
        result.paste(5, (26, 171, 58, 187), mask)  # One-pixel chestnut shadow.
        result.paste(0, (25, 170, 57, 186), mask)  # Exact black font pixels.
        before, after = original.tobytes(), result.tobytes()
        changed = []
        for offset, (a, b) in enumerate(zip(before, after)):
            if a != b:
                x, y = offset % 640, offset // 640
                if not (region[0] <= x < region[2] and region[1] <= y < region[3]):
                    raise ValueError("Pixels outside status label changed")
                changed.append((x, y))
        if result.getpalette() != palette:
            raise ValueError("UI palette changed")
        outputs = []
        for suffix in ("", "-cd"):
            folder = workspace / f"binary_inputs-pc98{suffix}"
            candidate = folder / "BASE.jpn.png"
            if not candidate.is_file():
                continue
            with Image.open(candidate) as other:
                if other.mode != original.mode or other.size != original.size or other.tobytes() != before or other.getpalette() != palette:
                    raise ValueError("HD/CD original BASE images differ")
            target = folder / "BASE.kor.png"
            if target.exists():
                old = target.read_bytes()
                backup = workspace / ".tmp/status-image" / ("cd" if suffix else "hd") / f"BASE.kor.{sha256(old)[:12]}.png"
                backup.parent.mkdir(parents=True, exist_ok=True)
                if not backup.exists():
                    backup.write_bytes(old)
            result.save(target)
            with Image.open(target) as saved:
                if saved.mode != "P" or saved.size != (640, 400) or saved.tobytes() != after or saved.getpalette() != palette:
                    raise ValueError("Saved indexed PNG differs")
            outputs.append(str(target))
        report = dict(source=str(source), source_sha256=sha256(source.read_bytes()),
                      font_bitmap=str(font_bitmap), font_sha256=sha256(font_bitmap.read_bytes()),
                      glyphs=glyphs, region=list(region), changed_pixels=len(changed),
                      colors=dict(text=[0, 0, 0], shadow=[136, 85, 34]),
                      unchanged_outside_region=True, palette_preserved=True, outputs=outputs)
        write_json(workspace / "reverse/raidy/status_image_validation.json", report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--font-bitmap", type=Path, required=True)
    args = parser.parse_args()
    report = build(args.workspace.resolve(), args.font_bitmap.resolve())
    print(f"Saved {len(report['outputs'])} indexed PNGs; changed only {report['changed_pixels']} status pixels")


if __name__ == "__main__":
    main()
