"""Add Korean bitmap counters to the user-restored battle background."""

import json
from pathlib import Path

from PIL import Image, ImageChops

from gspecific.genmu.localize_menu import text_mask


def main():
    workspace = Path('C:/work_han/workspace6')
    root = workspace / 'binary_inputs-pc98'
    source = Image.open(root / 'RK1.NSX__BUTTLE.jpn.png')
    background = Image.open(root / 'RK1.NSX__BUTTLE.bg.png').convert('RGB')
    result = background.quantize(palette=source, dither=Image.Dither.NONE)
    if ImageChops.difference(result.convert('RGB'), background).getbbox():
        raise ValueError('Background contains colors outside the source palette')
    font = Image.open(workspace / 'source/raika_counter_font.bmp').copy()
    code_root = Path(__file__).resolve().parents[2]
    table = json.loads((code_root / 'font_table/font_table-kor-jin.json').read_text(encoding='utf-8'))
    codes = {char: code for code, char in table.items()}
    # Restore both 00 counters, including their original dark and light edges.
    for box in ((280, 50, 297, 67), (320, 352, 337, 369)):
        result.paste(source.crop(box), box[:2])
    labels = [(24, 10, '점'), (56, 10, '장'),
              (96, 10, '점'), (128, 10, '장'),
              (160, 10, '띠'), (200, 10, '장'),
              (432, 374, '점'), (464, 374, '장'),
              (504, 374, '점'), (536, 374, '장'),
              (568, 374, '띠'), (608, 374, '장'),
              (280, 30, '피'), (280, 68, '장'),
              (320, 332, '피'), (320, 370, '장')]
    for x, y, text in labels:
        mask = text_mask(text, font, codes)
        # Original labels have a one-pixel pale shadow below and to the right.
        result.paste(2, (x + 1, y + 1), mask)
        result.paste(0, (x, y), mask)
    output = root / 'RK1.NSX__BUTTLE_kor.png'
    result.save(output)
    saved = Image.open(output)
    assert saved.mode == 'P' and saved.size == source.size
    assert saved.getpalette() == source.getpalette()
    print(output)


if __name__ == '__main__':
    main()
