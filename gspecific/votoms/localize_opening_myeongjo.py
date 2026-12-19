"""Render Korean opening captions at 24-pixel ink height with a supplied font."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--font', type=Path, required=True)
    parser.add_argument('--palette-antialias', action='store_true', help='use existing neutral gray palette entries')
    parser.add_argument('--edge-strength', choices=('weak', 'moderate'), default='moderate')
    parser.add_argument('--only', nargs='+', help='process only the named images')
    args = parser.parse_args()
    def render_actual_height(text):
        candidates = []
        for quarter in range(96, 145):
            size = quarter / 4
            font = ImageFont.truetype(str(args.font), size)
            bounds = font.getbbox(text, anchor='lt')
            ink = Image.new('L', (bounds[2] - bounds[0] + 8, bounds[3] - bounds[1] + 8))
            ImageDraw.Draw(ink).text((4 - bounds[0], 4), text, font=font, fill=255, anchor='lt')
            binary = ink.point(lambda value: 255 if value >= 128 else 0)
            bounds = binary.getbbox()
            coverage = ink.crop(bounds)
            binary = binary.crop(bounds)
            candidates.append((abs(binary.height - 24), size, binary, coverage))
        difference, size, ink, coverage = min(candidates, key=lambda item: (item[0], item[1]))
        if difference:
            dimensions = (round(ink.width * 24 / ink.height), 24)
            ink = ink.resize(dimensions, Image.Resampling.NEAREST)
            coverage = coverage.resize(dimensions, Image.Resampling.NEAREST)
        assert ink.getbbox()[3] - ink.getbbox()[1] == 24
        return size, ink, coverage
    texts = {
        'O02': [(152, 148, '그 대전 말기, 이전까지 없었던'),
                (128, 188, '전혀 새로운 체계의 지상전 병기가'),
                (128, 228, '개발된다.')],
        'O08': [(None, 188, '종전')],
        'O07': [(None, 348, '아스트라기우스력 7213년')],
    }
    if args.only:
        if set(args.only) - texts.keys():
            parser.error('Unknown opening image name')
        texts = {name: lines for name, lines in texts.items() if name in args.only}
    report = []
    preview = Image.new('RGB', (640 * len(texts), 424), '#333333')
    for number, (name, lines) in enumerate(texts.items()):
        source = args.workspace / 'binary_inputs-pc98' / f'{name}.jpn.png'
        source_bytes = source.read_bytes()
        original = Image.open(source)
        image = original.copy()
        assert image.mode == 'P' and image.size == (640, 400)
        palette = image.getpalette()
        black = next(i for i in range(16) if palette[i * 3:i * 3 + 3] == [0, 0, 0])
        white = next(i for i in range(16) if palette[i * 3:i * 3 + 3] == [255, 255, 255])
        neutral = [(i, palette[i * 3]) for i in range(16)
                   if palette[i * 3] == palette[i * 3 + 1] == palette[i * 3 + 2]]
        gray_lookup = [min(neutral, key=lambda item: abs(item[1] - value))[0] for value in range(256)]
        # Both selected source frames consist solely of white text on black.
        assert set(original.tobytes()) <= {black, white}
        clear_box = (0, 344, 640, 384) if name == 'O07' else (0, 0, 640, 400)
        image.paste(black, clear_box)
        measurements = []
        for left, top, text in lines:
            size, ink, coverage = render_actual_height(text)
            width, height = ink.size
            if left is None:
                left = 312 - width // 2
            assert left + width <= 536 and height <= 24, (text, width, height)
            mask = Image.new('L', (640, 400))
            mask.paste(ink, (left, top))
            measurements.append(dict(font_pixels=size, ink_height=height, ink_width=width, x=left, y=top))
            if args.palette_antialias:
                # Keep all existing white ink; soften only the outer edge,
                # with reduced gray intensity and no faint coverage halo.
                edge = Image.new('L', image.size)
                edge.paste(coverage, (left, top))
                threshold, intensity = (80, 0.65) if args.edge_strength == 'weak' else (40, 1.25)
                edge = edge.point(lambda value: round(value * intensity) if threshold <= value < 128 else 0)
                glyph = Image.frombytes('P', image.size, bytes(gray_lookup[value] for value in edge.tobytes()))
                glyph.putpalette(palette)
                image.paste(glyph, (0, 0), edge.point(lambda value: 255 if value else 0))
                image.paste(white, (0, 0), mask)
            else:
                mask = mask.point(lambda value: 255 if value >= 128 else 0)
                image.paste(white, (0, 0), mask)
        output = source.with_name(f'{name}.kor.png')
        image.save(output, optimize=False)
        with Image.open(output) as check:
            assert check.mode == 'P' and check.size == original.size
            assert check.getpalette() == palette and check.tobytes() == image.tobytes()
        assert source.read_bytes() == source_bytes
        if name == 'O07':
            assert image.crop((0, 0, 640, 344)).tobytes() == original.crop((0, 0, 640, 344)).tobytes()
            assert image.crop((0, 384, 640, 400)).tobytes() == original.crop((0, 384, 640, 400)).tobytes()
        assert set(image.tobytes()) <= ({i for i, _ in neutral} if args.palette_antialias else {black, white})
        report.append(dict(file=output.name, font=str(args.font), actual_ink_height=24,
                           measurements=measurements,
                           rasterization=(f'{args.edge_strength} outer-edge gray; white ink unchanged; existing palette only' if args.palette_antialias
                                          else 'monochrome threshold 128; no palette additions'),
                           lines=[text for _, _, text in lines],
                           source_sha256=hashlib.sha256(source_bytes).hexdigest()))
        ImageDraw.Draw(preview).text((number * 640 + 8, 4), output.name, fill='white')
        preview.paste(image.convert('RGB'), (number * 640, 24))
        print(f'{output.name}: verified')
    work = args.workspace / 'reverse/votoms/image_text_work'
    work.mkdir(parents=True, exist_ok=True)
    preview.save(work / 'opening_myeongjo_preview.png')
    with (work / 'opening_myeongjo_translations.json').open('w', encoding='utf-8', newline='\r\n') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    main()
