"""Encode edited Raika E16 and one-bit MSK PNGs."""

import struct
from pathlib import Path

from PIL import Image

from gspecific.genmu.extract_assets import members
from module.compress.lzss_briganty import LZSS_Briganty


def read_indices(path, size, palette):
    with Image.open(path) as image:
        if image.size != size:
            raise ValueError(f'Image size must be {size}: {path}')
        if image.mode == 'P':
            indices = image.tobytes()
        else:
            colors = {tuple(palette[i:i + 3]): i // 3 for i in range(0, 48, 3)}
            values = []
            for r, g, b, alpha in image.convert('RGBA').getdata():
                if alpha != 255 or (r, g, b) not in colors:
                    raise ValueError(f'Pixel outside original opaque palette: {path}')
                values.append(colors[r, g, b])
            indices = bytes(values)
        if max(indices) > 15:
            raise ValueError(f'Palette index exceeds 15: {path}')
        if image.mode == 'P' and 'transparency' in image.info:
            raise ValueError(f'Transparent indexed PNG is unsupported: {path}')
        return indices


def planar_to_indices(planar, width, height):
    stride = width // 8
    return bytes(sum(((planar[(y * 4 + plane) * stride + x // 8] >> (7 - x % 8)) & 1)
                     << plane for plane in range(4))
                 for y in range(height) for x in range(width))


def encode_mask(source, edit):
    width, height = struct.unpack_from('<HH', source)
    if width <= 0 or height <= 0 or width % 8 or len(source) != 4 + width * height // 8:
        raise ValueError(f'Unsupported MSK layout: {edit}')
    with Image.open(edit) as image:
        if image.size != (width, height):
            raise ValueError(f'MSK size must be {width}x{height}: {edit}')
        values = []
        for pixel in image.convert('RGBA').getdata():
            if pixel == (255, 255, 255, 255):
                values.append(0)
            elif pixel == (0, 0, 0, 255):
                values.append(255)
            else:
                raise ValueError(f'MSK requires opaque black/white pixels: {edit}')
    # PNG black represents active mask bits; the game supplies the ink color.
    bits = Image.new('1', (width, height))
    bits.putdata(values)
    result = source[:4] + bits.tobytes()
    decoded = Image.frombytes('1', (width, height), result[4:])
    if list(decoded.convert('L').getdata()) != values or len(result) != len(source):
        raise ValueError(f'MSK round-trip failed: {edit}')
    return result


def mask_replacements_for(workspace, archive, original):
    changes = {}
    for name, (_, source) in original.items():
        if not name.endswith('.MSK'):
            continue
        final = workspace / 'binary_inputs-pc98'
        candidates = [final / f'{archive}__{name}_kor.png',
                      final / f'{archive}__{name}.kor.png',
                      workspace / 'image-pc98' / archive / name / f'{Path(name).stem}.kor.png']
        if sum(path.exists() for path in candidates[:2]) > 1:
            raise ValueError(f'Ambiguous MSK inputs: {archive}:{name}')
        edit = next((path for path in candidates if path.exists()), None)
        if edit is None:
            continue
        result = encode_mask(source, edit)
        if result != source:
            changes[name] = result
            print(f'Mask: {archive}:{name} <- {edit.name}', flush=True)
    return changes


def replacements_for(workspace, archive):
    original = members(workspace / 'jpn-pc98' / archive)
    changes = mask_replacements_for(workspace, archive, original)
    codec = LZSS_Briganty()
    for name, (_, packed) in original.items():
        if not name.endswith('.E16'):
            continue
        stem = name[:-4]
        final = workspace / 'binary_inputs-pc98'
        candidates = [final / f'{archive}__{stem}_kor.png',
                      final / f'{archive}__{stem}.kor.png',
                      workspace / 'image-pc98' / archive / stem / f'{stem}.kor.png']
        edits = [path for path in candidates[:2] if path.exists()]
        if len(edits) > 1:
            raise ValueError(f'Ambiguous image inputs: {edits}')
        edit = next((path for path in candidates if path.exists()), None)
        if edit is None:
            continue
        source = codec.decompress(packed)
        width, height = struct.unpack_from('<HH', source)
        size = width * height // 2
        if width <= 0 or height <= 0 or width % 8 or len(source) < size + 4:
            raise ValueError(f'Unsupported E16 layout: {archive}:{name}')
        rgb = original.get(stem + '.RGB')
        palette = [value * 17 for value in rgb[1]] if rgb else [g * 17 for g in range(16) for _ in range(3)]
        # Match exported palette references when a user supplied an RGB edit.
        reference = final / f'{archive}__{stem}.jpn.png'
        if reference.exists():
            with Image.open(reference) as preview:
                if preview.mode == 'P':
                    palette = preview.getpalette()[:48]
        indices = read_indices(edit, (width, height), palette)
        planar = bytearray(size)
        stride = width // 8
        for y in range(height):
            for x in range(width):
                value = indices[y * width + x]
                for plane in range(4):
                    if value & (1 << plane):
                        planar[(y * 4 + plane) * stride + x // 8] |= 0x80 >> (x % 8)
        unpacked = source[:4] + planar + source[4 + size:]
        if unpacked == source:
            continue
        encoded = codec.compress(unpacked)
        decoded = codec.decompress(encoded)
        if decoded != unpacked or planar_to_indices(decoded[4:4 + size], width, height) != indices:
            raise ValueError(f'E16 round-trip failed: {archive}:{name}')
        changes[name] = encoded
        print(f'Image: {archive}:{name} <- {edit.name}', flush=True)
    return changes


def main():
    # Same combined build as encode_dialogue, like the GENMU workflow.
    from gspecific.raika.encode_dialogue import main as build
    build()


if __name__ == '__main__':
    main()
