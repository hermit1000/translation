"""Decode Crusher Joe's ACID PLAN PGKV2.00 GKG images.

Format reference: MLD 2.19 GKG overlay, file 0x233C0,
decode 0x0C92 and raster conversion 0x0FF0. No game files are modified.
"""
import argparse
import hashlib
import io
import json
import struct
from pathlib import Path

from PIL import Image

if __package__:
    from .paths import DEFAULT_WORKSPACE
else:
    from paths import DEFAULT_WORKSPACE


def decode_gkg(raw, fallback_palette):
    if raw[:16] != b'PGKV2.00ACIDPLAN' or len(raw) < 80:
        raise ValueError('Unsupported GKG header')
    version, distance = raw[16:18]
    x0, y0, x1, y1, data_offset = struct.unpack_from('<5H', raw, 18)
    width, height = x1 - x0 + 1, y1 - y0 + 1
    if version != 0 or distance not in (1, 2, 4):
        raise ValueError('Unsupported GKG version/delta distance')
    if width <= 0 or width % 8 or height <= 0 or height % 2:
        raise ValueError('Invalid image dimensions')
    if x0 + width > 640 or y0 + height > 400:
        raise ValueError('Image outside PC-98 screen')
    if raw[28] not in (0, 1):
        raise ValueError('Unknown palette flag')
    palette_size = 48 if raw[28] else 0
    palette_raw = raw[32:80] if palette_size else fallback_palette
    if len(palette_raw) != 48 or any(v > 15 for v in palette_raw):
        raise ValueError('Invalid 16-color palette')
    flag_size = (width // 2) * (height // 2) // 8
    if data_offset != 32 + flag_size:
        raise ValueError('Unexpected compressed-data offset')
    flag_offset = 32 + palette_size
    flags = raw[flag_offset:flag_offset + flag_size]
    pos = palette_size + data_offset
    ring = [0] * (320 * 16)
    pixels = bytearray(width * height)
    tile_index = 0
    for ty in range(height // 2):
        for tx in range(width // 2):
            value = 0
            if flags[tile_index // 8] & (0x80 >> (tile_index % 8)):
                if pos >= len(raw):
                    raise ValueError('Truncated block command')
                code = raw[pos]
                pos += 1
                if code == 0:
                    if pos + 2 > len(raw):
                        raise ValueError('Truncated literal block')
                    value = int.from_bytes(raw[pos:pos + 2], 'little')
                    pos += 2
                else:
                    source = ((ty - (code & 15)) & 15) * 320 + tx - (code >> 4)
                    if not 0 <= source < len(ring):
                        raise ValueError('Invalid block reference')
                    value = ring[source]
            ring[(ty & 15) * 320 + tx] = value
            for dy, packed in enumerate((value & 255, value >> 8)):
                y = ty * 2 + dy
                for dx, color in enumerate((packed >> 4, packed & 15)):
                    index = y * width + tx * 2 + dx
                    if y >= distance:
                        color ^= pixels[index - distance * width]
                    pixels[index] = color
            tile_index += 1
    if pos != len(raw):
        raise ValueError(f'Unconsumed data: {len(raw) - pos} bytes')
    # File triplets are RGB; MLD rearranges them into its internal GRB table.
    palette = [value * 17 for value in palette_raw]
    return width, height, bytes(pixels), palette, {
        'x': x0, 'y': y0, 'delta_rows': distance,
        'flag_offset': flag_offset, 'flag_size': flag_size,
        'palette_source': 'embedded' if palette_size else 'COMP_BK1.GKG (preview fallback; runtime palette unverified)',
        'compressed_offset': data_offset + palette_size,
        'consumed_bytes': pos,
    }


def save_checked(path, data):
    if path.exists() and path.read_bytes() != data:
        raise ValueError(f'Refusing to replace different existing file: {path}')
    path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--refresh-previews', action='store_true',
                        help='Replace generated PNG and metadata; keep original GKG/index bytes checked')
    args = parser.parse_args()
    output = args.workspace / 'image-pc98'
    fallback_palette = (args.workspace / 'jpn-pc98' / 'COMP_BK1.GKG').read_bytes()[32:80]
    report = []
    for source in sorted((args.workspace / 'jpn-pc98').glob('*.GKG')):
        raw = source.read_bytes()
        width, height, pixels, palette, details = decode_gkg(raw, fallback_palette)
        if source.name.upper() == 'FULL_TT2.GKG':
            # Title runtime palette, measured against the supplied title screenshot.
            # Preserve decoded indices and embedded palette for round-trip encoding.
            details['embedded_palette_rgb'] = palette.copy()
            for index, rgb in {0: (0, 0, 0), 6: (255, 0, 0), 7: (0, 68, 255)}.items():
                palette[index * 3:index * 3 + 3] = rgb
            details['palette_source'] = 'embedded + FULL_TT2 title runtime overrides (indices 0, 6, 7)'
        folder = output / source.name
        folder.mkdir(parents=True, exist_ok=True)
        save_checked(folder / f'{source.stem}.jpn.GKG', raw)
        save_checked(folder / f'{source.stem}.idx.jpn.bin', pixels)
        image = Image.frombytes('P', (width, height), pixels)
        image.putpalette(palette + [0] * (768 - len(palette)))
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        png_data = buffer.getvalue()
        with Image.open(io.BytesIO(png_data)) as checked:
            if checked.tobytes() != pixels or checked.getpalette()[:48] != palette:
                raise ValueError('PNG pixels/palette failed verification')
        png_path = folder / f'{source.stem}.jpn.png'
        if args.refresh_previews:
            png_path.write_bytes(png_data)
        else:
            save_checked(png_path, png_data)
        meta = dict(source=source.name, source_sha256=hashlib.sha256(raw).hexdigest(),
                    original_size=len(raw), format='acidplan-pgk-v2', width=width,
                    height=height, bpp=4, layout='row-major-indexed',
                    palette_order='RGB', palette_rgb=palette, **details)
        text = json.dumps(meta, ensure_ascii=False, indent=2) + '\n'
        meta_path = folder / f'{source.stem}.meta.json'
        meta_bytes = text.replace('\n', '\r\n').encode('utf-8')
        if args.refresh_previews:
            meta_path.write_bytes(meta_bytes)
        else:
            save_checked(meta_path, meta_bytes)
        report.append(dict(file=source.name, width=width, height=height,
                           bytes_consumed=details['consumed_bytes'], png_verified=True))
    output.mkdir(parents=True, exist_ok=True)
    text = json.dumps(dict(count=len(report), images=report), indent=2) + '\n'
    save_checked(output / 'decode_report.json', text.replace('\n', '\r\n').encode('utf-8'))
    print(f'Decoded and PNG-verified {len(report)} GKG images: {output}')


if __name__ == '__main__':
    main()
