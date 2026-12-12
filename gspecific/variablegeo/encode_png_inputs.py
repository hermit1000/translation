"""Encode canonical kor PNGs, decode-verify, optionally publish to kor-pc98."""
from pathlib import Path
from datetime import datetime
import argparse
import hashlib
import json
import shutil
from PIL import Image
from gspecific.steamhearts.image_codec import decode_gem,huffman_decode
from gspecific.steamhearts.image_encode import encode_gem,encode_hem,png_pixels
from .stage_tiles import repack_stage


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace',type=Path)
    parser.add_argument('--publish',action='store_true')
    args=parser.parse_args()
    w=args.workspace.resolve()
    root=w/'binary_inputs-pc98'
    files=sorted(p for p in root.rglob('*.kor.png') if p.name==p.parent.name+'.kor.png')
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S')
    backup=w/'backup'/('encode_png_inputs_'+stamp)
    reports=[]
    pending=[]
    png_updates=[]
    # Prepare and verify every output before changing any existing file.
    for png in files:
        name=png.parent.name
        assert Path(name).suffix.upper() in ('.GEM','.HEM'),name
        source=w/'jpn-pc98'/name
        stage_report=None
        if source.exists():
            raw=source.read_bytes()
            reference=decode_gem(huffman_decode(raw,1) if name.endswith('.HEM') else raw)
            pixels,_=png_pixels(png,reference)
            stage=png.parent/(source.stem+'.stage.kor.png')
            mp2=w/'jpn-pc98'/(source.stem+'.MP2')
            if stage.exists() and mp2.exists():
                with Image.open(stage) as full:
                    pixels,updated_png,stage_report=repack_stage(full,reference,mp2.read_bytes(),pixels)
                png_updates.append((png,updated_png))
        elif name=='VG.GEM':
            # This assembled-screen asset has no original standalone GEM.
            image=Image.open(png).convert('RGB')
            colors=sorted(set(image.getdata()))
            assert len(colors)<=16 and all(v%17==0 for c in colors for v in c)
            colors += [(0,0,0)]*(16-len(colors))
            mapping={c:i for i,c in reversed(list(enumerate(colors)))}
            pixels=bytes(mapping[c] for c in image.getdata())
            raw=bytearray((w/'jpn-pc98/CONFIG.GEM').read_bytes())
            nibbles=[n for r,g,b in colors for n in (b//17,r//17,g//17)]
            raw[16:40]=bytes((nibbles[i]<<4)|nibbles[i+1] for i in range(0,48,2))
            raw=bytes(raw)
        else:
            raise ValueError(f'No original resource: {source}')
        data=(encode_hem if name.endswith('.HEM') else encode_gem)(raw,bytes(pixels))
        decoded=decode_gem(huffman_decode(data,1) if name.endswith('.HEM') else data)
        assert decoded.indices==bytes(pixels),name
        expected=bytes(v for i in pixels for v in reference.palette[i]) if stage_report else Image.open(png).convert('RGB').tobytes()
        actual=bytes(v for i in decoded.indices for v in decoded.palette[i])
        assert actual==expected,(name,'RGB verification failed')
        pending.append((png.parent/name,data))
        reports.append({'name':name,'png':str(png),'bytes':len(data),
                        'pixel_roundtrip':True,'rgb_roundtrip':True,
                        'sha256':hashlib.sha256(data).hexdigest(),'stage_repack':stage_report})
    companion=root/'CONFIGC.SP2/CONFIGC.SP2'
    if companion.exists() and any(r['name']=='CONFIGC.HEM' for r in reports):
        pending.append((companion,companion.read_bytes()))
    for target,data in png_updates+pending:
        relative=target.relative_to(root)
        if target.exists():
            previous=backup/'binary_inputs-pc98'/relative
            previous.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(target,previous)
        target.write_bytes(data)
        if args.publish and target.suffix.lower()!='.png':
            destination=w/'kor-pc98'/target.name
            if destination.exists():
                previous=backup/'kor-pc98'/target.name
                previous.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(destination,previous)
            shutil.copy2(target,destination)
            assert destination.read_bytes()==data
        print(target.name,len(data),'bytes; verified'+('; copied to kor-pc98' if args.publish and target.suffix.lower()!='.png' else ''))
    report=w/'reverse/vg'/('encode_png_inputs_'+stamp+'.json')
    report.parent.mkdir(parents=True,exist_ok=True)
    report.write_text(json.dumps({'files':reports,'published':args.publish,
        'backup':str(backup),'companion_SP2':companion.exists()},indent=2)+'\n',encoding='utf-8')
    print('Stage inputs/JSON/original resources unchanged; tile PNGs refreshed automatically. Report:',report)


if __name__=='__main__':main()
