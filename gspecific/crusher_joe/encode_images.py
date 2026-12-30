"""Encode binary_inputs-pc98/*.kor.png to kor-pc98/<same stem>.GKG."""
import argparse
import json
import struct
from pathlib import Path
from PIL import Image
if __package__:
    from .decode_images import decode_gkg
    from .paths import DEFAULT_WORKSPACE
else:
    from decode_images import decode_gkg
    from paths import DEFAULT_WORKSPACE


def encode_gkg(raw, pixels, width, height, palette):
    distance=raw[17]
    flag_size=width*height//32
    flags=bytearray(flag_size)
    commands=bytearray()
    tile=0
    for y in range(0,height,2):
        for x in range(0,width,2):
            values=[]
            for dy in range(2):
                pair=[]
                for dx in range(2):
                    pos=(y+dy)*width+x+dx
                    pair.append(pixels[pos] ^ (pixels[pos-distance*width] if y+dy>=distance else 0))
                values.append(pair[0]*16+pair[1])
            value=values[0]+256*values[1]
            if value:
                flags[tile//8]|=0x80>>(tile%8)
                commands.append(0)
                commands.extend(value.to_bytes(2,'little'))
            tile+=1
    header=bytearray(raw[:32])
    header[28]=1
    struct.pack_into('<H',header,26,32+flag_size)
    return bytes(header)+bytes(v//17 for v in palette)+bytes(flags)+bytes(commands)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',type=Path,default=DEFAULT_WORKSPACE)
    args=parser.parse_args()
    root=args.workspace
    fallback=(root/'jpn-pc98/COMP_BK1.GKG').read_bytes()[32:80]
    prepared=[]
    for path in sorted((root/'binary_inputs-pc98').glob('*.kor.png')):
        stem=path.name.removesuffix('.kor.png')
        source=root/'jpn-pc98'/f'{stem}.GKG'
        raw=source.read_bytes()
        width,height,_,embedded,_=decode_gkg(raw,fallback)
        meta_path=root/'image-pc98'/source.name/f'{stem}.meta.json'
        palette=json.loads(meta_path.read_text(encoding='utf-8'))['palette_rgb'] if meta_path.exists() else embedded
        colors=[tuple(palette[i:i+3]) for i in range(0,48,3)]
        lookup={rgb:i for i,rgb in reversed(list(enumerate(colors)))}
        with Image.open(path) as image:
            if image.size!=(width,height):raise ValueError(f'Wrong dimensions: {path}')
            rgba=image.convert('RGBA')
            if rgba.getchannel('A').getextrema()!=(255,255):raise ValueError(f'Transparent pixels: {path}')
            rgb=rgba.convert('RGB')
            missing=set(rgb.getdata())-set(lookup)
            if missing:raise ValueError(f'Colors outside original palette: {path}: {sorted(missing)[:8]}')
            pixels=bytes(lookup[color] for color in rgb.getdata())
        output=encode_gkg(raw,pixels,width,height,palette)
        w,h,decoded,decoded_palette,_=decode_gkg(output,fallback)
        if (w,h,decoded,decoded_palette)!=(width,height,pixels,palette):raise ValueError(f'Round trip failed: {path}')
        prepared.append((source.name,output))
    destination=root/'kor-pc98'
    destination.mkdir(exist_ok=True)
    for name,output in prepared:
        (destination/name).write_bytes(output)
        print(f'{name}: {len(output)} bytes; pixel/palette round trip OK')
    print(f'Encoded {len(prepared)} files into {destination}')


if __name__=='__main__':main()
