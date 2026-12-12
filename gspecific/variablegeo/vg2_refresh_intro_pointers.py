"""Refresh merged introduction pointers after editing the first sentence."""
from pathlib import Path
from datetime import datetime
import argparse,json,struct,shutil
from module.font_table import FontTable
from module.script import Script
from .opening_patch import save


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace',type=Path)
    parser.add_argument('--file',choices=['VG_CS.EXE','VG_KAO.EXE'],default='VG_CS.EXE')
    args=parser.parse_args();w=args.workspace.resolve();name=args.file
    repo=Path(__file__).resolve().parents[2]
    table=FontTable(repo/'font_table/font_table-kor-jin.json',w/'script-pc98/custom_char.json')
    path=w/'script-pc98'/(name+'_kor.json');data=json.loads(path.read_text(encoding='utf-8'))
    original=(w/'jpn-pc98'/name).read_bytes()
    header=struct.unpack_from('<H',original,8)[0]*16
    dsbase=header+struct.unpack_from('<H',original,header+0x10)[0]*16
    records=json.loads((w/'reverse/vg2/introduction_merge.json').read_text(encoding='utf-8'))['changes']
    endings=w/'reverse/vg2/ending_name_merge.json'
    if endings.exists():records+=json.loads(endings.read_text(encoding='utf-8'))['changes']
    relevant=[r for r in records if r['file']==name]
    source_json=json.loads((w/'script-pc98'/(name+'_jpn.json')).read_text(encoding='utf-8'))
    changed=[];verified=[];partial={}
    for record in relevant:
        key=record['merged'];pk=record['pointer_patch'];text=data[key]
        start,end=(int(v,16) for v in key.split('='))
        if text==source_json[key]:
            raw=original[start:end+1]
        else:
            codes=table.get_codes(text)
            if None in codes:raise ValueError(f'{key}: unsupported character')
            raw=bytes.fromhex(''.join(codes))
        if len(raw)!=end-start+1:raise ValueError(f'{key}: {len(raw)} bytes, expected {end-start+1}')
        nulls=[i for i,value in enumerate(raw) if value==0]
        index=record.get('terminator_index',0)
        split=nulls[index]
        assert split>0 and raw[split-1]==0x6E and raw[split+1:]
        second=start+split+1
        old=int.from_bytes(bytes.fromhex(data[pk][3:].split('#',1)[0]),'little')+dsbase
        relative=second-dsbase
        assert 0<=relative<=65535
        comment=f'VG2 merged text {key}; part {index+2} starts {second:05X}; after NULL #{index+1}; preceding text/control length {split+1} bytes; refresh after editing earlier parts'
        data[pk]='0x:'+struct.pack('<H',relative).hex().upper()+'#'+comment
        if old!=second:changed.append({'range':key,'pointer':pk,'old_second':f'{old:05X}','new_second':f'{second:05X}'})
        partial[key]=text;partial[pk]=data[pk]
        verified.append((key,pk,raw,second))
    # Verify with the actual project's writer, including its skip rules.
    script=Script();script.add_script(partial)
    built,_=script.write_script(bytearray(original),table)
    assert len(built)==len(original)
    for key,pk,raw,second in verified:
        start,end=(int(v,16) for v in key.split('='))
        off=int(pk.split('=')[0],16)
        assert bytes(built[start:end+1])==raw
        assert dsbase+struct.unpack_from('<H',built,off)[0]==second
        assert built[second-1]==0 and built[second-2]==0x6E
    backup=w/'backup'/('before_VG2_intro_pointer_refresh_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    backup.mkdir(parents=True);shutil.copy2(path,backup/path.name)
    save(path,data)
    save(w/'reverse/vg2'/(name+'.intro_pointer_refresh.json'),{
        'file':name,'checked':len(verified),'changed':changed,'validation':'actual Script.write_script, all merged bytes and pointers matched',
        'EXEs_written':False,'backup':str(backup)})
    print(name,'checked',len(verified),'updated',len(changed),'pointers; text unchanged; EXE not written')
    for change in changed:print(change)


if __name__=='__main__':main()
