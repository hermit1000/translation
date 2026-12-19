"""Encode replacement PNG images and apply them under their original APR names."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image

from module.pc98_image.formats.votoms_apr import decode_apr, encode_apr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    args = parser.parse_args()
    workspace = args.workspace
    pending = []
    for png in sorted((workspace / 'binary_inputs-pc98').glob('*.kor.png')):
        stem = png.name.removesuffix('.kor.png')
        matches = list((workspace / 'jpn-pc98').rglob(stem + '.APR'))
        if len(matches) != 1:
            raise ValueError(f'Expected one original APR: {png.name}: {matches}')
        source = matches[0]
        relative = source.relative_to(workspace / 'jpn-pc98')
        raw = source.read_bytes()
        original = decode_apr(raw)
        with Image.open(png) as image:
            if image.size != (original.width, original.height):
                raise ValueError(f'Expected original-size PNG: {png}')
            if image.mode == 'P' and tuple(tuple(image.getpalette()[i:i + 3]) for i in range(0, 48, 3)) == original.palette:
                indices = image.tobytes()
            else:
                rgba = image.convert('RGBA')
                colors = {(*color, 255): index for index, color in enumerate(original.palette)}
                try:
                    indices = bytes(colors[color] for color in rgba.getdata())
                except KeyError as error:
                    raise ValueError(f'Color outside original opaque palette: {png}: {error}') from error
        encoded = encode_apr(indices, raw)
        decoded = decode_apr(encoded)
        if decoded.indices != indices or decoded.palette != original.palette:
            raise ValueError(f'APR pixel/palette round-trip failed: {png}')
        pending.append((source, relative, raw, encoded))
    if not pending:
        raise ValueError('No replacement PNG images found')

    report = []
    for source, relative, raw, encoded in pending:
        targets = [workspace / 'kor-pc98' / relative]
        runtime = workspace / 'kor-pc98-dosbox-x'
        if runtime.is_dir():
            targets.append(runtime / relative)
        artifacts = workspace / 'image-pc98' / relative
        artifacts.mkdir(parents=True, exist_ok=True)
        decoded = decode_apr(encoded)
        for suffix, data in [('kor.APR', encoded), ('idx.kor.bin', decoded.indices), ('pln.kor.bin', decoded.planar)]:
            (artifacts / f'{source.stem}.{suffix}').write_bytes(data)
        for target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(encoded)
            if target.read_bytes() != encoded:
                raise ValueError(f'Written APR differs: {target}')
        if source.read_bytes() != raw:
            raise ValueError(f'Original changed: {source}')
        report.append(dict(file=relative.as_posix(), original_bytes=len(raw), encoded_bytes=len(encoded),
                           sha256=hashlib.sha256(encoded).hexdigest(), pixel_roundtrip=True,
                           palette_preserved=True, original_preserved=True,
                           destinations=[str(path) for path in targets]))
        print(f'{relative}: {len(raw)} -> {len(encoded)} bytes; verified')
    report_path = workspace / 'reverse/votoms/image_write_validation.json'
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open('w', encoding='utf-8', newline='\r\n') as stream:
        json.dump(dict(encoded_files=len(report), files=report), stream, ensure_ascii=False, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    main()
