"""Reassemble VG2 ROUND HEM tile atlases with their original MP2 maps."""
import argparse
import json
from pathlib import Path
import struct

from PIL import Image
from gspecific.steamhearts.image_codec import decode_gem, huffman_decode
from gspecific.steamhearts.decode_images import image_for


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--file', default='ROUND4.HEM')
    args = parser.parse_args()
    w = args.workspace
    name = Path(args.file).name
    source = w / 'jpn-pc98' / name
    map_path = source.with_suffix('.MP2')
    picture = decode_gem(huffman_decode(source.read_bytes(), 1))
    atlas = image_for(picture)
    assert atlas.mode == 'P' and atlas.width == 640
    raw = map_path.read_bytes()
    count = struct.unpack_from('<H', raw)[0]
    assert len(raw) == 4098
    tiles = struct.unpack('<2048H', raw[2:])
    native = Image.new('P', (1024, 256))
    native.putpalette(atlas.getpalette())
    for i, tile in enumerate(tiles):
        assert tile < count and tile < atlas.width // 16 * (atlas.height // 8)
        x, y = tile % 40 * 16, tile // 40 * 8
        native.paste(atlas.crop((x, y, x + 16, y + 8)), (i % 64 * 16, i // 64 * 8))
    root = w / 'binary_inputs-pc98'
    root.mkdir(parents=True, exist_ok=True)
    native_path = root / (name + '.stage.native.jpn.png')
    preview_path = root / (name + '.stage.jpn.png')
    native.save(native_path)
    native.resize((1024, 512), Image.Resampling.NEAREST).save(preview_path)
    report = w / 'reverse/vg2' / (name + '.stage.json')
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({'source': str(source), 'map': str(map_path),
        'tile_size': [16, 8], 'map_dimensions': [64, 32], 'map_entries': len(tiles),
        'unique_tiles': len(set(tiles)), 'atlas_tile_count': count,
        'native_size': [1024, 256], 'preview_vertical_scale': 2,
        'originals_modified': False}, indent=2) + '\n', encoding='utf-8')
    print(native_path)
    print(preview_path)


if __name__ == '__main__':
    main()
