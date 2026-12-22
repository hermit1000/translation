"""Verify Alpha PX streams with the original game decoder."""

import struct

from module.pc98_image.formats.agumix_px import decode_px


def verify_native(exe, encoded):
    """Capture the original DGA decoder's rows before the VRAM callback."""
    from unicorn import Uc, UC_ARCH_X86, UC_MODE_16, UC_HOOK_CODE
    from unicorn import x86_const as registers

    header = struct.unpack_from('<H', exe, 8)[0] * 16
    code = bytearray(exe[header:])
    table = struct.unpack_from('<H', exe, 24)[0]
    for number in range(struct.unpack_from('<H', exe, 6)[0]):
        offset, segment = struct.unpack_from('<HH', exe, table + number * 4)
        position = segment * 16 + offset
        value = struct.unpack_from('<H', code, position)[0]
        struct.pack_into('<H', code, position, (value + 0x1000) & 65535)
    width, height, _, expected, _ = decode_px(encoded)
    emulator = Uc(UC_ARCH_X86, UC_MODE_16)
    emulator.mem_map(0, 0x200000)
    emulator.mem_write(0x10000, bytes(code))
    emulator.mem_write(0x50000, encoded)
    for name, value in [('CS', 0x1000), ('DS', 0x5000), ('SS', 0x9000),
                        ('SP', 0xFFFC), ('SI', 0), ('AX', 0xC0), ('BX', 0), ('DX', 0)]:
        emulator.reg_write(getattr(registers, 'UC_X86_REG_' + name), value)
    emulator.mem_write(0x9FFFC, struct.pack('<H', 0xFF00))
    rows = []

    def capture(uc, address, size, user):
        scratch = uc.reg_read(registers.UC_X86_REG_ES) * 16
        rows.append(bytes(uc.mem_read(scratch + width * 2, width)))

    callback = 0x10000 + 0x59C3 - header
    emulator.hook_add(UC_HOOK_CODE, capture, begin=callback, end=callback)
    emulator.emu_start(0x10000 + 0x56F6 - header, 0x1FF00, count=20000000)
    if not (emulator.reg_read(registers.UC_X86_REG_IP) == 0xFF00):
        raise ValueError('Native PX decoder did not return')
    if not (emulator.reg_read(registers.UC_X86_REG_DS) == 0x5000):
        raise ValueError('Native PX decoder changed DS')
    if not (len(rows) == height and b''.join(rows) == expected):
        raise ValueError('Native PX decoder pixels differ')
