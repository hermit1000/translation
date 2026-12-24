"""Relocate checkpoint PCs in Gatchaman saves when translated script sizes change."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from gspecific.gatchaman.dialogue import parse_script

SAVE_SIZE=2618


def checkpoint(raw,slot):
    matches=[r.end//2 for r in parse_script(raw,decode_text=False) if r.opcode==0x15 and r.args==(slot,)]
    if len(matches)!=1:raise ValueError('Save checkpoint is not unique for slot')
    return matches[0]


def repair_bytes(saved,script,slot):
    if len(saved)!=SAVE_SIZE:raise ValueError('Unexpected save size')
    mode,scene,old=struct.unpack_from('<3H',saved,SAVE_SIZE-6)
    if mode!=1:raise ValueError('Unsupported save resource mode')
    new=checkpoint(script,slot)
    result=bytearray(saved);struct.pack_into('<H',result,SAVE_SIZE-2,new)
    if result[:-2]!=saved[:-2]:raise ValueError('Save state outside resume PC changed')
    return bytes(result),dict(slot=slot,scene=scene,old_pc=old,new_pc=new,
                              old_byte_offset=old*2,new_byte_offset=new*2,
                              before_sha256=hashlib.sha256(saved).hexdigest(),
                              after_sha256=hashlib.sha256(result).hexdigest())


def plan_save_updates(workspace,outputs):
    runtime=workspace/'kor-pc98-dosbox-x';new_scripts={name:data for name,data,_ in outputs}
    updates=[];warnings=[]
    for path in sorted(runtime.glob('SAVE_*.DAT')):
        match=re.fullmatch(r'SAVE_00([0-2])\.DAT',path.name,re.I)
        if not match:continue
        slot=int(match[1]);saved=path.read_bytes()
        if len(saved)!=SAVE_SIZE: warnings.append(f'{path.name}: unsupported size; preserved');continue
        mode,scene,pc=struct.unpack_from('<3H',saved,SAVE_SIZE-6)
        name=f'SC_{scene:03d}.DAT';old_path=runtime/name
        if mode!=1 or name not in new_scripts or not old_path.exists():continue
        try:
            before=checkpoint(old_path.read_bytes(),slot);after=checkpoint(new_scripts[name],slot)
            if pc==after:continue
            if pc!=before:
                warnings.append(f'{path.name}: stale checkpoint PC; preserved (save_compat --repair-slot {slot})');continue
            patched,record=repair_bytes(saved,new_scripts[name],slot)
            updates.append((path,saved,patched,record))
        except ValueError as error:warnings.append(f'{path.name}: {error}; preserved')
    return updates,warnings


def apply_save_updates(updates):
    for path,before,after,record in updates:
        if path.read_bytes()!=before:raise ValueError(f'Save changed during encoding: {path}')
    for path,before,after,record in updates:
        path.write_bytes(after)
        if path.read_bytes()!=after:raise ValueError(f'Save verification failed: {path}')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',type=Path,required=True)
    parser.add_argument('--repair-slot',type=int,choices=range(3),required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();runtime=args.workspace/'kor-pc98-dosbox-x'
    path=runtime/f'SAVE_{args.repair_slot:03d}.DAT';saved=path.read_bytes()
    if len(saved)!=SAVE_SIZE:raise ValueError('Unexpected save size')
    mode,scene,pc=struct.unpack_from('<3H',saved,SAVE_SIZE-6)
    patched,record=repair_bytes(saved,(runtime/f'SC_{scene:03d}.DAT').read_bytes(),args.repair_slot)
    if args.apply:
        apply_save_updates([(path,saved,patched,record)])
        report=args.workspace/'reverse/gaccha/save_repair.json'
        report.write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(applied=args.apply,**record)))


if __name__=='__main__':main()
