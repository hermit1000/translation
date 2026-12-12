"""Share adjacent introduction slots and update their original call pointers."""
from pathlib import Path
from datetime import datetime
import argparse,json,re,struct,shutil
from module.font_table import FontTable
from .opening_patch import save


def bounds(key):return tuple(int(x,16) for x in key.split('='))


def trim_padding(text):
    return re.sub(r'(?:\|_|_)+$','',text)


def encode(text,table):
    codes=table.get_codes(text)
    if any(c is None for c in codes):raise ValueError(f'Unsupported character: {text}')
    return bytes.fromhex(''.join(codes))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace',type=Path)
    args=parser.parse_args();w=args.workspace.resolve();repo=Path(__file__).resolve().parents[2]
    tables={lang:FontTable(repo/'font_table'/('font_table-jpn.json' if lang=='jpn' else 'font_table-kor-jin.json'),w/'script-pc98/custom_char.json') for lang in ('jpn','kor')}
    names=['VG_CS.EXE','VG_KAO.EXE'];documents={}
    for name in names:
        documents[name]={lang:json.loads((w/'script-pc98'/(name+'_'+lang+'.json')).read_text(encoding='utf-8')) for lang in ('jpn','kor')}
    cs=documents[names[0]];items=list(cs['jpn'].items());pairs=[]
    for i,(key,text) in enumerate(items):
        if text.startswith('「') and 'ＶＧ' in text and ('選手' in text or 'せんしゅ' in text):
            second=items[i+1][0]
            pairs.append((key,second))
    assert len(pairs)==10
    # Canonical translations are the user's current VG_CS entries.
    canonical={(cs['jpn'][a],cs['jpn'][b]):(cs['kor'][a],cs['kor'][b]) for a,b in pairs}
    changes=[];updates=[]
    for name in names:
        docs=documents[name];jpn=docs['jpn'];kor=docs['kor'];original=(w/'jpn-pc98'/name).read_bytes()
        header=struct.unpack_from('<H',original,8)[0]*16
        dsbase=header+struct.unpack_from('<H',original,header+0x10)[0]*16
        entries=list(jpn.items());selected=[]
        for i,(a,text) in enumerate(entries[:-1]):
            b,nexttext=entries[i+1];match=(text,nexttext)
            if match in canonical:selected.append((a,b,canonical[match]))
        assert len(selected)==10,(name,len(selected))
        replacements={};removed=set();pointer_updates=[]
        for first,second,(one,two) in selected:
            start,end1=bounds(first);start2,end=bounds(second)
            assert start2==end1+3 and original[end1+1:start2]==b'n\x00'
            original1=jpn[first];original2=jpn[second]
            untranslated=(one==original1 and two==original2)
            if untranslated:
                one,two=original1,original2
                one_bytes=original[start:end1+1]
                two_bytes=original[start2:end+1]
            else:
                # Do not move strings that the normal writer would skip.
                assert not any('\u3040'<=c<='\u30ff' for c in one+two),(name,first,'partly untranslated')
                one,two=trim_padding(one),trim_padding(two)
                one_bytes=encode(one,tables['kor']);two_bytes=encode(two,tables['kor'])
            total=end-start+1
            needed=len(one_bytes)+2+len(two_bytes)
            if needed>total:raise ValueError(f'{name} {first}+{second}: {needed-total} bytes over combined space')
            padding=total-needed
            pad='_'*(padding//2)+('|_' if padding%2 else '')
            joined=one+'|n|␀'+two+pad
            merged=f'{start:05X}={end:05X}'
            newstart=start+len(one_bytes)+2
            oldrel=start2-dsbase;newrel=newstart-dsbase
            token=b'\xB8'+struct.pack('<H',oldrel)
            refs=[];pos=header
            while True:
                pos=original.find(token,pos,dsbase)
                if pos<0:break
                # The introduction's pointer is loaded into AX and passed
                # immediately to the dialogue reader, never arbitrary data.
                if original[pos+3:pos+5] in (b'\x50\x9a',b'\x50\x0e'):refs.append(pos+1)
                pos+=1
            assert len(refs)==1,(name,second,refs)
            pointer=refs[0];pk=f'{pointer:05X}={pointer+1:05X}'
            desc=f'VG2 introduction {first} + {second}; second sentence {start2:05X}->{newstart:05X}; first text {len(one_bytes)} bytes then 6E00; update this pointer if first-text byte length changes'
            for lang in ('jpn','kor'):
                ptr=oldrel if lang=='jpn' else newrel
                pointer_updates.append((lang,pk,'0x:'+struct.pack('<H',ptr).hex().upper()+'#'+desc))
            replacements[first]={'jpn':original1+'|n|␀'+original2,'kor':joined,'key':merged}
            removed.add(second)
            expected=one_bytes+b'n\x00'+two_bytes
            if padding:
                expected+=encode(pad,tables['kor'])
            assert len(expected)==total
            assert original[end+1:end+3]==b'n\x00'
            # Japanese merged ranges reconstruct the original exactly.
            assert encode(replacements[first]['jpn'],tables['jpn'])==original[start:end+1]
            if not untranslated:assert encode(joined,tables['kor'])==expected
            changes.append({'file':name,'old_first':first,'old_second_range':second,'merged':merged,
                'pointer_patch':pk,'old_second':f'{start2:05X}','new_second':f'{newstart:05X}',
                'first_bytes':len(one_bytes),'padding_bytes':padding,'untranslated':untranslated,
                'jpn_raw':original[start:end+1].hex(),'kor_raw':expected.hex()})
        for lang in ('jpn','kor'):
            result={}
            for key,value in docs[lang].items():
                if key in removed:continue
                if key in replacements:
                    item=replacements[key];result[item['key']]=item[lang]
                else:result[key]=value
            for plang,key,value in pointer_updates:
                if plang==lang:
                    assert key not in result,(name,key,'already patched')
                    result[key]=value
            updates.append((w/'script-pc98'/(name+'_'+lang+'.json'),result))
        assert set(updates[-1][1])==set(updates[-2][1])
    backup=w/'backup'/('before_VG2_intro_merge_'+datetime.now().strftime('%Y%m%d_%H%M%S'));backup.mkdir(parents=True)
    for path,data in updates:
        shutil.copy2(path,backup/path.name);save(path,data)
    save(w/'reverse/vg2/introduction_merge.json',{'backup':str(backup),'changes':changes,'EXEs_written':False})
    print('Merged',len(changes),'pairs across two EXEs; JSON only. Backup:',backup)


if __name__=='__main__':main()
