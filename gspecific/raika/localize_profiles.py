"""Render translated character introductions as original-sized one-bit masks."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


WORKSPACE = Path('C:/work_han/workspace6')
FONT = Path('C:/work_han/font_graph/ext/나눔/NanumGothicBold.ttf')
LINES = {
    'IHI': ['저, 화투는 서툴러서', '부끄러워요. 부디', '괴롭히지 말아 줘요.'],
    'OTK': ['제게 이겨도 져도', '즐거운 일이', '기다리고 있답니다.'],
    'KUZ': ['난 뭐든 최선을 다해.', '조심하지 않으면', '너도… 알지?'],
    'RAI': ['점수패에만', '신경 쓰다 보면,', '발밑이 허술해져요.'],
    'RUK': ['루키아는 월견주랑', '화견주를 정말 좋아해.', '방심하면 안 돼!'],
}


def advance(char):
    if char == ' ':
        return 6
    return 8 if ord(char) < 128 else 24


def text_mask(text):
    scale = 8
    font = ImageFont.truetype(str(FONT), 24 * scale)
    bbox = font.getbbox('가나다라마바사아자차카타파하')
    width = sum(advance(char) for char in text)
    high = Image.new('L', (width * scale, 23 * scale))
    x = 0
    for char in text:
        cell = advance(char) * scale
        if char != ' ':
            glyph_box = font.getbbox(char)
            glyph = Image.new('L', (max(1, glyph_box[2] - glyph_box[0]), bbox[3] - bbox[1]))
            ImageDraw.Draw(glyph).text((-glyph_box[0], -bbox[1]), char, font=font, fill=255)
            ink_width = 22 * scale if ord(char) >= 128 else min(cell - scale, glyph.width)
            glyph = glyph.resize((ink_width, 23 * scale), Image.Resampling.BILINEAR)
            high.paste(glyph, (x + (cell - ink_width) // 2, 0))
        x += cell
    gray = high.resize((width, 23), Image.Resampling.BILINEAR)
    gray = gray.filter(ImageFilter.GaussianBlur(radius=0.3))
    return gray.point(lambda v: 255 if v >= 144 else 0)


def main():
    directory = WORKSPACE / 'binary_inputs-pc98'
    preview = Image.new('RGB', (520, 560), '#cccccc')
    draw = ImageDraw.Draw(preview)
    label_font = ImageFont.truetype(str(FONT), 16)
    for row, (stem, lines) in enumerate(LINES.items()):
        member = f'{stem}_MES.MSK'
        path = directory / f'RK1.NSX__{member}.jpn.png'
        if not path.exists():
            path = WORKSPACE / 'image-pc98/png' / path.name
        source = Image.open(path)
        result = Image.new('P', source.size, 0)
        result.putpalette([255, 255, 255, 0, 0, 0] + [255] * 762)
        for index, text in enumerate(lines):
            mask = text_mask(text)
            y = index * 32
            if mask.width > source.width or y + mask.height > source.height:
                raise ValueError(f'Text exceeds {member}: {text} ({mask.width}px)')
            x = (source.width - mask.width) // 2
            result.paste(1, (x, y), mask)
        output = directory / f'RK1.NSX__{member}_kor.png'
        result.save(output)
        saved = Image.open(output)
        assert saved.size == source.size and saved.mode == 'P'
        assert set(saved.getdata()) == {0, 1}
        draw.text((8, row * 110 + 2), f'{stem} / NanumGothicBold 23px / space 6px', font=label_font, fill='black')
        preview.paste(source.convert('RGB'), (8, row * 110 + 22))
        preview.paste(result.convert('RGB'), (272, row * 110 + 22))
        print(output.name)
    preview.save(directory / 'profiles_comparison.png')


if __name__ == '__main__':
    main()
