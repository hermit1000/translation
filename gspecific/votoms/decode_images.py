"""Decode Votoms APR images and collect PNG copies under image-pc98/png."""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path

from PIL import Image

from gspecific.votoms.prepare_scripts import DEFAULT_WORKSPACE
from module.pc98_image.formats.votoms_apr import decode_apr
from module.pc98_image.indexed import IndexedImage
from module.pc98_image.pillow_adapter import to_pillow
from module.pc98_image.planar import encode_plane_major_column_planar


def save_preserving(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f'Existing artifact differs; preserved: {path}')
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').replace('\n', '\r\n').encode('utf-8')


def decode_workspace(workspace):
    source_root = workspace / 'jpn-pc98'
    output = workspace / 'image-pc98'
    sources = sorted(source_root.rglob('*.APR'))
    if not sources:
        raise ValueError(f'No APR images found: {source_root}')
    report = []
    for number, source in enumerate(sources, 1):
        relative = source.relative_to(source_root)
        raw = source.read_bytes()
        picture = decode_apr(raw)
        if encode_plane_major_column_planar(picture.indices, picture.width, picture.height, 4) != picture.planar:
            raise ValueError(f'Planar/index round-trip failed: {relative}')
        image = to_pillow(IndexedImage.create(picture.width, picture.height, picture.indices, picture.palette))
        buffer = BytesIO()
        image.save(buffer, format='PNG')
        png = buffer.getvalue()
        with Image.open(BytesIO(png)) as saved:
            if saved.mode != 'P' or saved.tobytes() != picture.indices:
                raise ValueError(f'PNG/index round-trip failed: {relative}')
        stem = source.stem
        directory = output / relative
        flat_name = '__'.join(relative.with_suffix('').parts) + '.jpn.png'
        metadata = dict(
            source=relative.as_posix(), offset=0, original_size=len(raw),
            source_sha256=hashlib.sha256(raw).hexdigest(), encoded_size=None,
            stored_size=None, padding_byte=None, compression='votoms-apr-rle-plane-reference',
            width=picture.width, height=picture.height, bpp=4, planes=4,
            plane_order='BRGI', planar_layout='plane-major-column', bit_order='msb-first',
            stride=picture.width // 8, compressed_offset=62,
            compressed_plane_sizes=list(picture.compressed_sizes),
            palette_storage='16 RGB triplets, 4-bit components at offset 14',
            palette_rgb=picture.palette, png=f'{stem}.jpn.png',
            png_copy=f'png/{flat_name}', planar_index_roundtrip=True, png_index_roundtrip=True,
        )
        artifacts = [
            (directory / f'{stem}.jpn{source.suffix}', raw),
            (directory / f'{stem}.pln.jpn.bin', picture.planar),
            (directory / f'{stem}.idx.jpn.bin', picture.indices),
            (directory / f'{stem}.jpn.png', png),
            (directory / f'{stem}.meta.json', json_bytes(metadata)),
            (output / 'png' / flat_name, png),
        ]
        for path, data in artifacts:
            save_preserving(path, data)
        report.append(dict(source=relative.as_posix(), width=picture.width, height=picture.height,
                           directory=relative.as_posix(), png=f'png/{flat_name}', roundtrip=True))
        if number % 50 == 0 or number == len(sources):
            print(f'Decoded and verified {number}/{len(sources)} APR files', flush=True)
    save_preserving(output / 'decode_report.json', json_bytes(dict(
        format='votoms-apr-decode-v1', decoded_files=len(report), errors=[], files=report,
        note='APR images only; ICN contains UI metadata and is not decoded as an image',
    )))
    print(f'PNG collection: {output / "png"}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    decode_workspace(args.workspace.resolve())


if __name__ == '__main__':
    main()
