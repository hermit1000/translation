import struct
import pytest

from gspecific.nobu5.patch_name_grant import CODE_SEGMENT, HEADER, HELPER, HELPER_CODE, HOOK, RETURN, ORIGINAL


@pytest.mark.parametrize('load_segment',[0x400,0x1000,0x2000])
@pytest.mark.parametrize('donor_space',[False,True])
@pytest.mark.parametrize('recipient_space',[False,True])
def test_name_grant_helper_handles_spaces_and_relocated_loads(load_segment,donor_space,recipient_space):
    unicorn=pytest.importorskip('unicorn')
    from unicorn.x86_const import (UC_X86_REG_CS,UC_X86_REG_DS,UC_X86_REG_SS,
                                  UC_X86_REG_SP,UC_X86_REG_BP,UC_X86_REG_BX,UC_X86_REG_SI,UC_X86_REG_DI)
    from gspecific.nobu5.patch_name_grant import make_patches
    source=bytearray(0x5E371)
    source[HOOK:RETURN]=ORIGINAL
    struct.pack_into('<H',source,0x10,0x1000)
    source[0x7487:0x748d]=bytes.fromhex('BF42CAB940DE')
    patches=make_patches(bytes(source))
    u=unicorn.Uc(unicorn.UC_ARCH_X86,unicorn.UC_MODE_16);u.mem_map(0,0x100000)
    base=load_segment*16
    for start,raw,_ in patches:
        if start>=HEADER:u.mem_write(base+start-HEADER,raw)
    # Simulate the real C-runtime BSS clear: appended helper must survive.
    u.mem_write(base+0x4AB3*16+0xCA42,bytes(0xDE40-0xCA42))
    assert bytes(u.mem_read(base+HELPER-HEADER,len(HELPER_CODE)))==HELPER_CODE
    ds=0xB000;ss=0xC000;sp=0x7000;bp=0x8000
    for register,value in [(UC_X86_REG_CS,load_segment+CODE_SEGMENT),(UC_X86_REG_DS,ds),
                           (UC_X86_REG_SS,ss),(UC_X86_REG_SP,sp),(UC_X86_REG_BP,bp),(UC_X86_REG_BX,0x2000)]:
        u.reg_write(register,value)
    u.mem_write(ds*16+0xCD4E,struct.pack('<H',0x1000))
    donor=(b' ' if donor_space else b'')+bytes.fromhex('955EC0A8')+b'\0'
    recipient=(b' ' if recipient_space else b'')+bytes.fromhex('B1BB96E5')+b'\0'
    u.mem_write(ds*16+0x1009,donor);u.mem_write(ds*16+0x2009,recipient)
    u.emu_start(base+HOOK-HEADER,base+RETURN-HEADER,count=100)
    assert u.reg_read(UC_X86_REG_CS)==load_segment+CODE_SEGMENT
    assert u.reg_read(UC_X86_REG_SP)==sp
    assert u.reg_read(UC_X86_REG_SI)==0x1009+donor_space
    assert u.reg_read(UC_X86_REG_DI)==0x2009+recipient_space
    assert u.reg_read(UC_X86_REG_BX)==bp-8
    assert bytes(u.mem_read(ds*16+u.reg_read(UC_X86_REG_SI),2))==bytes.fromhex('955E')
    assert bytes(u.mem_read(ds*16+u.reg_read(UC_X86_REG_DI),2))==bytes.fromhex('B1BB')
