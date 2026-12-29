"""Render Korean settings labels with bilinear scaling and thresholding."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


WORKSPACE = Path('C:/work_han/workspace6')
DIRECTORY = WORKSPACE / 'binary_inputs-pc98'
FONT = Path('C:/work_han/font_graph/ext/나눔/NanumGothic.ttf')
SCALE = 4


def mask(text):
    width = sum(12 if char == ' ' else 24 for char in text)
    large = Image.new('L', (width * SCALE, 24 * SCALE))
    font = ImageFont.truetype(str(FONT), 24 * SCALE)
    x = 0
    for char in text:
        if char == ' ':
            x += 12 * SCALE
            continue
        box = font.getbbox(char)
        glyph = Image.new('L', (box[2] - box[0], box[3] - box[1]))
        ImageDraw.Draw(glyph).text((-box[0], -box[1]), char, font=font, fill=255)
        # Fill the original 24px cell while leaving a 1px separation.
        glyph = glyph.resize((23 * SCALE, 23 * SCALE), Image.Resampling.BILINEAR)
        large.paste(glyph, (x, 0))
        x += 24 * SCALE
    small = large.resize((width, 24), Image.Resampling.BILINEAR)
    return small.point(lambda value: 255 if value >= 128 else 0)


def label(image, text, x, y, color):
    image.paste(color, (x, y), mask(text))


def main():
    outputs = []
    for name in ('CONFIG', 'CONFIG2', 'CONFIG3', 'INTRO1', 'INTRO2', 'KINJITE'):
        source = Image.open(DIRECTORY / f'RK1.NSX__{name}.jpn.png')
        image = source.copy()
        background = 15 if name.startswith('INTRO') or name == 'KINJITE' else 0
        color = {'CONFIG': 15, 'CONFIG2': 13, 'CONFIG3': 15,
                 'INTRO1': 10, 'INTRO2': 13, 'KINJITE': 13}[name]
        draw = ImageDraw.Draw(image)
        if name == 'CONFIG':
            for text, right, y in [('화투 설정', 358, 32),
                                   ('게임 속도', 280, 96),
                                   ('메시지 속도', 280, 152),
                                   ('테크니션 모드', 280, 208),
                                   ('금지 패', 280, 264)]:
                if y == 32:
                    draw.rectangle((244, y, 363, y + 23), fill=background)
                else:
                    draw.rectangle((64, y, 279, y + 23), fill=background)
                label(image, text, right - mask(text).width, y, color)
            for y in (96, 152):
                for x, text in ((328, '느림'), (400, '보통'), (472, '빠름')):
                    draw.rectangle((x, y, x + 47, y + 23), fill=background)
                    label(image, text, x, y, color)
            draw.rectangle((264, 344, 335, 367), fill=background)
            label(image, '종  료', 264, 344, color)
        elif name == 'KINJITE':
            for text, x, y, width in [('금지 패', 78, 0, 84),
                                       ('삼광', 0, 40, 72),
                                       ('우사광', 0, 72, 72),
                                       ('월견주', 0, 104, 72),
                                       ('화견주', 0, 136, 72),
                                       ('종  료', 80, 176, 82)]:
                draw.rectangle((x, y, x + width - 1, y + 23), fill=background)
                label(image, text, x, y, color)
        else:
            for text, y in [('느림', 0), ('보통', 24), ('빠름', 48), ('종  료', 120)]:
                draw.rectangle((0, y, 71, y + 23), fill=background)
                label(image, text, 8 if y < 72 else 0, y, color)
        output = DIRECTORY / f'RK1.NSX__{name}_kor.png'
        image.save(output)
        saved = Image.open(output)
        assert saved.mode == 'P' and saved.size == source.size
        assert saved.getpalette() == source.getpalette()
        assert set(saved.getdata()) <= {background, color}
        outputs.append(saved.convert('RGB'))
        print(output)
    preview = Image.new('RGB', (1000, 660), '#555555')
    for image, position in zip(outputs, ((0, 0), (650, 0), (750, 0),
                                         (650, 210), (750, 210), (0, 430))):
        preview.paste(image, position)
    preview.save(WORKSPACE / 'capture/font_compare/settings_kor.png')


if __name__ == '__main__':
    main()
