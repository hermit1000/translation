"""CPU checks for shared VG dialogue readers and native ASCII scanline output."""
from pathlib import Path
import struct

from unicorn import Uc, UC_ARCH_X86, UC_MODE_16, UC_HOOK_CODE, UC_HOOK_INSN
from unicorn.x86_const import (UC_X86_REG_AX, UC_X86_REG_BX, UC_X86_REG_CX, UC_X86_REG_DX,
    UC_X86_REG_CS, UC_X86_REG_DS, UC_X86_REG_ES, UC_X86_REG_SS, UC_X86_REG_SP,
    UC_X86_REG_IP, UC_X86_REG_SI, UC_X86_REG_DI, UC_X86_INS_IN, UC_X86_INS_OUT)

from .opening_patch import applied


def machine(exe):
    uc = Uc(UC_ARCH_X86, UC_MODE_16)
    uc.mem_map(0, 0x200000)
    header = struct.unpack_from('<H', exe, 8)[0] * 16
    image = bytearray(exe[header:])
    count, table = struct.unpack_from('<H', exe, 6)[0], struct.unpack_from('<H', exe, 24)[0]
    for index in range(count):
        offset, segment = struct.unpack_from('<HH', exe, table + index * 4)
        position = segment * 16 + offset
        value = struct.unpack_from('<H', image, position)[0]
        struct.pack_into('<H', image, position, (value + 0x1000) & 65535)
    uc.mem_write(0x10000, bytes(image))
    uc.reg_write(UC_X86_REG_SS, 0x8000)
    uc.reg_write(UC_X86_REG_SP, 0xFF00)
    return uc, header


def dialogue(exe, text, far=False, width=50, height=10, table_index=None):
    uc, header = machine(exe)
    uc.reg_write(UC_X86_REG_CS, 0x1525)
    uc.reg_write(UC_X86_REG_DS, 0x4000)
    uc.reg_write(UC_X86_REG_ES, 0x5000)
    uc.mem_write(0x42020, struct.pack('<7H', 10, 0, 0, width + 2, height + 1, 2, 1))
    source = 0x50000 if far else 0x40000
    uc.mem_write(source + 0x300, text)
    if table_index is not None:
        uc.mem_write(0x50000, text)
        entry = 0x7F1E
        frame = (0xFFF0, 0x1000, 0x5000, table_index)
    else:
        entry = 0x7DFE if far else 0x7CDA
        frame = (0xFFF0, 0x1000, 0x300, 0x5000)
    uc.mem_write(0x8FF00, struct.pack('<' + 'H' * len(frame), *frame))
    calls, returned = [], []

    def hook(uc, address, size, _):
        if address == 0x1FFF0:
            returned.append(True)
            uc.emu_stop()
            return
        instruction = bytes(uc.mem_read(address, min(size, 5)))
        if instruction[:1] != b'\x9a':
            return
        offset, segment = struct.unpack_from('<HH', instruction, 1)
        sp = uc.reg_read(UC_X86_REG_SP)
        if (segment, offset) == (0x297F, 0x4F8):
            x, y, color, glyph = struct.unpack('<4H', bytes(uc.mem_read(0x80000 + sp, 8)))
            calls.append(('glyph', x, y, color, glyph))
            # Match the real C wrapper's volatile-register return values.
            for register, value in ((UC_X86_REG_AX, x), (UC_X86_REG_BX, y),
                                    (UC_X86_REG_CX, color), (UC_X86_REG_DX, glyph)):
                uc.reg_write(register, value)
        elif (segment, offset) == (0x297F, 0x536):
            calls.append(('clear', *struct.unpack('<5H', bytes(uc.mem_read(0x80000 + sp, 10)))))
        else:
            assert (segment, offset) == (0x259A, 9), (segment, offset)
            calls.append(('wait',))
        uc.reg_write(UC_X86_REG_IP, uc.reg_read(UC_X86_REG_IP) + 5)

    uc.hook_add(UC_HOOK_CODE, hook)
    uc.emu_start(0x10000 + entry - header, 0x1FFF1, count=300000)
    assert returned, ('dialogue did not return', far, text[:20], hex(uc.reg_read(UC_X86_REG_IP)),
                      hex(uc.reg_read(UC_X86_REG_SI)), hex(uc.reg_read(UC_X86_REG_DI)), calls[-8:])
    cursor = struct.unpack('<2H', bytes(uc.mem_read(0x42022, 4)))
    return calls, cursor


def expected(text, width=50, height=10):
    calls, x, y, i = [], 0, 0, 0
    while text[i]:
        if text[i] == ord('n'):
            x, y, i = 0, y + 1, i + 1
            continue
        size = 1 if text[i] < 0x80 else 2
        code = int.from_bytes(text[i:i+size], 'big')
        i += size
        calls.extend([('wait',), ('wait',)])
        gx, gy = (2 + x) * 8, (1 + y) * 16
        calls.extend([('glyph', gx + 1, gy + 1, 0, code),
                      ('glyph', gx + 2, gy + 1, 0, code),
                      ('glyph', gx, gy, 10, code),
                      ('glyph', gx + 1, gy, 10, code)])
        x += size
        if x > width:
            x, y = 0, y + 1
            if y > height:
                calls.append(('clear', 16, 16, (width + 2) * 8 + 15, (height + 1) * 16 + 15, 0))
                x, y = 0, 0
    return calls, (x, y)


def native_ascii(exe, x):
    uc, header = machine(exe)
    uc.reg_write(UC_X86_REG_CS, 0x297F)
    uc.reg_write(UC_X86_REG_DS, 0x4000)
    uc.mem_write(0x8FF00, struct.pack('<6H', 0xFFF0, 0x1000, x, 2, 15, 0x41))
    state = {'row': 0, 'sync': 0, 'rows': [], 'returned': False}

    def incoming(uc, port, size, _):
        if port == 0x60:
            state['sync'] += 1
            return 0 if state['sync'] % 2 else 0x20
        if port == 0xA9:
            return (state['row'] * 13 + 7) & 255
        return 0

    def outgoing(uc, port, size, value, _):
        if port == 0xA5:
            state['row'] = value
            state['rows'].append(value)

    def hook(uc, address, size, _):
        if address == 0x1FFF0:
            state['returned'] = True
            uc.emu_stop()

    uc.hook_add(UC_HOOK_INSN, incoming, None, 1, 0, UC_X86_INS_IN)
    uc.hook_add(UC_HOOK_INSN, outgoing, None, 1, 0, UC_X86_INS_OUT)
    uc.hook_add(UC_HOOK_CODE, hook)
    uc.emu_start(0x10000 + 0x1BCE8 - header, 0x1FFF1, count=200000)
    assert state['returned'] and state['rows'] == list(range(16)), state
    for row in range(16):
        bits = (row * 13 + 7) & 255
        actual = bytes(uc.mem_read(0xA8000 + (row + 2) * 80, 2))
        wanted = bytes([bits >> x, ((bits << (8 - x)) & 255) if x else 0])
        assert actual == wanted, (row, actual, wanted)


def verify(original, patches, profile, workspace=None):
    patched = applied(original, patches)
    assert len(original) == len(patched)
    baseline = 0
    for far in (False, True):
        for text in (b'\x88\xeb\x90\x61n\x8a\xc0\0', b'\x81\x40' * 8 + b'\0', b'\0', b'nn\0'):
            for width, height in ((50, 10), (2, 0)):
                old = dialogue(original, text, far, width, height)
                new = dialogue(patched, text, far, width, height)
                assert old == new == expected(text, width, height), (far, text, old, new)
                baseline += 1
    mixed = 0
    for far in (False, True):
        for text in (b' \x88\xeb.A1-?n\x90\x61\0', b'  ABC123!?.,/()_-\0', b'1n2n3\0'):
            for width, height in ((50, 10), (2, 0)):
                assert dialogue(patched, text, far, width, height) == expected(text, width, height)
                mixed += 1
    for x in (0, 3, 7):
        native_ascii(patched, x)
    txt_rows = 0
    if workspace is not None:
        for file in sorted((Path(workspace) / 'jpn-pc98').glob('*.TXT')):
            raw = file.read_bytes()
            if raw[:2] != b'\x24\x00':
                continue
            for index in range(18):
                assert dialogue(original, raw, True, table_index=index) == dialogue(patched, raw, True, table_index=index)
                txt_rows += 1
    return {'original_double_byte_and_control_cases': baseline, 'mixed_ASCII_cases': mixed,
            'native_8x16_graphics_cases': 3, 'original_TXT_table_rows': txt_rows,
            'result': 'passed', 'live_test': 'pending'}
