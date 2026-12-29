"""Rebuild indexed Korean UI assets with configurable bitmap stroke and position."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
from gspecific.genmu.encode_dialogue import FONT_TABLE

ASSETS = Path(__file__).with_name("assets")


def lettering_mask(root, stem):
    name = f"BB1.NSX__{stem}.mask.png"
    local = root / name
    return local if local.exists() else ASSETS / name

RECTS = {
    "JANLE": [(260, 90, 395, 116), (452, 90, 587, 116),
              (356, 146, 491, 172), (260, 202, 395, 228),
              (452, 202, 587, 228)],
    "BTL000": [(354, 55, 370, 72), (418, 55, 435, 72),
               (465, 55, 495, 72), (546, 55, 562, 72)],
    "BTL0TS": [(344, 33, 360, 50), (408, 33, 425, 50),
               (455, 33, 485, 50), (536, 33, 553, 50)],
}



def restore_backgrounds(workspace, stems):
    root = workspace / "binary_inputs-pc98"
    for stem, rectangles in RECTS.items():
        if stem not in stems:
            continue
        src = root / f"BB1.NSX__{stem}.jpn.png"
        image = Image.open(src)
        assert image.mode == "P" and image.size == (640, 400)
        background = image.copy()
        low, high = (6, 10) if stem == "JANLE" else (6, 11)
        changed = 0
        for left, top, right, bottom in rectangles:
            # Background checkerboard phase is fixed by absolute x+y parity.
            for y in range(top, bottom):
                for x in range(left, right):
                    old = image.getpixel((x, y))
                    if stem == "JANLE":
                        expected = high if (x + y) % 2 == 0 else low
                    elif stem == "BTL000":
                        expected = low if (x + y) % 2 == 0 else high
                    else:
                        expected = low if (x + y) % 2 == 1 else high
                    if old != expected:
                        background.putpixel((x, y), expected)
                        changed += 1
        assert changed > 0
        assert background.getpalette() == image.getpalette()
        dest = root / f"BB1.NSX__{stem}.bg.png"
        background.save(dest)
        verified = Image.open(dest)
        assert verified.mode == "P" and verified.size == image.size
        assert verified.tobytes() == background.tobytes()
        print(f"{dest.name}: restored {changed} glyph pixels")


def glyph(font, codes, char):
    code = int(codes[char], 16)
    lead, trail = divmod(code, 256)
    col = (lead - 0x81) * 2 + 1 + (trail >= 0x9F)
    row = 33 + (trail - 0x9F if trail >= 0x9F else trail - 0x40 - (trail >= 0x80))
    return ImageChops.invert(font.crop((col * 16, row * 16, col * 16 + 16, row * 16 + 16)).convert("L"))




def render_counters(workspace, font_bitmap, font_table, stroke_right=1, offset_y=1):
    root = workspace / "binary_inputs-pc98"
    font = Image.open(font_bitmap)
    if font.size != (2048, 2048) or font.mode != "1":
        raise ValueError("Expected a 2048x2048 monochrome bitmap font atlas")
    if not 0 <= stroke_right <= 2 or not -1 <= offset_y <= 1:
        raise ValueError("Stroke must be 0..2; vertical offset must be -1..1")
    table = json.loads(font_table.read_text(encoding="utf-8"))
    codes = {char: code for code, char in table.items()}
    for stem, top, positions in (
        ("BTL000", 55, ((354, "제"), (418, "문"), (465, "잔"), (481, "여"), (546, "문"))),
        ("BTL0TS", 33, ((344, "제"), (408, "문"), (455, "잔"), (471, "여"), (536, "문"))),
    ):
        top += offset_y
        source = Image.open(root / f"BB1.NSX__{stem}.bg.png")
        image = source.copy()
        assert image.mode == "P" and image.size == (640, 400)
        for left, char in positions:
            mask = glyph(font, codes, char)
            assert mask.getbbox(), char
            thick = Image.new("L", (16 + stroke_right, 16))
            for shift in range(stroke_right + 1):
                shifted = Image.new("L", thick.size)
                shifted.paste(mask, (shift, 0))
                thick = ImageChops.lighter(thick, shifted)
            mask = thick
            for y in range(16):
                for x in range(mask.width):
                    if mask.getpixel((x, y)) > 127:
                        image.putpixel((left + x, top + y), 15)
        output = root / f"BB1.NSX__{stem}.kor.png"
        image.save(output)
        verified = Image.open(output)
        assert verified.mode == "P" and verified.size == source.size
        assert verified.getpalette() == source.getpalette()
        print(output)


def render_genres(workspace, font_path=None, mask_path=None):
    root = workspace / "binary_inputs-pc98"
    background = Image.open(root / "BB1.NSX__JANLE.bg.png")
    assert background.mode == "P" and background.size == (640, 400)
    if font_path is None:
        mask = Image.open(mask_path or lettering_mask(root, "JANLE")).convert("L")
        if mask.size != background.size or not set(mask.tobytes()) <= {0, 255}:
            raise ValueError("Expected a 640x400 binary genre lettering mask")
        image = background.copy()
        image.paste(15, (0, 0), mask)
        output = root / "BB1.NSX__JANLE.kor.png"
        image.save(output)
        print(output)
        return
    font = ImageFont.truetype(str(font_path), 24)
    image = background.copy()
    buttons = [
        ((256, 86, 400, 121), "놀이"),
        ((448, 86, 592, 121), "일반 교양"),
        ((352, 142, 496, 177), "운동"),
        ((256, 198, 400, 233), "영상 TV"),
        ((448, 198, 592, 233), "성인"),
    ]

    for box, label in buttons:
        left, top, right, bottom = box
        bbox = font.getbbox(label)
        width, height = bbox[2] - bbox[0], bbox[3] - bbox[1]
        mask = Image.new("L", (width + 2, height + 2))
        ImageDraw.Draw(mask).text((1 - bbox[0], 1 - bbox[1]), label, font=font, fill=255)
        # Quantize the Bold font directly; do not thin or filter its strokes.
        binary = mask.point(lambda value: 255 if value >= 175 else 0)
        thin = binary
        x0 = (left + right - thin.width) // 2
        y0 = (top + bottom - thin.height) // 2
        for y in range(thin.height):
            for x in range(thin.width):
                if thin.getpixel((x, y)):
                    image.putpixel((x0 + x, y0 + y), 15)

    output = root / "BB1.NSX__JANLE.kor.png"
    image.save(output)
    verified = Image.open(output)
    assert verified.mode == "P" and verified.size == background.size
    assert verified.getpalette() == background.getpalette()
    print(output)


def render_title(workspace, mask_path=None):
    root = workspace / "binary_inputs-pc98"
    source = Image.open(root / "BB1.NSX__TITLE.jpn.png")
    background = Image.open(root / "BB1.NSX__TITLE.bg.png").convert("RGB")
    mask = Image.open(mask_path or lettering_mask(root, "TITLE")).convert("L")
    assert source.mode == "P" and source.size == background.size == (544, 194)
    if mask.size != (209, 50) or not set(mask.tobytes()) <= {0, 255} or not mask.getbbox():
        raise ValueError("Expected a nonempty 209x50 binary title mask")
    border = mask.filter(ImageFilter.MaxFilter(3))

    palette = source.getpalette()
    colors = {tuple(palette[i * 3:i * 3 + 3]): i for i in range(16)}
    result = Image.new("P", source.size)
    result.putpalette(palette)
    for y in range(result.height):
        for x in range(result.width):
            rgb = background.getpixel((x, y))
            if rgb not in colors:
                raise ValueError(f"Background color absent from source palette: {rgb}")
            result.putpixel((x, y), colors[rgb])

    x0, y0 = 156, 0
    # Dark offset shadow, pale yellow outline, red interior.
    for y in range(mask.height):
        for x in range(mask.width):
            if border.getpixel((x, y)) and x0 + x + 1 < result.width and y0 + y + 2 < result.height:
                result.putpixel((x0 + x + 1, y0 + y + 2), 11)
    for y in range(mask.height):
        for x in range(mask.width):
            if border.getpixel((x, y)):
                result.putpixel((x0 + x, y0 + y), 2)
            if mask.getpixel((x, y)):
                result.putpixel((x0 + x, y0 + y), 12)

    output = root / "BB1.NSX__TITLE.kor.png"
    result.save(output)
    verified = Image.open(output)
    assert verified.mode == "P" and verified.size == source.size
    assert verified.getpalette() == source.getpalette()
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--targets", choices=("counters", "genres", "title"), nargs="+", default=["counters"])
    parser.add_argument("--font-bitmap", type=Path)
    parser.add_argument("--font-table", type=Path, default=FONT_TABLE)
    parser.add_argument("--genre-font", type=Path, help="TTF/OTF font for genre buttons")
    parser.add_argument("--genre-mask", type=Path, help="640x400 binary genre lettering mask")
    parser.add_argument("--title-mask", type=Path, help="209x50 binary title lettering mask")
    parser.add_argument("--stroke-right", type=int, default=1)
    parser.add_argument("--offset-y", type=int, default=1)
    args = parser.parse_args()
    stems = set()
    if "counters" in args.targets:
        stems.update(("BTL000", "BTL0TS"))
    if "genres" in args.targets:
        stems.add("JANLE")
    restore_backgrounds(args.workspace, stems)
    if "counters" in args.targets:
        render_counters(args.workspace, args.font_bitmap or args.workspace / "ThinDungGeunMo.bmp", args.font_table, args.stroke_right, args.offset_y)
    if "genres" in args.targets:
        render_genres(args.workspace, args.genre_font, args.genre_mask)
    if "title" in args.targets:
        render_title(args.workspace, args.title_mask)


if __name__ == "__main__":
    main()
