"""Create indexed name-font candidates without selecting them for encoding."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


WORKSPACE = Path('C:/work_han/workspace6')
FONTS = Path('C:/work_han/font_graph/ext/나눔')
NAMES = [('IHI_NAME', '아이히메'), ('KUZ_NAME', '쿠즈하'),
         ('OTK_NAME', '오토코마'), ('RAI_NAME', '라이카'), ('RUK_NAME', '루키아')]


def name_mask(text, font_path, width, height):
    # Render large and smooth first; retain only black/white after bilinear scaling.
    scale = 4
    font = ImageFont.truetype(str(font_path), 48 * scale)
    box = font.getbbox(text)
    high = Image.new('L', (box[2] - box[0], box[3] - box[1]))
    ImageDraw.Draw(high).text((-box[0], -box[1]), text, font=font, fill=255)
    # 36px per syllable for four-character names; preserve a similar cell width
    # for three-character names rather than stretching them across the canvas.
    target_width = min(width - 8, 36 * len(text))
    target_height = min(height - 5, 42)
    gray = high.resize((target_width, target_height), Image.Resampling.BILINEAR)
    return gray.point(lambda value: 255 if value >= 112 else 0)


def main():
    directory = WORKSPACE / 'binary_inputs-pc98'
    palette = [channel * 17 for channel in range(16) for _ in range(3)] + [0] * (768 - 48)
    labels = ImageFont.truetype(str(FONTS / 'NanumGothic.ttf'), 18)
    sheet = Image.new('RGB', (800, 620), '#eeeeee')
    draw = ImageDraw.Draw(sheet)
    draw.text((20, 8), '원본 크기 152×47~48 / 아래는 2배 확대 / threshold 112', font=labels, fill='black')
    for column, stem in enumerate(('NanumGothicBold', 'NanumMyeongjoBold')):
        left = 20 + column * 390
        draw.text((left, 38), stem, font=labels, fill='black')
        for row, (member, text) in enumerate(NAMES):
            source = Image.open(directory / f'RK1.NSX__{member}.jpn.png')
            width, height = source.size
            mask = name_mask(text, FONTS / f'{stem}.ttf', width, height)
            image = Image.new('P', source.size, 13)
            image.putpalette(palette)
            x = (width - mask.width) // 2
            y = (height - mask.height - 1) // 2
            # Match the original exactly: a one-pixel four-neighbor outline.
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                image.paste(15, (x + dx, y + dy), mask)
            image.paste(0, (x, y), mask)
            output = directory / f'RK1.NSX__{member}_{stem}_kor.png'
            image.save(output)
            saved = Image.open(output)
            assert saved.mode == 'P' and saved.size == source.size
            assert set(saved.getdata()) == {0, 13, 15}
            top = 70 + row * 108
            draw.text((left, top), f'{text} ({member})', font=labels, fill='black')
            sheet.paste(image.convert('RGB').resize((width * 2, height * 2), Image.Resampling.NEAREST), (left, top + 23))
            print(output.name)
    preview = directory / 'name_font_comparison.png'
    sheet.save(preview)
    print(preview)


if __name__ == '__main__':
    main()
