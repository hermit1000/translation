"""Write Gaiden lang and fixed-address JSON to kor-pc98 after validation."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import re
from module.font_table import FontTable
from gspecific.duelist_gaiden.prepare_scripts import CODE_ROOT,DEFAULT_WORKSPACE,create_documents,write_json,resource_names,executable_layout
from gspecific.duelist_gaiden.acmp import decode as decode_acmp, encode_literals
from gspecific.fq.fq3.repack_main import repack
from gspecific.fq.fq3.unpack_main import unpack

def load(path):return json.loads(path.read_text(encoding='utf-8-sig'))

class Encoder:
    def __init__(self,path,custom):
        self.font=FontTable(path,custom_char_path=custom if custom.exists() else None)
        self.required={}
    def character(self,char):
        if 0x20<=ord(char)<=0x7e:return char.encode('ascii')
        code=self.font.get_code(char)
        if not code:raise ValueError(f'Character absent from font table: {char!r}')
        raw=bytes.fromhex(code)
        if (len(raw)!=2 or not(0x81<=raw[0]<=0x9f or 0xe0<=raw[0]<=0xef)
                or not 0x40<=raw[1]<=0xfc or raw[1]==0x7f):
            raise ValueError(f'Invalid two-byte glyph: {char!r} -> {code}')
        self.required[code]=char
        return raw
    def text(self,text,allowed_controls):
        output=bytearray()
        for char in text:
            if ord(char)<32:
                if char not in allowed_controls:raise ValueError(f'Unsupported control: {char!r}')
                output.append(ord(char))
            else:output.extend(self.character(char))
        return bytes(output)
    def fixed(self,text):
        output=bytearray();pos=0
        while pos<len(text):
            char=text[pos];pos+=1
            if char=='|':
                if pos==len(text):raise ValueError('Trailing halfwidth marker')
                char=text[pos];pos+=1;code=self.font.get_code_ascii(char)
            else:code=self.font.get_code(char)
            if not code:raise ValueError(f'Unmapped fixed character: {char!r}')
            raw=bytes.fromhex(code)
            if any(v<32 for v in raw):raise ValueError('Control byte in fixed field')
            output.extend(raw)
            if len(raw)==2:self.required[code]=char
        return bytes(output)

def validate_lang(actual,expected):
    if not isinstance(actual.get('entries'),list):raise ValueError('Missing entries')
    for entry in actual['entries']:
        if not isinstance(entry.get('translation'),str):raise ValueError('Translation must be a string')
    probe=dict(actual,entries=[dict(e,translation='') for e in actual['entries']])
    if probe!=expected:raise ValueError('Language IDs, original text, order or metadata changed')

def rebuild_resource(raw,info,lang,encoder):
    entries={e['id']:e for e in lang['entries']}
    payloads={}
    for r in info['entries']:
        if r['id'] is None:continue
        e=entries[r['id']];text=e['translation']
        payload=bytes.fromhex(r['original_hex']) if text in ('','@keep',e['original']) else encoder.text(text,'\r\n\t' if info['source']=='DEMO.TXL' else '\r\n')
        if info['source']=='STAFF.TXT' and (b'.' in payload or b'/' in payload):
            raise ValueError('STAFF text contains page/ending delimiter')
        payloads[r['id']]=payload
    storage=info['storage']
    if storage=='sequential-nul-slots':
        result=b''.join((payloads[r['id']] if r['id'] else bytes.fromhex(r['original_hex']))+b'\0' for r in info['entries'])
    elif storage=='paragraph-archive':
        # Preserve a byte-identical source when all members are unchanged.
        if all(payloads[r['id']]==bytes.fromhex(r['original_hex']) for r in info['entries']):return raw
        result=bytearray(raw[:info['directory_size']])
        for r in info['entries']:
            payload=payloads[r['id']]+b'\x1a';size=(len(payload)+15)//16
            struct.pack_into('<HH',result,r['offset_field'],len(result)//16,size)
            result.extend(payload+b'\0'*(size*16-len(payload)))
        result=bytes(result)
    elif storage=='delimited-pages':
        result=b''.join((payloads[r['id']] if r['id'] else b'')+bytes.fromhex(r['following_separator_hex']) for r in info['entries'])+bytes.fromhex(info['suffix_hex'])
    else:raise ValueError(f'Unknown storage: {storage}')
    # Keep the source file's proven input budget until larger buffers are verified.
    if len(result)>len(raw):raise ValueError(f"{info['source']} text budget exceeded: {len(result)} > {len(raw)} bytes")
    return result+b'\0'*(len(raw)-len(result))

def verify_resource(output,info,lang,encoder):
    expected={}
    for r in info['entries']:
        if r['id']:
            e=next(e for e in lang['entries'] if e['id']==r['id'])
            expected[r['id']]=bytes.fromhex(r['original_hex']) if e['translation'] in ('','@keep',e['original']) else encoder.text(e['translation'],'\r\n\t' if info['source']=='DEMO.TXL' else '\r\n')
    if info['storage']=='sequential-nul-slots':
        pos=0
        for r in info['entries']:
            end=output.index(0,pos)
            if output[pos:end]!=expected.get(r['id'],bytes.fromhex(r['original_hex'])):
                raise ValueError('Sequential text readback mismatch')
            pos=end+1
        if any(output[pos:]):raise ValueError('Unexpected bytes after sequential text')
    elif info['storage']=='paragraph-archive':
        if len(output)!=info['size']:raise ValueError('Archive size changed')
        for r in info['entries']:
            off,size=struct.unpack_from('<HH',output,r['offset_field']);start=off*16;end=start+size*16
            if not 512<=start<end<=len(output):raise ValueError('Archive member outside data region')
            eof=output.index(0x1a,start,end)
            if output[start:eof]!=expected[r['id']]:raise ValueError('Archive text readback mismatch')
    elif info['storage']=='delimited-pages':
        sep=bytes.fromhex(info['page_separator_hex'])
        content=sep.join(expected.get(r['id'],b'') for r in info['entries'])
        suffix=bytes.fromhex(info['suffix_hex'])
        if output[:len(content)+len(suffix)]!=content+suffix:
            raise ValueError('Page text readback mismatch')
        if any(output[len(content)+len(suffix):]):raise ValueError('Unexpected bytes after pages')
    else:raise ValueError(f"Unknown storage: {info['storage']}")

def write_workspace(workspace,font_path,source_font,*,check_only=False,sync_runtime=True):
    scripts=workspace/'script-pc98';source=workspace/'jpn-pc98'
    expected,_=create_documents(source,source_font)
    exe_name,exe_source,exe_data,_=executable_layout(source)
    encoder=Encoder(font_path,scripts/'custom_char.json');outputs={};reports={}
    for name in resource_names(source):
        info=load(scripts/(name+'_info.json'));lang=load(scripts/(name+'_lang.json'))
        if info!=expected[name+'_info.json']:raise ValueError(f'{name}: info differs from original')
        validate_lang(lang,expected[name+'_lang.json']);stored=(source/name).read_bytes();raw=decode_acmp(stored)
        kept=dict(lang,entries=[dict(e,translation='') for e in lang['entries']])
        if rebuild_resource(raw,info,kept,encoder)!=raw:raise ValueError(f'{name}: source roundtrip failed')
        output=rebuild_resource(raw,info,lang,encoder);verify_resource(output,info,lang,encoder)
        encoded=stored if output==raw else (encode_literals(output) if info.get('compression')=='ACMP' else output)
        if decode_acmp(encoded)!=output:raise ValueError(f'{name}: compressed readback mismatch')
        outputs[name]=encoded
        reports[name]={'entries':len(lang['entries']),'translated':sum(e['translation'] not in ('','@keep') for e in lang['entries']),'size':len(encoded),'decoded_size':len(output),'changed_bytes':sum(a!=b for a,b in zip(raw,output)),'source_roundtrip':True,'readback_verified':True}
    jpn=load(scripts/(exe_name+'_jpn.json'));kor=load(scripts/(exe_name+'_kor.json'))
    if jpn!=expected[exe_name+'_jpn.json'] or kor.keys()!=jpn.keys():raise ValueError('EXE original text or fixed address keys changed')
    raw=exe_data;output=bytearray(raw);allowed=set()
    fields={entry['address']:entry for entry in expected[exe_name+'_info.json']['entries']}
    for key,text in kor.items():
        if not isinstance(text,str):raise ValueError(f'EXE value is not a string: {key}')
        start,last=(int(v,16) for v in key.split('='));end=last+1
        if fields[key]['kind']=='filename':
            if text in ('','@keep',jpn[key]):value=raw[start:end]
            else:
                if not re.fullmatch(r'[A-Za-z0-9_]{8}\.[A-Za-z0-9_]{3}',text):
                    raise ValueError('Expected an ASCII 8.3 manual filename')
                value=text.encode('ascii')
            manual=resource_names(source)[-1]
            reports[manual]['output_name']=value.decode('cp932').upper()
        else:value=raw[start:end] if text in ('','@keep',jpn[key]) else encoder.fixed(text)
        if len(value)!=end-start:raise ValueError(f'{key}: fixed length {len(value)} != {end-start}')
        output[start:end]=value;allowed.update(range(start,end))
    layout_path=scripts/(exe_name+'_layout_kor.json')
    if layout_path.exists():
        alignments=[]
        for key,width in load(layout_path).items():
            if key not in fields or fields[key]['kind']=='filename':raise ValueError(f'Invalid menu field: {key}')
            start,last=(int(v,16) for v in key.split('='))
            original_x=struct.unpack_from('<H',raw,start-6)[0]
            if original_x not in (16,64) or width not in (176,256):raise ValueError(f'Unexpected menu layout: {key}')
            value=bytes(output[start:last+1]);text=value.strip(b' ')
            leading=len(value)-len(value.lstrip(b' '))
            x=(width-len(text)*8)//2-leading*8
            if x<0:raise ValueError(f'Menu label too wide: {key}')
            struct.pack_into('<H',output,start-6,x);allowed.update((start-6,start-5))
            alignments.append(dict(field=key,width=width,original_x=original_x,x=x,
                                   visible_center=x+leading*8+len(text)*4))
        reports[exe_name+'_layout']=dict(centered_entries=alignments)
    if len(output)!=len(raw) or any(a!=b and i not in allowed for i,(a,b) in enumerate(zip(raw,output))):
        raise ValueError('EXE bytes outside permitted spans changed')
    packed=exe_source
    if output!=raw:
        if expected[exe_name+'_info.json'].get('compression')=='EXEPACK':
            header_size=len(raw)-len(unpack(exe_source)[1])
            packed=repack(exe_source,bytes(output[header_size:]))
            if unpack(packed)[0]!=bytes(output):raise ValueError('EXEPACK readback mismatch')
        else:packed=bytes(output)
    outputs[exe_name]=packed
    reports[exe_name]={'entries':len(jpn),'changed_bytes':sum(a!=b for a,b in zip(raw,output)),'size':len(packed),'outside_spans_unchanged':True}
    report={'check_only':check_only,'written':False,'runtime_copied':False,'resources':reports,'font_table':str(font_path),'required_glyphs':dict(sorted(encoder.required.items())),'rendering_patched':False,'rendering_note':'Hangul needs a separate font patch; DEMO.TXL uses a one-byte renderer and also needs renderer support.'}
    runtime=workspace/'kor-pc98-dosbox-x'
    for name in outputs:
        if hashlib.sha256((source/name).read_bytes()).hexdigest()!=expected[name+'_info.json']['sha256']:
            raise ValueError(f'Original resource changed: {name}')
    if not check_only:
        if sync_runtime and not runtime.is_dir():raise ValueError('Missing runtime directory; use --no-sync-runtime')
        for name,data in outputs.items():
            output_name=reports[name].get('output_name',name)
            target=workspace/'kor-pc98'/output_name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
            if target.read_bytes()!=data:raise ValueError(f'Saved file mismatch: {target}')
            if sync_runtime:
                target=runtime/output_name;target.write_bytes(data)
                if target.read_bytes()!=data:raise ValueError(f'Runtime mismatch: {target}')
        report.update(written=True,runtime_copied=sync_runtime)
    write_json(workspace/'reverse/duelist_gaiden/script_write_validation.json',report)
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',type=Path,default=DEFAULT_WORKSPACE)
    parser.add_argument('--font-table',type=Path,default=CODE_ROOT/'font_table/font_table-kor-jin.json')
    parser.add_argument('--source-font-table',type=Path,default=CODE_ROOT/'font_table/font_table-jpn.json')
    parser.add_argument('--check-only',action='store_true')
    parser.add_argument('--sync-runtime',action=argparse.BooleanOptionalAction,default=True)
    args=parser.parse_args()
    report=write_workspace(args.workspace.resolve(),args.font_table.resolve(),args.source_font_table.resolve(),check_only=args.check_only,sync_runtime=args.sync_runtime)
    print(f"Validated {len(report['resources'])} files; written={report['written']}; runtime copied={report['runtime_copied']}")
    print(report['rendering_note'])
if __name__=='__main__':main()
