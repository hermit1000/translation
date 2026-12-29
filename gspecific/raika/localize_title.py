"""Composite generated Korean title lettering onto the preserved title BG."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=Path('C:/work_han/workspace6'))
    args = parser.parse_args()
    root = args.workspace / 'binary_inputs-pc98'
    source = Image.open(root / 'RK1.NSX__TITLE.jpn.png')
    background = Image.open(root / 'RK1.NSX__TITLE.bg.png').convert('RGB')
    base = background.quantize(palette=source, dither=Image.Dither.NONE)
    if ImageChops.difference(base.convert('RGB'), background).getbbox():
        raise ValueError('BG colors are outside the original palette')
    artwork = Image.open(args.workspace / 'source/title_lettering.png').convert('RGB')
    pixels = np.asarray(artwork.resize(base.size, Image.Resampling.BILINEAR), dtype=np.int32)
    r, g, b = pixels[:, :, 0], pixels[:, :, 1], pixels[:, :, 2]
    red = (r > 135) & (r > g * 1.5) & (r > b * 1.8)
    region = np.zeros(red.shape, dtype=bool)
    region[100:342, 60:580] = True
    red &= region
    red_mask = Image.fromarray((red * 255).astype('uint8'))
    nearby = np.asarray(red_mask.filter(ImageFilter.MaxFilter(7))) > 0
    gold = (r > 180) & (g > 125) & (b < 110) & nearby & region
    title = red | gold
    palette = np.asarray(source.getpalette()[:48], dtype=np.int32).reshape(16, 3)
    red_indices = ((pixels[:, :, None, :] - palette[None, None, 9:15, :]) ** 2).sum(axis=3).argmin(axis=2) + 9
    indices = np.asarray(base).copy()
    indices[red] = red_indices[red]
    indices[gold] = 8
    white = (r > 210) & (g > 210) & (b > 210)
    subtitle = np.zeros(white.shape, dtype=bool)
    subtitle[40:100, 248:392] = white[40:100, 248:392]
    subtitle_mask = Image.fromarray((subtitle * 255).astype('uint8'))
    edge = np.asarray(subtitle_mask.filter(ImageFilter.MaxFilter(3))) > 0
    indices[edge] = 0
    indices[subtitle] = 15
    allowed = title | edge
    if not np.array_equal(indices[~allowed], np.asarray(base)[~allowed]):
        raise ValueError('Unexpected changes outside title lettering')
    result = Image.fromarray(indices.astype('uint8'), mode='P')
    result.putpalette(source.getpalette())
    output = root / 'RK1.NSX__TITLE_kor.png'
    result.save(output)
    check = Image.open(output)
    assert check.mode == 'P' and check.size == (640, 400)
    assert check.getpalette() == source.getpalette() and max(check.tobytes()) <= 15
    print(output)


if __name__ == '__main__':
    main()
