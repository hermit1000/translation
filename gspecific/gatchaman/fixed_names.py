"""Extract and rebuild fixed 20-byte JIS name fields without changing stats."""
import hashlib
from .dialogue import decode_jis

SPECS={'CHR.DAT':112,'WEPON.DAT':64}
FORMAT='gaccha-fixed-names-lang-v1'


def documents(name,raw):
    stride=SPECS[name]
    if len(raw)%stride:raise ValueError('Fixed-name record size mismatch')
    entries=[];locations=[]
    for index in range(len(raw)//stride):
        start=index*stride;field=raw[start:start+20]
        end=next((i for i in range(0,20,2) if field[i:i+2]==b'\0\0'),20)
        original=decode_jis(field[:end])
        if not original:continue
        identifier=f'name:{index:03d}'
        entries.append(dict(id=identifier,kind='fixed_name',original=original,translation='',slot=index,max_characters=10))
        locations.append(dict(id=identifier,start=start,end=start+20,original_hex=field.hex()))
    return (dict(format='gaccha-fixed-names-info-v1',source=name,source_sha256=hashlib.sha256(raw).hexdigest(),
                 source_size=len(raw),record_bytes=stride,name_bytes=20,entries=locations),
            dict(format=FORMAT,source=name,entries=entries))


def rebuild_fixed(name,raw,info,lang,encode):
    wanted_info,wanted_lang=documents(name,raw)
    if info!=wanted_info:raise ValueError('Fixed-name source metadata changed')
    try:probe=dict(lang,entries=[dict(e,translation='') for e in lang['entries']])
    except (KeyError,TypeError):raise ValueError('Invalid fixed-name document')
    if probe!=wanted_lang:raise ValueError('Fixed-name IDs, originals or slots changed')
    output=bytearray(raw);translated=0
    for entry in lang['entries']:
        text=entry['translation']
        if not isinstance(text,str):raise ValueError('Fixed-name translation must be text')
        if text in ('','@keep'):continue
        payload=encode(text)
        if not payload or len(payload)>20:raise ValueError(f'{name}:{entry["id"]}: name exceeds 10 cells')
        start=entry['slot']*SPECS[name]
        output[start:start+20]=payload+b'\0'*(20-len(payload));translated+=1
    for start in range(0,len(raw),SPECS[name]):
        if output[start+20:start+SPECS[name]]!=raw[start+20:start+SPECS[name]]:
            raise ValueError('Non-name record bytes changed')
    result=bytes(output)
    # Parse every emitted name as JIS words, including unassigned Korean cells.
    for index in range(len(raw)//SPECS[name]):
        field=result[index*SPECS[name]:index*SPECS[name]+20]
        end=next((i for i in range(0,20,2) if field[i:i+2]==b'\0\0'),20)
        decode_jis(field[:end],decode_text=False)
    return result,dict(file=name,source_bytes=len(raw),output_bytes=len(result),
                       source_sha256=hashlib.sha256(raw).hexdigest(),output_sha256=hashlib.sha256(result).hexdigest(),
                       entries=len(lang['entries']),translated=translated,preserved=len(lang['entries'])-translated,
                       warnings=[],non_name_bytes_preserved=True)
