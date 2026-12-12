"""Fixed-size VG2 mixed-width dialogue patches, exported through script JSON."""
from pathlib import Path
from datetime import datetime
import argparse
import json
import struct
import shutil
from .halfwidth_patch import Code
from .opening_patch import save, applied

FILES=('VG_CS.EXE','VG_KAO.EXE','VG_MENU.EXE')
STARTS=(0x1312,0x19CE,0x1246)


def plan(original,start):
    far_entry,end=start+0x124,start+0x244
    assert original[start:start+6]==bytes.fromhex('558bec83ec06')
    assert original[far_entry:far_entry+6]==bytes.fromhex('558bec83ec04')
    header=struct.unpack_from('<H',original,8)[0]*16
    g=struct.unpack_from('<H',original,start+0xCF)[0]-2
    wait=struct.unpack_from('<HH',original,start+0x11)
    glyph=struct.unpack_from('<HH',original,start+0x52)
    assert original[start+0xF7]==0xE8
    clear=start+0xFA+struct.unpack_from('<h',original,start+0xF8)[0]
    wrap_indent=struct.unpack_from('<H',original,start+0xE3)[0]
    assert wrap_indent in (0,2)
    table=struct.unpack_from('<H',original,24)[0]
    slots=[]
    for i in range(struct.unpack_from('<H',original,6)[0]):
        entry=table+i*4
        off,seg=struct.unpack_from('<HH',original,entry)
        if start<=header+seg*16+off<end:slots.append((entry,seg))
    assert len(slots)==12 and len({s for _,s in slots})==1
    cs=slots[0][1]
    code=Code(start)
    reloc=[]
    def emit(s):code.emit(s)
    def word(v):code.data.extend(struct.pack('<H',v))
    def memory(op,delta):emit(op);word(g+delta)
    def far(target):
        emit('9a');word(target[0]);reloc.append(code.address);word(target[1])
    emit('55 8bec 57 56 06 1e07 8b7606')
    code.branch('e8','loop',2)
    emit('07 5e5f5d cb')
    code.label('loop')
    emit('268a04 0ac0');code.branch('0f84','done',2)
    emit('3c6e');code.branch('0f84','newline',2)
    far(wait);far(wait)
    emit('268b04 3c80');code.branch('72','narrow')
    emit('86e0 83c602 bb0200');code.branch('eb','character')
    code.label('narrow');emit('32e4 46 bb0100')
    code.label('character');emit('8bf8 53')
    memory('a1',10);memory('0306',2);emit('c1e003 8bd8')
    memory('a1',12);memory('0306',4);emit('c1e004 8bd0')
    emit('43 42 33c9');code.branch('e8','draw',2)
    emit('43');code.branch('e8','draw',2)
    emit('83eb02 4a');memory('8b0e',0);code.branch('e8','draw',2)
    emit('43');code.branch('e8','draw',2)
    emit('5b');memory('011e',2)
    memory('a1',6);memory('2b06',10);memory('3b06',2)
    code.branch('7d','again')
    memory('c706',2);word(wrap_indent)
    memory('ff06',4)
    memory('a1',8);memory('2b06',12);memory('3b06',4)
    code.branch('7d','again')
    emit('0e');code.branch('e8',clear,2)
    code.label('again');code.branch('e9','loop',2)
    code.label('newline');emit('46');memory('c706',2);word(0)
    memory('ff06',4);code.branch('e9','loop',2)
    code.label('done');emit('c3')
    code.label('draw');emit('50 53 51 52 57 51 52 53');far(glyph)
    emit('83c408 5a595b58 c3')
    assert code.address<=far_entry
    code.data.extend(b'\x90'*(far_entry-code.address))
    emit('55 8bec 57 56 c47606');code.branch('e8','loop',2);emit('5e5f5d cb')
    while len(reloc)<len(slots):
        reloc.append(code.address);word(glyph[1])
    payload=code.finish()
    assert len(payload)<=end-start
    patches=[(start,payload.ljust(end-start,b'\x90'),f'VG2 near/far dialogue {start:05X}/{far_entry:05X}: ASCII 1 byte 8px; double-byte 16px; n newline')]
    for i,((entry,_),address) in enumerate(zip(slots,reloc)):
        off=address-header-cs*16
        patches.append((entry,struct.pack('<H',off),f'VG2 dialogue {start:05X}: MZ relocation {i+1}; target code {address:05X}'))
    # Locate the native ASCII row table from its distinctive 16-row pattern.
    signature=b''.join(bytes((r,r%2)) for r in range(16))
    glyph_base=header+glyph[1]*16
    row=original.find(signature,glyph_base,glyph_base+glyph[0])
    assert row>=0 and original.find(signature,row+1,glyph_base+glyph[0])<0
    patches.append((row,b''.join(bytes((r,0)) for r in range(16)),'VG2 ASCII glyph full 8x16 height; remove alternating scanline compression'))
    profile={'near':start,'far':far_entry,'end':end,'clear':clear,'wrap_indent':wrap_indent,'header':header,'cs':cs,'globals':g,'wait':wait,'glyph':glyph,'row_table':row,'labels':code.labels}
    return sorted(patches),profile


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace',type=Path)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();w=args.workspace.resolve()
    from .verify_vg2_halfwidth import verify
    plans=[];reports=[]
    for name,start in zip(FILES,STARTS):
        original=(w/'jpn-pc98'/name).read_bytes()
        patches,profile=plan(original,start)
        result=verify(original,applied(original,patches),profile)
        plans.append((name,original,patches));reports.append({'file':name,'profile':profile,'verification':result,'size':len(original)})
    if args.apply:
        backup=w/'backup'/('before_VG2_halfwidth_'+datetime.now().strftime('%Y%m%d_%H%M%S'));backup.mkdir(parents=True)
        updates=[]
        for name,original,patches in plans:
            for lang in ('jpn','kor'):
                path=w/'script-pc98'/(name+'_'+lang+'.json')
                data=json.loads(path.read_text(encoding='utf-8'))
                for off,replacement,comment in patches:
                    end=off+len(replacement)
                    key=f'{off:05X}={end-1:05X}'
                    for existing in data:
                        try:a,b=(int(v,16) for v in existing.split('='))
                        except ValueError:continue
                        if a<end and b>=off and existing!=key:
                            raise ValueError(f'Overlapping existing JSON patch: {path.name} {existing} / {key}')
                    raw=original[off:end] if lang=='jpn' else replacement
                    data[key]='0x:'+raw.hex().upper()+'#'+comment
                updates.append((path,data))
        for path,data in updates:
            shutil.copy2(path,backup/path.name);save(path,data)
        print('JSON updated; backup:',backup)
    save(w/'reverse/vg2/halfwidth_validation.json',{'files':reports,'applied':args.apply,'EXEs_written':False,'reserved_ASCII':'n = original newline control'})
    for result in reports:print(result['file'],result['verification'])


if __name__=='__main__':main()
