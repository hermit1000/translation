import struct
import pytest

from gspecific.nobu5.patch_rename_full import (HEADER,HELPER,HOOK,DISPLAY,FULL_NAME,COPY,CLOSE,INPUT,
                                              SELECTED,BUFFER,PERSON_TABLE,helper_code,make_patches)
from gspecific.nobu5.patch_name_grant import ORIGINAL,HOOK as GRANT_HOOK,RETURN as GRANT_RETURN


@pytest.mark.parametrize('load',[0x400,0x1000,0x2000])
@pytest.mark.parametrize('selected',[0,2])
@pytest.mark.parametrize('accept_given',[False,True])
def test_full_rename_accept_or_cancel_preserves_record_bounds(load,selected,accept_given):
    unicorn=pytest.importorskip('unicorn')
    from unicorn.x86_const import (UC_X86_REG_CS,UC_X86_REG_DS,UC_X86_REG_SS,UC_X86_REG_SP,
                                  UC_X86_REG_BP,UC_X86_REG_BX,UC_X86_REG_AX,UC_X86_REG_IP,UC_X86_REG_SI)
    source=bytearray(0x5e371)
    source[GRANT_HOOK:GRANT_RETURN]=ORIGINAL
    source[0x7487:0x748d]=bytes.fromhex('BF42CAB940DE')
    struct.pack_into('<H',source,0x10,0x1000)
    source[HOOK:HOOK+18]=bytes.fromhex('8D47021E508D1EBAD1B80700900EE83B8BCB')
    source[DISPLAY:DISPLAY+6]=bytes.fromhex('558BEC504040')
    source[COPY:COPY+3]=bytes.fromhex('558BEC')
    source[CLOSE:CLOSE+5]=bytes.fromhex('560EE8DD00')
    source[INPUT:INPUT+6]=bytes.fromhex('558BEC83EC04')
    patches=make_patches(bytes(source))
    u=unicorn.Uc(unicorn.UC_ARCH_X86,unicorn.UC_MODE_16);u.mem_map(0,0x100000)
    base=load*16;ds=0xb000;ss=0xc000;sp=0x7000;recipient=0x1000
    for start,raw,_ in patches:
        if start>=HEADER:u.mem_write(base+start-HEADER,raw)
    u.mem_write(base+0x4ab3*16+0xca42,bytes(0xde40-0xca42))
    assert bytes(u.mem_read(base+HELPER-HEADER,len(helper_code())))==helper_code()
    for register,value in [(UC_X86_REG_CS,load),(UC_X86_REG_DS,ds),(UC_X86_REG_SS,ss),
                           (UC_X86_REG_SP,sp),(UC_X86_REG_BP,0x8000),(UC_X86_REG_BX,recipient),
                           (UC_X86_REG_SI,0x1234)]:u.reg_write(register,value)
    record=bytes(range(1,40));u.mem_write(ds*16+recipient,record)
    family=bytes.fromhex('898a898b898c00');given=bytes.fromhex('89908991899200')
    old_given=record[9:16]
    u.mem_write(ds*16+BUFFER,family)
    u.mem_write(ds*16+SELECTED,struct.pack('<H',selected))
    u.mem_write(ds*16+PERSON_TABLE+2*selected,struct.pack('<H',recipient))
    u.mem_write(ss*16+sp,struct.pack('<HH',0,0xf000))
    events=[]
    def far_return(extra=0):
        stack=u.reg_read(UC_X86_REG_SP);ip,cs=struct.unpack('<HH',bytes(u.mem_read(ss*16+stack,4)))
        u.reg_write(UC_X86_REG_SP,stack+4+extra);u.reg_write(UC_X86_REG_CS,cs);u.reg_write(UC_X86_REG_IP,ip)
    def external(uc,address,size,user):
        file_offset=address-base+HEADER
        if file_offset==COPY:
            stack=u.reg_read(UC_X86_REG_SP)
            offset,segment=struct.unpack('<HH',bytes(u.mem_read(ss*16+stack+4,4)))
            count=u.reg_read(UC_X86_REG_AX);assert count==7
            raw=bytes(u.mem_read(ds*16+u.reg_read(UC_X86_REG_BX),count))
            u.mem_write(segment*16+offset,raw);events.append(('copy',offset,raw));far_return(4)
        elif file_offset==CLOSE:
            events.append(('close',));u.reg_write(UC_X86_REG_BX,0xbeef);far_return()
        elif file_offset==FULL_NAME:
            assert u.reg_read(UC_X86_REG_AX)==selected
            assert u.reg_read(UC_X86_REG_BX)==recipient
            events.append(('redraw',bytes(u.mem_read(ds*16+recipient+2,7)),bytes(u.mem_read(ds*16+recipient+9,7))))
            far_return()
        elif file_offset==INPUT:
            assert u.reg_read(UC_X86_REG_AX)==3
            assert bytes(u.mem_read(ds*16+recipient+2,7))==family
            events.append(('input',));u.mem_write(ds*16+BUFFER,given)
            u.reg_write(UC_X86_REG_AX,int(accept_given));u.reg_write(UC_X86_REG_BX,0xdead);far_return()
    u.hook_add(unicorn.UC_HOOK_CODE,external)
    u.emu_start(base+HOOK-HEADER,0xf0000,count=500)
    changed=bytes(u.mem_read(ds*16+recipient,len(record)))
    assert changed[2:9]==family
    assert changed[9:16]==(given if accept_given else old_given)
    assert changed[:2]==record[:2] and changed[16:]==record[16:]
    assert [e[0] for e in events]==['copy','close','redraw','input']+(['copy'] if accept_given else [])
    assert events[2]==('redraw',family,old_given)
    assert u.reg_read(UC_X86_REG_SP)==sp+4
    assert u.reg_read(UC_X86_REG_SI)==0x1234
