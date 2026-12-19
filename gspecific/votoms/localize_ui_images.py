"""Compose the selected Votoms UI translations from BISCO.bmp."""

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    root = args.workspace
    inputs = root / "binary_inputs-pc98"
    table_path = Path(__file__).resolve().parents[2] / "font_table/font_table-kor-jin.json"
    table = json.loads(table_path.read_text(encoding="utf-8"))
    codes = {char: int(code, 16) for code, char in table.items()}
    font = Image.open(root / "BISCO.bmp").convert("L")

    def text_mask(text):
        width = sum(8 if char == " " else 16 for char in text)
        mask = Image.new("L", (width, 16))
        offset = 0
        for char in text:
            if char == " ":
                offset += 8
                continue
            prefix, suffix = divmod(codes[char], 256)
            col = (prefix - 0x81) * 2 + 1 + (suffix >= 0x9F)
            row = 33 + (suffix - 0x9F if suffix >= 0x9F else suffix - 0x40 - (suffix >= 0x80))
            glyph = ImageChops.invert(font.crop((col * 16, row * 16, col * 16 + 16, row * 16 + 16)))
            assert glyph.getbbox(), char
            mask.paste(glyph, (offset, 0))
            offset += 16
        return mask

    names = ["B17", "BASE_000", "SS04", "SPA", "SPB", "SPN", "SS00", "SS00C", "SS01", "SS02", "SS03"]
    names += [f"W{index:02}" for index in range(11)]
    report = []
    previews = []
    for name in names:
        source = inputs / f"{name}.jpn.png"
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        original = Image.open(source)
        image = original.copy()
        allowed = Image.new("L", image.size)
        edits = []

        def replace(box, text, fg=0, bg=8, pos=None, outline=False, white_shadow=False):
            x, y, right, bottom = box
            mask = text_mask(text) if text else None
            pos = pos or (x, y)
            if mask:
                assert pos[0] >= x and pos[1] >= y
                assert pos[0] + mask.width <= right and pos[1] + mask.height <= bottom, (name, text, box)
            image.paste(bg, box)
            allowed.paste(255, box)
            if mask:
                if white_shadow:
                    image.paste(15, (pos[0] + 1, pos[1] + 1), mask)
                if outline:
                    padded = Image.new("L", (mask.width + 2, 18))
                    padded.paste(mask, (1, 1))
                    image.paste(0, (pos[0] - 1, pos[1] - 1), padded.filter(ImageFilter.MaxFilter(3)))
                image.paste(fg, pos, mask)
            edits.append({"box": list(box), "text": text})

        stats = ["총중량", "일반이동력", "고속이동력"]
        if name == "B17":
            replace((128, 140, 192, 157), "제원", 0, pos=(144, 140), white_shadow=True)
            replace((32, 163, 128, 179), "무기 미장비")
            replace((168, 163, 248, 179), "무기 장비")
            for x in (24, 152):
                for y, text in zip((192, 216, 240), stats):
                    replace((x, y, x + len(text) * 16, y + 16), text)
        elif name == "BASE_000":
            replace((496, 60, 544, 76), "소지금", 15, 0)
            replace((496, 80, 528, 96), "최대", 15, 0)
            for y, text in zip(range(160, 261, 20), ["무기공격", "무기방어", "격투공격", "격투방어", "조종기술", "정비기술"]):
                replace((496, y, 560, y + 16), text, 15, 0)
        elif name in ("SPA", "SPB", "SPN", "SS00", "SS01"):
            x, y0 = (8, 32) if name.startswith("SP") else (168, 112)
            for y, text in zip(range(y0, y0 + 49, 24), stats):
                replace((x, y, x + len(text) * 16, y + 16), text)
        elif name == "SS00C":
            for x, y, text in [(8, 6, "화기"), (176, 6, "격투"), (8, 46, "조작성"), (176, 46, "출력")]:
                replace((x, y, x + len(text) * 16, y + 16), text)
            # Preserve the original English glyphs, including their outlines.
            english_boxes = [(14, 86, 33, 103), (46, 86, 74, 103)]
            replace((12, 84, 124, 104), "설정", 0, pos=(88, 86), white_shadow=True)
            for box in english_boxes:
                image.paste(original.crop(box), box)
        elif name.startswith("W"):
            labels = {
                "W00": (76, 116, "휴식"),
                "W01": (30, 162, "지지리움 채굴장"),
                "W02": (70, 122, "경호원"),
                "W03": (76, 116, "싸움"),
                "W04": (70, 122, "정비공"),
                "W05": (54, 138, "도박"),
                "W06": (76, 116, "이동"),
                "W07": (86, 138, "정비"),
                "W08": (76, 116, "승리"),
                "W09": (76, 116, "패배"),
                "W10": (70, 122, "부전패"),
            }
            left, right, text = labels[name]
            width = text_mask(text).width
            replace((left, 2, right, 20), text, pos=((left + right - width) // 2, 3), white_shadow=True)
        else:
            for y, text in zip((96, 200, 304), ["근거리", "중거리", "원거리"]):
                bg = original.getpixel((260, y))
                replace((268, y, 318, y + 16), text, 15, bg, pos=(269, y))
            replace((504, 96, 552, 112), {"SS02": "근거리", "SS03": "중거리", "SS04": "원거리"}[name])
            replace((448, 119, 561, 135), "정지 후 공격")
            rows = {
                "SS02": ["근거리 일반이동", "근거리 고속이동", "중거리 일반이동", "중거리 고속이동"],
                "SS03": ["근거리 일반이동", "근거리 고속이동", "중거리 일반이동", "중거리 고속이동", "원거리 일반이동", "원거리 고속이동"],
                "SS04": ["중거리 일반이동", "중거리 고속이동", "원거리 일반이동", "원거리 고속이동"],
            }[name]
            for y, text in zip(range(158, 354, 39), rows):
                replace((448, y, 576, y + 16), text)

        # Verify unchanged regions and lossless indexed PNG output.
        changed = ImageChops.difference(
            Image.frombytes("L", original.size, original.tobytes()),
            Image.frombytes("L", image.size, image.tobytes()),
        )
        assert not ImageChops.multiply(changed, ImageChops.invert(allowed)).getbbox(), name
        output = inputs / f"{name}.kor.png"
        image.save(output, optimize=False)
        with Image.open(output) as check:
            assert check.mode == original.mode == "P"
            assert check.size == original.size
            assert check.getpalette() == original.getpalette()
            assert check.tobytes() == image.tobytes()
        assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
        report.append({"source": str(source), "source_sha256": digest, "output": str(output), "edits": edits})
        preview = Image.new("RGB", (660, 430), "#333333")
        from PIL import ImageDraw
        ImageDraw.Draw(preview).text((10, 4), output.name, fill="white")
        preview.paste(image.convert("RGB"), (10, 24))
        previews.append(preview)
        print(output.name, "OK")

    work = root / "reverse/votoms/image_text_work"
    work.mkdir(parents=True, exist_ok=True)
    with (work / "translations.json").open("w", encoding="utf-8", newline="\r\n") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    sheet = Image.new("RGB", (1320, 430 * ((len(previews) + 1) // 2)), "#333333")
    for index, preview in enumerate(previews):
        sheet.paste(preview, ((index % 2) * 660, (index // 2) * 430))
    sheet.save(work / "kor_preview.png")


if __name__ == "__main__":
    main()
