"""Encode localized PNG assets to Gatchaman APR, preserving original palettes."""
import argparse
from pathlib import Path
import sys
from PIL import Image

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gspecific.gatchaman.images import decode_apr, encode_apr


def encode_image(png, workspace, *, quantize=False, resize=False):
    stem = png.name.split('.')[0]
    raw = (workspace/'jpn-pc98'/f'{stem}.APR').read_bytes()
    palette = (workspace/'jpn-pc98/RGB_000.RGB').read_bytes()
    original = decode_apr(raw, palette)
    image = Image.open(png).convert('RGB')
    size = (original.width, original.height)
    if image.size != size:
        if not resize:
            raise ValueError(f'{png}: expected {size}, got {image.size}')
        image = image.resize(size, Image.Resampling.NEAREST)
    colors = [v for rgb in original.palette for v in rgb]
    if quantize:
        reference = Image.new('P', (1, 1))
        reference.putpalette(colors*16)
        indexed = image.quantize(palette=reference, dither=Image.Dither.NONE)
        indices = bytes(v % 16 for v in indexed.tobytes())
    else:
        mapping = {tuple(rgb): i for i, rgb in enumerate(original.palette)}
        try:
            indices = bytes(mapping[rgb] for rgb in image.getdata())
        except KeyError as error:
            raise ValueError(f'{png}: color outside original palette; use --quantize') from error
    encoded = encode_apr(indices, raw, palette)
    decoded = decode_apr(encoded, palette)
    if decoded.indices != indices or decoded.palette != original.palette:
        raise ValueError(f'{png}: APR roundtrip failed')
    indexed = Image.frombytes('P', size, indices)
    indexed.putpalette(colors+[0]*720)
    return stem, indexed, encoded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('png', nargs='+', type=Path)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--quantize', action='store_true')
    parser.add_argument('--resize', action='store_true')
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    output = args.output_dir or workspace/'kor-pc98'
    # Validate all inputs before writing. Existing outputs are replaced without backups.
    prepared = [encode_image(p, workspace, quantize=args.quantize, resize=args.resize) for p in args.png]
    if not args.check_only:
        output.mkdir(parents=True, exist_ok=True)
        for stem, indexed, encoded in prepared:
            indexed.save(output/f'{stem}.png')
            target = output/f'{stem}.APR'
            target.write_bytes(encoded)
            if target.read_bytes() != encoded:
                raise ValueError(f'Saved output differs: {target}')
    print(f'Validated {len(prepared)} images; wrote {0 if args.check_only else len(prepared)} APR/PNG pairs')


if __name__ == '__main__':
    main()
