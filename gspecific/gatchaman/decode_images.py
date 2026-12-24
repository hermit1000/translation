"""Decode all Gatchaman APRs, collect PNGs, and verify re-encoding."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path

from PIL import Image

from gspecific.gatchaman.images import decode_apr, encode_apr
from gspecific.gatchaman.prepare_scripts import DEFAULT_WORKSPACE, json_bytes, save_preserving


def decode_workspace(workspace):
    source_root = workspace / 'jpn-pc98'
    palette_raw = (source_root / 'RGB_000.RGB').read_bytes()
    sources = sorted(source_root.glob('*.APR'))
    if not sources:
        raise ValueError('No APR images found')
    report = []
    for number, source in enumerate(sources, 1):
        raw = source.read_bytes()
        picture = decode_apr(raw, palette_raw)
        encoded = encode_apr(picture.indices, raw, palette_raw)
        check = decode_apr(encoded, palette_raw)
        if check.planar != picture.planar or check.palette != picture.palette:
            raise ValueError(f'Re-encoding failed: {source.name}')
        # Verify edited pixel data as well as unchanged pixels.
        modified = bytes([picture.indices[0] ^ 15]) + picture.indices[1:]
        if decode_apr(encode_apr(modified, raw, palette_raw), palette_raw).indices != modified:
            raise ValueError(f'Edited pixel round trip failed: {source.name}')
        image = Image.frombytes('P', (picture.width, picture.height), picture.indices)
        image.putpalette([component for rgb in picture.palette for component in rgb] + [0] * 720)
        buffer = BytesIO()
        image.save(buffer, format='PNG')
        png = buffer.getvalue()
        with Image.open(BytesIO(png)) as saved:
            if saved.mode != 'P' or saved.tobytes() != picture.indices:
                raise ValueError('PNG pixel mismatch')
            if saved.getpalette()[:48] != image.getpalette()[:48]:
                raise ValueError('PNG palette mismatch')
        stem = source.stem
        directory = workspace / 'image-pc98' / source.name
        metadata = dict(source=source.name, source_sha256=hashlib.sha256(raw).hexdigest(),
                        offset=0, original_size=len(raw), width=picture.width, height=picture.height,
                        bpp=4, planes=4, plane_order='BRGI', planar_layout='plane-major-column',
                        bit_order='msb-first', stride=picture.width // 8,
                        compression='gaccha-apr-rle-plane-reference', compressed_offset=14,
                        compressed_plane_sizes=picture.compressed_sizes,
                        palette_source='RGB_000.RGB', palette_sha256=hashlib.sha256(palette_raw).hexdigest(),
                        palette_storage='external RGB triplets, 4-bit components', palette_rgb=picture.palette,
                        palette_note='RGB order confirmed from MAIN.EXE 0x4BA5-0x4BB1; live palette effects are not reproduced.',
                        png=f'{stem}.jpn.png', png_copy=f'png/{stem}.jpn.png',
                        png_roundtrip=True, reencode_roundtrip=True, edited_pixel_roundtrip=True)
        for path, data in [
            (directory / f'{stem}.jpn.APR', raw),
            (directory / f'{stem}.pln.jpn.bin', picture.planar),
            (directory / f'{stem}.idx.jpn.bin', picture.indices),
            (directory / f'{stem}.jpn.png', png),
            (directory / f'{stem}.meta.json', json_bytes(metadata)),
            (workspace / 'image-pc98/png' / f'{stem}.jpn.png', png),
        ]:
            save_preserving(path, data)
        report.append(dict(source=source.name, source_sha256=metadata['source_sha256'],
                           width=picture.width, height=picture.height, reencoded_size=len(encoded),
                           png_roundtrip=True, reencode_roundtrip=True, edited_pixel_roundtrip=True))
        if number % 25 == 0 or number == len(sources):
            print(f'Decoded and verified {number}/{len(sources)} APRs', flush=True)
    save_preserving(workspace / 'image-pc98/decode_report.json', json_bytes(dict(
        format='gaccha-apr-decode-v1', decoded_files=len(report), errors=[], files=report)))
    print(f'PNG collection: {workspace / "image-pc98/png"}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()
    decode_workspace(args.workspace.resolve())


if __name__ == '__main__':
    main()
