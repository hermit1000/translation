"""Localize MODE2/4/5 using the supplied 16px bitmap atlas."""

import json
from pathlib import Path

from PIL import Image, ImageChops

from gspecific.genmu.localize_menu import text_mask


def main():
    workspace = Path('C:/work_han/workspace6')
    directory = workspace / 'binary_inputs-pc98'
    code_root = Path(__file__).resolve().parents[2]
    table = json.loads((code_root / 'font_table/font_table-kor-jin.json').read_text(encoding='utf-8'))
    codes = {char: code for code, char in table.items()}
    font = Image.open(workspace / 'ThinDungGeunMo.bmp').copy()
    outputs = []
    for name in ('MODE2', 'MODE4', 'MODE5'):
        source = Image.open(directory / f'RK1.NSX__{name}.jpn.png')
        result = source.copy()
        allowed = Image.new('L', source.size)
        if name == 'MODE2':
            rows = [(8, '화선궁 모드'), (32, '화투 모드')]
        elif name == 'MODE4':
            rows = [(8, '야한 추억'), (32, '한 번 더 즐기기')]
        else:
            rows = []
            box = (192, 8, 288, 24)
            result.paste(0, box)
            allowed.paste(255, box)
            result.paste(source.crop((192, 8, 242, 24)), (192, 8))
            result.paste(15, (248, 8), text_mask('목록', font, codes))
        for y, text in rows:
            box = (2, y, source.width - 2, y + 16)
            result.paste(0, box)
            allowed.paste(255, box)
            mask = text_mask(text, font, codes)
            x = (source.width - mask.width) // 2
            assert x >= 2 and x + mask.width <= source.width - 2
            result.paste(15, (x, y), mask)
        changed = ImageChops.difference(Image.frombytes('L', source.size, source.tobytes()),
                                       Image.frombytes('L', result.size, result.tobytes()))
        assert not ImageChops.multiply(changed, ImageChops.invert(allowed)).getbbox()
        output = directory / f'RK1.NSX__{name}_kor.png'
        result.save(output)
        check = Image.open(output)
        assert check.mode == 'P' and check.size == source.size
        assert check.getpalette() == source.getpalette()
        assert set(check.getdata()) <= set(source.getdata())
        outputs.append(result.convert('RGB'))
        print(output)
    preview = Image.new('RGB', (500, 250), '#555555')
    for image, position in zip(outputs, ((0, 0), (160, 0), (0, 110))):
        preview.paste(image, position)
    preview.save(workspace / 'capture/font_compare/mode_kor.png')


if __name__ == '__main__':
    main()
