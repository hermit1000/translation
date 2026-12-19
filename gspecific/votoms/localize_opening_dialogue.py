"""Replace opening subtitles using the supplied 16x16 bitmap atlas."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--font', type=Path, required=True)
    parser.add_argument('--only', nargs='+', help='process only the named images')
    args = parser.parse_args()
    root = args.workspace
    font = Image.open(args.font).convert('L')
    assert font.size == (2048, 2048)
    table_path = Path(__file__).resolve().parents[2] / 'font_table/font_table-kor-jin.json'
    table = json.loads(table_path.read_text(encoding='utf-8'))
    codes = {char: int(code, 16) for code, char in table.items()}
    lines = {
        'O11': '「당신,보톰즈 조종사인가?」',
        'O12': '「?」',
        'O13': '「?」',
        'O14': '「몸이 제법 다부지군....」',
        'O15': '「어떤가,나와 손잡지 않겠나?」',
        'O16': '「좋은 일거리가 있는데 말이야....」',
        'O17': '「일거리?」',
        'O18': '「당신도 알고 있겠지.」',
        'O19': '「배틀링 말이야....」',
    }
    if args.only:
        unknown = set(args.only) - lines.keys()
        if unknown:
            parser.error(f'Unknown opening image names: {sorted(unknown)}')
        lines = {name: text for name, text in lines.items() if name in args.only}
    report = []
    preview = Image.new('RGB', (1280, 420 * ((len(lines) + 1) // 2)), '#333333')
    for number, (name, text) in enumerate(lines.items()):
        source = root / 'binary_inputs-pc98' / f'{name}.jpn.png'
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        original = Image.open(source)
        image = original.copy()
        assert image.mode == 'P' and image.size == (640, 400)
        palette = image.getpalette()
        black = next(i for i in range(16) if palette[i * 3:i * 3 + 3] == [0, 0, 0])
        white = next(i for i in range(16) if palette[i * 3:i * 3 + 3] == [255, 255, 255])
        width = sum(8 if char == ' ' else 16 for char in text)
        assert width <= 608
        mask = Image.new('L', (width, 16))
        x = 0
        for char in text:
            if char == ' ':
                x += 8
                continue
            prefix, suffix = divmod(codes[char], 256)
            col = (prefix - 0x81) * 2 + 1 + (suffix >= 0x9F)
            row = 33 + (suffix - 0x9F if suffix >= 0x9F else suffix - 0x40 - (suffix >= 0x80))
            glyph = ImageChops.invert(font.crop((col * 16, row * 16, col * 16 + 16, row * 16 + 16)))
            assert glyph.getbbox(), char
            mask.paste(glyph, (x, 0))
            x += 16
        # The subtitle strip has a solid black background in all seven sources.
        image.paste(black, (0, 356, 640, 380))
        if width:
            image.paste(white, ((640 - width) // 2, 360), mask)
        assert image.crop((0, 0, 640, 356)).tobytes() == original.crop((0, 0, 640, 356)).tobytes()
        assert image.crop((0, 380, 640, 400)).tobytes() == original.crop((0, 380, 640, 400)).tobytes()
        output = source.with_name(f'{name}.kor.png')
        image.save(output, optimize=False)
        with Image.open(output) as check:
            assert check.mode == 'P' and check.size == original.size
            assert check.getpalette() == palette and check.tobytes() == image.tobytes()
        assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
        report.append(dict(file=output.name, text=text, font=str(args.font), font_size=16,
                           halfwidth_space_pixels=8, source_sha256=digest, palette_preserved=True))
        px, py = (number % 2) * 640, (number // 2) * 420
        ImageDraw.Draw(preview).text((px + 8, py + 2), output.name, fill='white')
        preview.paste(image.convert('RGB'), (px, py + 20))
        print(f'{output.name}: verified')
    work = root / 'reverse/votoms/image_text_work'
    work.mkdir(parents=True, exist_ok=True)
    preview.save(work / 'opening_dialogue_kor_preview.png')
    with (work / 'opening_dialogue_translations.json').open('w', encoding='utf-8', newline='\r\n') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    main()
