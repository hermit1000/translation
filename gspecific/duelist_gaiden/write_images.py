"""Encode edited PNG inputs without regenerating their artwork."""

import argparse
import hashlib
import json
import struct
from pathlib import Path

from PIL import Image

from module.pc98_image.formats.agumix_px import decode_px, encode_px
from gspecific.duelist_gaiden.native_decoder import verify_native
from gspecific.duelist_gaiden.prepare_scripts import executable_layout


def encode_image(path, source, exe):
    width, height, palette, original_indices, _ = decode_px(source)
    with Image.open(path) as image:
        if image.size != (width, height):
            raise ValueError(f'{path}: expected {width}x{height}')
        if image.convert('RGBA').getchannel('A').getextrema() != (255, 255):
            raise ValueError(f'{path}: transparent pixels need an explicit background')
        if image.mode == 'P' and image.getpalette()[:48] == [v for rgb in palette for v in rgb]:
            indices = image.tobytes()
        else:
            lookup = {rgb: index for index, rgb in reversed(list(enumerate(palette)))}
            try:
                indices = bytes(lookup[pixel] for pixel in image.convert('RGB').getdata())
            except KeyError as error:
                raise ValueError(f'{path}: color outside original palette {error}') from error
    encoded = encode_px(source, indices)
    if not (encoded[:52] == source[:52]):
        raise ValueError('write_images.py:31: validation failed')
    if not (decode_px(encoded)[:4] == (width, height, palette, indices)):
        raise ValueError('write_images.py:32: validation failed')
    verify_native(exe, encoded)
    if indices == original_indices:
        encoded = source
    return encoded, indices, palette, (width, height)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=Path(r'C:\work_han\workspace11'))
    args = parser.parse_args()
    root = args.workspace
    inputs = root / 'binary_inputs-pc98'
    exe_name, _, exe, _ = executable_layout(root / 'jpn-pc98')
    if exe_name != 'DGA.EXE':
        raise ValueError('Image writing requires the Alpha DGA.EXE decoder')
    pending = {}
    records = []
    artifacts = []

    def convert(png, source, directory, stem):
        encoded, indices, palette, size = encode_image(png, source, exe)
        records.append(dict(png=str(png.relative_to(inputs)), original_size=len(source),
                            encoded_size=len(encoded), native_decoder_verified=True,
                            png_sha256=hashlib.sha256(png.read_bytes()).hexdigest()))
        artifacts.append((directory, stem, source, encoded, indices, palette, size))
        return encoded

    for png in sorted(inputs.glob('*.kor.png')):
        name = png.name.removesuffix('.kor.png') + '.PX'
        source = (root / 'jpn-pc98' / name).read_bytes()
        pending[name] = convert(png, source, root / 'image-pc98' / name, Path(name).stem)

    title_inputs = inputs / 'TITLE.PXL'
    title_source = (root / 'jpn-pc98/TITLE.PXL').read_bytes()
    archive = bytearray(title_source[:512])
    changed = False
    for number in range(32):
        raw_name, offset, count = struct.unpack_from('<12sHH', title_source, number * 16)
        name = raw_name.split(b'\0')[0].decode('ascii')
        if not name:
            break
        data = title_source[offset * 16:(offset + count) * 16]
        png = title_inputs / (Path(name).stem + '.kor.png')
        if name.endswith('.PX') and png.exists():
            data = convert(png, data, root / 'image-pc98/gaiden-alpha-static/TITLE.PXL', Path(name).stem)
            changed = True
        padding = bytes((-len(data)) % 16)
        struct.pack_into('<HH', archive, number * 16 + 12, len(archive) // 16,
                         (len(data) + len(padding)) // 16)
        archive.extend(data + padding)
    if changed:
        if not (len(archive) + 0x16E3 <= 0xE580):
            raise ValueError('write_images.py:82: validation failed')
        pending['TITLE.PXL'] = bytes(archive)

    # All inputs have passed both codec and native-decoder checks before writes.
    for directory, stem, source, encoded, indices, palette, size in artifacts:
        directory.mkdir(parents=True, exist_ok=True)
        for language, data, pixels in [('jpn', source, decode_px(source)[3]),
                                       ('kor', encoded, indices)]:
            (directory / f'{stem}.{language}.PX').write_bytes(data)
            (directory / f'{stem}.idx.{language}.bin').write_bytes(pixels)
            image = Image.frombytes('P', size, pixels)
            image.putpalette([v for color in palette for v in color])
            image.save(directory / f'{stem}.{language}.png')
        (directory / f'{stem}.meta.json').write_text(json.dumps(dict(
            width=size[0], height=size[1], palette_rgb=palette, original_size=len(source),
            encoded_size=len(encoded), compression='agumix-px-mtf-pixel-copy',
            source_sha256=hashlib.sha256(source).hexdigest(), native_decoder_verified=True),
            indent=2) + '\n', encoding='utf-8', newline='\r\n')
    for name, data in pending.items():
        native = inputs / (Path(name).stem + '.kor.PX') if name.endswith('.PX') else title_inputs / 'TITLE.kor.PXL'
        destinations = [native, root / 'kor-pc98' / name, root / 'kor-pc98-dosbox-x' / name]
        if name == 'TITLE.PXL':
            destinations.append(root / 'image-pc98/gaiden-alpha-static/TITLE.PXL/TITLE.kor.PXL')
        for path in destinations:
            path.write_bytes(data)
            if not (path.read_bytes() == data):
                raise ValueError('write_images.py:107: validation failed')
    report = dict(inputs=records, outputs=[dict(name=name, size=len(data),
                  sha256=hashlib.sha256(data).hexdigest()) for name, data in pending.items()])
    (root / 'reverse/duelist_gaiden/image_write_validation.json').write_text(
        json.dumps(report, indent=2) + '\n', encoding='utf-8', newline='\r\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
