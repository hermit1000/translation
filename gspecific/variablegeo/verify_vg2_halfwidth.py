"""Execute VG2 readers and the original glyph renderer in a 16-bit CPU."""
import struct
from unicorn import UC_HOOK_CODE,UC_HOOK_INSN
from unicorn.x86_const import *
from .verify_halfwidth import machine


def dialogue(exe,p,text,far=False,width=50,height=10):
    uc,h=machine(exe);g=p['globals'];cs=0x1000+p['cs']
    uc.reg_write(UC_X86_REG_CS,cs);uc.reg_write(UC_X86_REG_DS,0x4000);uc.reg_write(UC_X86_REG_ES,0x5000)
    uc.mem_write(0x40000+g,struct.pack('<7H',10,0,0,width+2,height+1,2,1))
    source=0x50000 if far else 0x40000
    uc.mem_write(source+0x300,text)
    uc.mem_write(0x8FF00,struct.pack('<4H',0xFFF0,0x1000,0x300,0x5000))
    events=[];returned=[]
    glyph=tuple(p['glyph']);wait=tuple(p['wait'])
    clear=(glyph[0]+0x57,glyph[1])
    def hook(u,address,size,_):
        if address==0x1FFF0:returned.append(True);u.emu_stop();return
        instruction=bytes(u.mem_read(address,min(size,5)))
        if instruction[:1]!=b'\x9a':return
        off,seg=struct.unpack_from('<HH',instruction,1)
        target=(off,seg-0x1000)
        sp=u.reg_read(UC_X86_REG_SP)
        if target==glyph:
            x,y,color,char=struct.unpack('<4H',u.mem_read(0x80000+sp,8))
            events.append(('glyph',x,y,color,char))
            for reg,val in [(UC_X86_REG_AX,x),(UC_X86_REG_BX,y),(UC_X86_REG_CX,color),(UC_X86_REG_DX,char)]:u.reg_write(reg,val)
        elif target==wait:events.append(('wait',))
        elif target==clear:events.append(('clear',*struct.unpack('<5H',u.mem_read(0x80000+sp,10))))
        else:raise AssertionError(('Unexpected call',target))
        u.reg_write(UC_X86_REG_IP,u.reg_read(UC_X86_REG_IP)+5)
    uc.hook_add(UC_HOOK_CODE,hook)
    start=p['far'] if far else p['near']
    uc.emu_start(0x10000+start-h,0x1FFF1,count=300000)
    assert returned,('No return',hex(uc.reg_read(UC_X86_REG_IP)))
    return events,struct.unpack('<2H',uc.mem_read(0x40000+g+2,4))


def expected(text,width=50,height=10,wrap_indent=2):
    calls=[];x=y=i=0
    while text[i]:
        if text[i]==ord('n'):x=0;y+=1;i+=1;continue
        size=1 if text[i]<0x80 else 2
        char=int.from_bytes(text[i:i+size],'big');i+=size
        gx,gy=(x+2)*8,(y+1)*16
        calls.extend([('wait',),('wait',),('glyph',gx+1,gy+1,0,char),('glyph',gx+2,gy+1,0,char),('glyph',gx,gy,10,char),('glyph',gx+1,gy,10,char)])
        x+=size
        if x>width:
            x=wrap_indent;y+=1
            if y>height:
                calls.append(('clear',16,16,(width+2)*8+15,(height+1)*16+15,0));x=y=0
    return calls,(x,y)


def native_ascii(exe,p,x):
    uc,h=machine(exe);off,seg=p['glyph']
    uc.reg_write(UC_X86_REG_CS,seg+0x1000);uc.reg_write(UC_X86_REG_DS,0x4000)
    uc.mem_write(0x8FF00,struct.pack('<6H',0xFFF0,0x1000,x,2,15,0x41))
    state={'row':0,'sync':0,'rows':[],'returned':False}
    def incoming(u,port,size,_):
        if port==0x60:state['sync']+=1;return 0 if state['sync']%2 else 0x20
        if port==0xA9:return (state['row']*13+7)&255
        return 0
    def outgoing(u,port,size,value,_):
        if port==0xA5:state['row']=value;state['rows'].append(value)
    def hook(u,address,size,_):
        if address==0x1FFF0:state['returned']=True;u.emu_stop()
    uc.hook_add(UC_HOOK_INSN,incoming,None,1,0,UC_X86_INS_IN)
    uc.hook_add(UC_HOOK_INSN,outgoing,None,1,0,UC_X86_INS_OUT)
    uc.hook_add(UC_HOOK_CODE,hook)
    uc.emu_start((seg+0x1000)*16+off,0x1FFF1,count=300000)
    assert state['returned'] and state['rows']==list(range(16)),state
    # Pixel row data must occupy all sixteen consecutive scanlines.
    touched=[]
    for row in range(20):
        if any(uc.mem_read(0xA8000+row*80,80)):touched.append(row)
    assert touched==list(range(2,18)),touched
    return state['rows']


def verify(original,patched,p):
    assert len(original)==len(patched)
    tests=[]
    golden=[b'\0',bytes.fromhex('82a082a200'),bytes.fromhex('82a06e82a200'),bytes.fromhex('82a082a082a082a082a082a082a000')]
    for far in (False,True):
        for text in golden:
            for width,height in [(50,10),(4,1)]:
                before=dialogue(original,p,text,far,width,height)
                after=dialogue(patched,p,text,far,width,height)
                assert before==after,('Original path mismatch',far,text,width,before,after)
                tests.append('original')
        for text in [b' A1,!.\0',b'A\x82\xa0B 2\x82\xa2.\0',b'ABnCD\0',bytes([c for c in range(0x20,0x7F) if c!=ord('n')])+b'\0']:
            for width,height in [(50,10),(4,1)]:
                actual=dialogue(patched,p,text,far,width,height)
                want=expected(text,width,height,p['wrap_indent'])
                assert actual==want,('Mixed mismatch',far,text,width,actual,want)
                tests.append('mixed')
    for x in (8,9,15):native_ascii(patched,p,x)
    return {'original_path_cases':tests.count('original'),'mixed_width_cases':tests.count('mixed'),'native_ascii_scanline_cases':3,'status':'passed'}
