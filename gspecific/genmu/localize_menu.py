"""Render GENMU menu Korean text with the matching PC-98 bitmap font."""

import argparse
import json
from pathlib import Path

from PIL import Image, ImageChops

from module.font_image import return_img_roi


CODE_ROOT = Path(__file__).resolve().parents[2]
NAMES = ("GOFF01", "GOFF02", "GON01", "GON02",
         "MENU41", "MENU42", "MENU51", "MENU52")
OPTIONS = ("게임 속도", "대전 상황 표시", "획득 패 표시",
           "그래픽 끔", "게임 저장", "게임 종료", "취소")


def text_mask(text, font, codes):
    width = sum(8 if char == " " else 16 for char in text)
    mask = Image.new("L", (width, 16))
    x = 0
    for char in text:
        if char == " ":
            x += 8
            continue
        code = codes[char]
        y0, y1, x0, x1 = return_img_roi(code)
        glyph = ImageChops.invert(font.crop((x0, y0, x1, y1)).convert("L"))
        if not glyph.getbbox():
            raise ValueError(f"Empty glyph: {char!r} ({code})")
        mask.paste(glyph, (x, 0))
        x += 16
    return mask


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    workspace = args.workspace
    inputs = workspace / "binary_inputs-pc98"
    table = json.loads(
        (CODE_ROOT / "font_table/font_table-kor-jin.json").read_text(encoding="utf-8")
    )
    codes = {char: code for code, char in table.items()}
    with Image.open(workspace / "ThinDungGeunMo.bmp") as image:
        font = image.copy()
    if font.size != (2048, 2048):
        raise ValueError(f"Unexpected font atlas size: {font.size}")

    for name in NAMES:
        source = inputs / f"GENM1.NSX__{name}.jpn.png"
        with Image.open(source) as original:
            if original.mode != "P":
                raise ValueError(f"Expected indexed PNG: {source}")
            result = original.copy()
            palette = original.getpalette()
            size = original.size
        allowed = Image.new("L", size)

        if name.startswith(("GOFF", "GON")):
            box = (12 if name.endswith("02") else 0, 0, size[0], size[1])
            result.paste(2, box)
            allowed.paste(255, box)
            text = "그래픽 끔" if name.startswith("GOFF") else "그래픽 켬"
            rows = [(4, text)]
            area = (16, size[0] - 4)
            foreground = 10 if name.endswith("02") else 15
            shadow = 0
        elif name.startswith("MENU4"):
            box = (12, 16, 100, 176) if name == "MENU41" else (12, 0, 96, 160)
            result.paste(13, box)
            allowed.paste(255, box)
            top = 16 if name == "MENU41" else 0
            rows = [(top + index * 16, f"음악 {index + 1}") for index in range(9)]
            rows.append((top + 144, "취소"))
            area = (16, 96 if name == "MENU41" else 92)
            foreground = 0
            shadow = 15 if name == "MENU41" else 10
        else:
            box = (16, 16, 144, 176) if name == "MENU51" else (14, 0, 144, 168)
            result.paste(2, box)
            allowed.paste(255, box)
            top = 16 if name == "MENU51" else 0
            rows = [(top + index * 24, label) for index, label in enumerate(OPTIONS)]
            area = (16, 144)
            foreground = 15 if name == "MENU51" else 10
            shadow = 0

        for y, label in rows:
            mask = text_mask(label, font, codes)
            x = (area[0] + area[1] - mask.width) // 2
            if x < box[0] or x + mask.width > box[2] or y < box[1] or y + 16 > box[3]:
                raise ValueError(f"Text does not fit {name}: {label!r}")
            if x + mask.width + 1 <= box[2] and y + 17 <= box[3]:
                result.paste(shadow, (x + 1, y + 1), mask)
            result.paste(foreground, (x, y), mask)

        with Image.open(source) as original:
            changed = ImageChops.difference(
                Image.frombytes("L", size, original.tobytes()),
                Image.frombytes("L", size, result.tobytes()),
            )
            if ImageChops.multiply(changed, ImageChops.invert(allowed)).getbbox():
                raise ValueError(f"Pixels changed outside text area: {name}")
        output = inputs / f"GENM1.NSX__{name}.kor.png"
        result.save(output, optimize=False)
        with Image.open(output) as check:
            if (check.mode != "P" or check.size != size
                    or check.getpalette() != palette or max(check.tobytes()) > 15):
                raise ValueError(f"Invalid indexed output: {output}")
        print(output.name)


if __name__ == "__main__":
    main()
