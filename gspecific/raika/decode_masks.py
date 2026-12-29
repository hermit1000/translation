"""Decode uncompressed one-bit MSK images from Raika NSX archives."""

import argparse
import struct
from pathlib import Path

from PIL import Image

from gspecific.genmu.extract_assets import members, write_json


def extract_masks(workspace, archive, source):
    count = 0
    for name, (offset, data) in source.items():
        if not name.endswith('.MSK'):
            continue
        width, height = struct.unpack_from('<HH', data)
        if width <= 0 or height <= 0 or width % 8 or len(data) != 4 + width * height // 8:
            raise ValueError(f'Unsupported MSK layout: {archive}:{name}')
        bits = Image.frombytes('1', (width, height), data[4:])
        if bits.tobytes() != data[4:]:
            raise ValueError(f'MSK round-trip failed: {archive}:{name}')
        preview = Image.new('P', (width, height))
        preview.putpalette([255, 255, 255, 0, 0, 0] + [255] * 762)
        preview.putdata([1 if value else 0 for value in bits.getdata()])
        png = workspace / 'image-pc98/png' / f'{archive}__{name}.jpn.png'
        png.parent.mkdir(parents=True, exist_ok=True)
        preview.save(png)
        directory = workspace / 'image-pc98' / archive / name
        directory.mkdir(parents=True, exist_ok=True)
        raw = directory / f'{Path(name).stem}.jpn.MSK'
        raw.write_bytes(data)
        write_json(directory / f'{Path(name).stem}.meta.json', {
            'archive': archive, 'member': name, 'offset': offset, 'size': len(data),
            'width': width, 'height': height, 'bpp': 1, 'compression': 'none',
            'layout': 'row-byte, MSB first', 'header': 'uint16 width, uint16 height',
            'png': png.relative_to(workspace / 'image-pc98').as_posix(),
            'palette_note': '0=background (white preview), 1=mask (black preview); runtime supplies colors'})
        print(f'{archive}:{name}: {width}x{height}', flush=True)
        count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=Path('C:/work_han/workspace6'))
    workspace = parser.parse_args().workspace
    count = sum(extract_masks(workspace, archive, members(workspace / 'jpn-pc98' / archive))
                for archive in ('RK1.NSX', 'RK2.NSX', 'RK3.NSX'))
    print(f'Decoded and byte-verified {count} MSK images')


if __name__ == '__main__':
    main()
