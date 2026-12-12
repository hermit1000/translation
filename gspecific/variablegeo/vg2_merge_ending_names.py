"""Share VG_KAO's eleven ending-name slots with their following sentences."""
from pathlib import Path
from datetime import datetime
import argparse,json,struct,shutil
from module.font_table import FontTable
from .opening_patch import save
from .vg2_merge_introductions import encode,trim_padding,bounds


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('workspace',type=Path)
    w=parser.parse_args().workspace.resolve();name='VG_KAO.EXE';root=w/'script-pc98'
    docs={lang:json.loads((root/(name+'_'+lang+'.json')).read_text(encoding='utf-8')) for lang in ('jpn','kor')}
    repo=Path(__file__).resolve().parents[2]
    tables={lang:FontTable(repo/'font_table'/('font_table-jpn.json' if lang=='jpn' else 'font_table-kor-jin.json'),root/'custom_char.json') for lang in docs}
    raw=(w/'jpn-pc98'/name).read_bytes();header=struct.unpack_from('<H',raw,8)[0]*16
    dsbase=header+struct.unpack_from('<H',raw,header+0x10)[0]*16
    entries=list(docs['jpn'].items());pairs=[]
    for i,(key,text) in enumerate(entries[:-1]):
        try:start,_=bounds(key)
        except ValueError:continue
        if 0xFF40<=start<=0x10314 and not text.startswith('「'):
            second=entries[i+1][0];assert entries[i+1][1].startswith('「');pairs.append((key,second))
    assert len(pairs)==11
    changes=[];replacements={};removed=set();pointers=[]
    for first,second in pairs:
        start,end1=bounds(first);start2,end=bounds(second)
        assert start2==end1+3 and raw[end1+1:start2]==b'n\0'
        jp1,jp2=docs['jpn'][first],docs['jpn'][second]
        a,b=docs['kor'][first],docs['kor'][second]
        untranslated=a==jp1 and b==jp2
        if untranslated:a_bytes,b_bytes=raw[start:end1+1],raw[start2:end+1]
        else:
            if any('\u3040'<=c<='\u30ff' for c in a+b):raise ValueError(f'{first}: name and following sentence must both be translated before moving')
            a,b=trim_padding(a),trim_padding(b);a_bytes,b_bytes=encode(a,tables['kor']),encode(b,tables['kor'])
        total=end-start+1;free=total-len(a_bytes)-2-len(b_bytes)
        if free<0:raise ValueError(f'{first}: {-free} bytes over combined space')
        pad='_'*(free//2)+('|_' if free%2 else '')
        merged=f'{start:05X}={end:05X}';newstart=start+len(a_bytes)+2
        oldrel=start2-dsbase;newrel=newstart-dsbase
        token=b'\xb8'+struct.pack('<H',oldrel);refs=[];p=header
        while True:
            p=raw.find(token,p,dsbase)
            if p<0:break
            if raw[p+3:p+5] in (b'\x50\x0e',b'\x50\x9a'):refs.append(p+1)
            p+=1
        assert len(refs)==1,(second,refs)
        pk=f'{refs[0]:05X}={refs[0]+1:05X}'
        replacements[first]={'key':merged,'jpn':jp1+'|n|␀'+jp2,'kor':a+'|n|␀'+b+pad}
        assert encode(replacements[first]['jpn'],tables['jpn'])==raw[start:end+1]
        for lang in docs:
            ptr=oldrel if lang=='jpn' else newrel
            comment=f'VG2 ending name {first} + {second}; next sentence {newstart:05X}; name {len(a_bytes)} bytes then 6E00; refresh pointer after editing name length'
            assert pk not in docs[lang]
            pointers.append((lang,pk,'0x:'+struct.pack('<H',ptr).hex().upper()+'#'+comment))
        removed.add(second)
        changes.append({'file':name,'old_first':first,'old_second_range':second,'merged':merged,'pointer_patch':pk,'new_second':f'{newstart:05X}','name_bytes':len(a_bytes)})
    backup=w/'backup'/('before_VG2_ending_name_merge_'+datetime.now().strftime('%Y%m%d_%H%M%S'));backup.mkdir(parents=True)
    for lang,data in docs.items():
        result={}
        for key,value in data.items():
            if key in removed:continue
            if key in replacements:result[replacements[key]['key']]=replacements[key][lang]
            else:result[key]=value
        for plang,key,value in pointers:
            if plang==lang:result[key]=value
        path=root/(name+'_'+lang+'.json');shutil.copy2(path,backup/path.name);save(path,result)
    save(w/'reverse/vg2/ending_name_merge.json',{'changes':changes,'backup':str(backup),'EXEs_written':False})
    print('Eleven names merged with next sentence; JSON only; backup:',backup)


if __name__=='__main__':main()
