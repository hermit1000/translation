"""Replace equipment/status sprite-sheet labels with doubled bitmap glyphs."""

import argparse
from pathlib import Path

from PIL import Image

from module.font_image import return_img_roi
from module.font_table import FontTable
from gspecific.raidy.scripts import DEFAULT_WORKSPACE, sha256, write_json


CODE_ROOT = Path(__file__).resolve().parents[2]


def build(workspace, font_bitmap):
    source = workspace / "binary_inputs-pc98/PARTS.jpn.png"
    table = FontTable(CODE_ROOT / "font_table/font_table-kor-jin.json")
    labels = [("장비", 506, 256, (504, 256, 540, 273)),
              ("상태", 546, 256, (544, 256, 580, 273))]
    with Image.open(source) as original, Image.open(font_bitmap) as font:
        if original.mode != "P" or original.size != (640, 400) or font.size != (2048, 2048):
            raise ValueError("Unexpected sprite sheet/font format")
        result = original.copy()
        palette = original.getpalette()
        if palette[15:18] != [136, 85, 34] or palette[45:48] != [255, 255, 255]:
            raise ValueError("Expected original chestnut/white palette slots")
        for text, x, y, region in labels:
            mask = Image.new("L", (32, 16), 0)
            for index, character in enumerate(text):
                code = table.get_code(character)
                y0, y1, x0, x1 = return_img_roi(code)
                tile = font.crop((x0, y0, x1, y1)).convert("L")
                ink = tile.point(lambda value: 255 if value == 0 else 0)
                if not ink.getbbox():
                    raise ValueError(f"Empty glyph: {character}")
                mask.paste(ink, (index * 16, 0))
            result.paste(15, region)
            result.paste(5, (x, y, x + 32, y + 16), mask)
            result.paste(5, (x + 1, y, x + 33, y + 16), mask)
        before, after = original.tobytes(), result.tobytes()
        changed = 0
        for offset, (a, b) in enumerate(zip(before, after)):
            if a != b:
                x, y = offset % 640, offset // 640
                if not any(box[0] <= x < box[2] and box[1] <= y < box[3] for _, _, _, box in labels):
                    raise ValueError("Pixels outside equipment/status labels changed")
                changed += 1
        outputs = []
        for suffix in ("", "-cd"):
            root = workspace / f"binary_inputs-pc98{suffix}"
            other_path = root / "PARTS.jpn.png"
            if not other_path.exists():
                continue
            with Image.open(other_path) as other:
                if other.mode != original.mode or other.size != original.size or other.tobytes() != before or other.getpalette() != palette:
                    raise ValueError("HD/CD original PARTS images differ")
            target = root / "PARTS.kor.png"
            if target.exists():
                raw = target.read_bytes()
                backup = workspace / ".tmp/parts-labels" / ("cd" if suffix else "hd") / f"PARTS.kor.{sha256(raw)[:12]}.png"
                backup.parent.mkdir(parents=True, exist_ok=True)
                if not backup.exists():
                    backup.write_bytes(raw)
            result.save(target)
            with Image.open(target) as saved:
                if saved.tobytes() != after or saved.getpalette() != palette or saved.mode != "P":
                    raise ValueError("Saved image validation failed")
            outputs.append(str(target))
        report = dict(source=str(source), source_sha256=sha256(source.read_bytes()),
                      font_bitmap=str(font_bitmap), font_sha256=sha256(font_bitmap.read_bytes()),
                      color=[136, 85, 34], duplicate_offset=[1, 0],
                      labels=[dict(text=text, x=x, y=y, region=list(box)) for text, x, y, box in labels],
                      changed_pixels=changed, unchanged_outside_labels=True,
                      palette_preserved=True, outputs=outputs)
        write_json(workspace / "reverse/raidy/parts_labels_validation.json", report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--font-bitmap", type=Path, required=True)
    args = parser.parse_args()
    report = build(args.workspace.resolve(), args.font_bitmap.resolve())
    print(f"Saved {len(report['outputs'])} PNGs; changed {report['changed_pixels']} label pixels")


if __name__ == "__main__":
    main()
