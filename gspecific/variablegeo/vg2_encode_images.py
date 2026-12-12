"""Encode all VG2 kor PNGs to original resource names, without publishing."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil

from PIL import Image
from gspecific.steamhearts.image_codec import Picture, decode_gem, decode_toy, huffman_decode, planar_indices
from gspecific.steamhearts.image_encode import encode_hem, encode_toy5
from gspecific.steamhearts.decode_images import image_for
from .analyze_vg2_toy import inspect_stream, native_decode


def map_pixels(path, reference):
    image = Image.open(path)
    assert image.size == (reference.width, reference.height), path
    colors = {rgb: i for i, rgb in reversed(list(enumerate(reference.palette)))}
    indexed = image.tobytes() if image.mode == 'P' else None
    output = bytearray()
    converted = Counter()
    for pos, rgba in enumerate(image.convert('RGBA').getdata()):
        assert rgba[3] == 255, (path, pos, 'nonopaque pixel')
        rgb = rgba[:3]
        if indexed is not None and indexed[pos] < 16 and reference.palette[indexed[pos]] == rgb:
            index = indexed[pos]
        elif reference.palette[reference.indices[pos]] == rgb:
            index = reference.indices[pos]
        elif rgb in colors:
            index = colors[rgb]
        else:
            index = min(range(16), key=lambda i: sum((a - b) ** 2 for a, b in zip(rgb, reference.palette[i])))
            converted[(rgb, reference.palette[index])] += 1
        output.append(index)
    return bytes(output), [{'from': a, 'to': b, 'pixels': n} for (a, b), n in converted.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    args = parser.parse_args()
    w = args.workspace.resolve()
    root, source = w / 'binary_inputs-pc98', w / 'jpn-pc98'
    files = sorted(root.rglob('*.kor.png'))
    assert files, 'No kor PNGs'
    exe = (source / 'VG2OP.EXE').read_bytes()
    pending, reports, previews, checksums = [], [], [], {}
    for png in files:
        name = png.name.removesuffix('.kor.png')
        path = source / name
        original = path.read_bytes()
        checksums[path] = hashlib.sha256(original).hexdigest()
        checksums[png] = hashlib.sha256(png.read_bytes()).hexdigest()
        if name.upper().endswith('.HEM'):
            reference = decode_gem(huffman_decode(original, 1))
        elif name.upper().endswith('.TOY'):
            planar, stats = inspect_stream(original)
            palette = [(original[i + 1] * 17, original[i + 2] * 17, original[i] * 17) for i in range(8, 56, 3)]
            reference = Picture(640, 400, planar_indices(planar, 640, 400), palette, planar, {'format': 'TOY5', **stats})
        else:
            raise ValueError(f'Unsupported resource: {name}')
        pixels, conversions = map_pixels(png, reference)
        if name.upper().endswith('.HEM'):
            encoded = encode_hem(original, pixels)
            decoded = decode_gem(huffman_decode(encoded, 1))
            native = None
        else:
            encoded = encode_toy5(original, pixels, reference=reference)
            decoded = decode_toy(encoded)
            assert native_decode(exe, encoded) == decoded.planar, name
            native = True
        assert decoded.indices == pixels and decoded.palette == reference.palette, name
        target = png.parent / name
        assert source not in target.resolve().parents
        pending.append((target, encoded))
        previews.append((name + '.encoded.kor.png', decoded))
        reports.append({'file': name, 'input': str(png), 'output': str(target),
            'original_size': len(original), 'encoded_size': len(encoded),
            'pixel_roundtrip': True, 'palette_preserved': True,
            'native_TOY_decoder_match': native, 'palette_conversions': conversions,
            'sha256': hashlib.sha256(encoded).hexdigest()})
    # Verify the selection atlas's companion references before writing outputs.
    companion = root / 'SDGCFGC.SP2'
    if any(r['file'] == 'SDGCFGC.HEM' for r in reports):
        assert companion.exists(), 'Missing SDGCFGC.SP2'
        import struct
        sp = companion.read_bytes()
        tile_count, first = struct.unpack_from('<HH', sp)
        for frame in range((first - 2) // 2):
            p = struct.unpack_from('<H', sp, 2 + frame * 2)[0]
            assert p + 1 + sp[p] * 3 <= len(sp)
            for i in range(sp[p]):
                a, b, c = sp[p + 1 + i * 3:p + 4 + i * 3]
                assert c | ((b & 224) << 3) < tile_count <= 2000
    for path, digest in checksums.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, (path, 'input changed')
    backup = w / 'backup' / ('before_vg2_encode_all_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    out = w / 'reverse/vg2/encoded_images'
    out.mkdir(parents=True, exist_ok=True)
    for target, encoded in pending:
        if target.exists():
            previous = backup / target.relative_to(root)
            previous.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, previous)
        target.write_bytes(encoded)
        assert target.read_bytes() == encoded
        print(f'{target.name}: {len(encoded)} bytes; verified', flush=True)
    for name, picture in previews:
        image_for(picture).save(out / name)
    for path, digest in checksums.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, (path, 'input changed')
    (out / 'encode_report.json').write_text(json.dumps({'files': reports,
        'encoded_files': len(reports), 'originals_and_PNGs_unchanged': True,
        'game_directories_written': False, 'backup': str(backup) if backup.exists() else None,
        'companion_SP2': str(companion) if companion.exists() else None,
    }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Encoded {len(reports)} files; originals and input PNGs unchanged')


if __name__ == '__main__':
    main()
