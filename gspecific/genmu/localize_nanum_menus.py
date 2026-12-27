from pathlib import Path
import json
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

w = Path(r'C:\work_han\workspace4')
inputs = w / 'binary_inputs-pc98'
font_root = Path('C:/work_han/font_graph/ext/나눔')
specs = {
    'MENU11': (['마우스', '키보드'], 24, 32, 13, 13, 0, 15),
    'MENU12': (['마우스', '키보드'], 24, 32, 13, 13, 15, None),
    'MENU61': (['키 대기', '느림', '보통', '빠름'], 16, 16, 2, 15, 0, None),
    'MENU62': (['키 대기', '느림', '보통', '빠름'], 16, 16, 2, 10, 0, None),
    'MENU71': (['코이코이', '승부!'], 24, 32, 2, 15, 0, None),
    'MENU72': (['코이코이', '승부!'], 24, 32, 2, 10, 15, None),
    'MENU81': (['계속하기', '게임 종료'], 24, 32, 13, 13, 0, 15),
    'MENU82': (['계속하기', '게임 종료'], 24, 32, 13, 13, 15, None),
}

for name, (labels, size, step, bg, fg, stroke, outer) in specs.items():
    source = inputs / f'GENM1.NSX__{name}.jpn.png'
    original = Image.open(source)
    result = original.copy()
    framed = name.endswith('1')
    left = 0 if name in ('MENU12', 'MENU82') else 12
    right = original.width - (12 if framed else 0)
    top = 14 if framed else 0
    bottom = original.height - (10 if framed else 0)
    result.paste(bg, (left, top, right, bottom))
    allowed = Image.new('L', result.size)
    allowed.paste(255, (left, top, right, bottom))
    font = ImageFont.truetype(str(font_root / 'NanumGothicBold.ttf'), size)
    for row, label in enumerate(labels):
        bounds = font.getbbox(label)
        mask = Image.new('L', (bounds[2] - bounds[0], bounds[3] - bounds[1]))
        ImageDraw.Draw(mask).text((-bounds[0], -bounds[1]), label, font=font, fill=255)
        mask = mask.point(lambda p: 255 if p >= 128 else 0)
        available = right - left - 6
        if mask.width > available:
            mask = mask.resize((available, mask.height), Image.Resampling.NEAREST)
        x = (left + right - mask.width) // 2
        y = (16 if framed else 0) + step * row + (size - mask.height) // 2
        full = Image.new('L', result.size)
        full.paste(mask, (x, y))
        if outer is not None:
            result.paste(outer, (0, 0), ImageChops.multiply(full.filter(ImageFilter.MaxFilter(5)), allowed))
        result.paste(stroke, (0, 0), ImageChops.multiply(full.filter(ImageFilter.MaxFilter(3)), allowed))
        result.paste(fg, (0, 0), ImageChops.multiply(full, allowed))
    changed = ImageChops.difference(Image.frombytes('L', result.size, result.tobytes()), Image.frombytes('L', original.size, original.tobytes()))
    assert not ImageChops.multiply(changed, ImageChops.invert(allowed)).getbbox()
    path = inputs / f'GENM1.NSX__{name}.kor.png'
    result.save(path)
    check = Image.open(path)
    assert check.mode == 'P' and check.size == original.size and check.getpalette() == original.getpalette()
    print(path.name)
