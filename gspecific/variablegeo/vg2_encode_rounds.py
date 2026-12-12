"""Repack all VG2 ROUND resources, using edited native stages where present."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import struct

from PIL import Image
from gspecific.steamhearts.image_codec import decode_gem, huffman_decode
from gspecific.steamhearts.decode_images import image_for
from gspecific.steamhearts.image_encode import encode_hem
from .vg2_encode_images import map_pixels


def assemble(atlas, tiles):
    stage = Image.new('P', (1024, 256))
    stage.putpalette(atlas.getpalette())
    for i, tile in enumerate(tiles):
        x, y = tile % 40 * 16, tile // 40 * 8
        stage.paste(atlas.crop((x, y, x + 16, y + 8)), (i % 64 * 16, i // 64 * 8))
    return stage


def repack(atlas, original_map, desired):
    count = struct.unpack_from('<H', original_map)[0]
    tiles = list(struct.unpack('<2048H', original_map[2:]))
    assert all(tile < count <= 2000 for tile in tiles)
    result = atlas.copy()
    assigned = {}
    for i, tile in enumerate(tiles):
        x, y = i % 64 * 16, i // 64 * 8
        pixels = desired.crop((x, y, x + 16, y + 8)).tobytes()
        if tile in assigned and assigned[tile] != pixels:
            raise ValueError(f'Shared tile {tile}: edited occurrences differ; original MP2 must remain unchanged')
        assigned[tile] = pixels
    for tile, pixels in assigned.items():
        result.paste(Image.frombytes('P', (16, 8), pixels), (tile % 40 * 16, tile // 40 * 8))
    assert assemble(result, tiles).tobytes() == desired.tobytes()
    return result, original_map, {'original_tiles': count, 'new_tiles': count,
                                  'map_changes': [], 'MP2_changed': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--round', type=int, choices=(2, 4), action='append', dest='rounds')
    args = parser.parse_args()
    w = args.workspace.resolve()
    root, source = w / 'binary_inputs-pc98', w / 'jpn-pc98'
    pending, reports, previews, pngs = [], [], [], []
    checksums = {}
    for number in args.rounds or (2, 4):
        name = f'ROUND{number}.HEM'
        src, mp = source / name, source / f'ROUND{number}.MP2'
        raw, original_map = src.read_bytes(), mp.read_bytes()
        checksums[src] = hashlib.sha256(raw).hexdigest()
        checksums[mp] = hashlib.sha256(original_map).hexdigest()
        reference = decode_gem(huffman_decode(raw, 1))
        atlas = image_for(reference)
        edited = root / (name + '.stage.native.kor.png')
        conversions = []
        if edited.exists():
            checksums[edited] = hashlib.sha256(edited.read_bytes()).hexdigest()
            base_stage = assemble(atlas, struct.unpack('<2048H', original_map[2:]))
            # Reuse strict palette mapping with the assembled stage as reference.
            from gspecific.steamhearts.image_codec import Picture
            stage_reference = Picture(1024, 256, base_stage.tobytes(), reference.palette, b'', {})
            indices, conversions = map_pixels(edited, stage_reference)
            desired = Image.frombytes('P', (1024, 256), indices)
            desired.putpalette(atlas.getpalette())
            packed, mapping, details = repack(atlas, original_map, desired)
            encoded = encode_hem(raw, packed.tobytes())
            pngs.append((root / (name + '.kor.png'), packed))
        else:
            packed, encoded, mapping = atlas, raw, original_map
            details = {'original_tiles': struct.unpack_from('<H', original_map)[0],
                       'new_tiles': struct.unpack_from('<H', original_map)[0],
                       'map_changes': [], 'MP2_changed': False}
            desired = assemble(atlas, struct.unpack('<2048H', mapping[2:]))
        decoded = decode_gem(huffman_decode(encoded, 1))
        assert decoded.indices == packed.tobytes() and decoded.palette == reference.palette
        restored = assemble(image_for(decoded), struct.unpack('<2048H', mapping[2:]))
        assert restored.tobytes() == desired.tobytes(), name
        assert mapping == original_map
        pending.append((root / name, encoded))
        previews.append((name, restored))
        reports.append({'file': name, 'edited_native': str(edited) if edited.exists() else None,
            'status': 'Korean native repacked' if edited.exists() else 'original copied unchanged',
            'original_size': len(raw), 'encoded_size': len(encoded), 'palette_conversions': conversions,
            'MP2_source': str(mp), 'MP2_copied': False,
            'full_stage_roundtrip': True, 'atlas_roundtrip': True, 'palette_preserved': True, **details})
    for path, digest in checksums.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, (path, 'input changed')
    backup = w / 'backup' / ('before_encode_rounds_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    for target, data in pending + pngs:
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / target.name)
        if isinstance(data, bytes):
            target.write_bytes(data)
        else:
            data.save(target)
    out = w / 'reverse/vg2/encoded_rounds'
    out.mkdir(parents=True, exist_ok=True)
    for name, image in previews:
        image.save(out / (name + '.stage.native.encoded.png'))
        image.resize((1024, 512), Image.Resampling.NEAREST).save(out / (name + '.stage.encoded.png'))
    for path, digest in checksums.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, (path, 'input changed')
    (out / 'encode_report.json').write_text(json.dumps({'files': reports,
        'originals_and_native_PNGs_unchanged': True, 'game_directories_written': False,
        'backup': str(backup) if backup.exists() else None}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for report in reports:
        print(report['file'], report['status'], report['encoded_size'], 'bytes;',
              'MP2 changed:' ,report['MP2_changed'], 'new tiles:', report['new_tiles'] - report['original_tiles'])


if __name__ == '__main__':
    main()
