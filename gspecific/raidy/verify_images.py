"""Compare MOG pixels against the user's original x86 loader using Unicorn."""

import struct


def verify_original_loader(executable, compressed, result, edition):
    from unicorn import Uc, UC_ARCH_X86, UC_MODE_16
    from unicorn.x86_const import (UC_X86_REG_CS, UC_X86_REG_DS, UC_X86_REG_ES,
                                   UC_X86_REG_SS, UC_X86_REG_SP, UC_X86_REG_BP,
                                   UC_X86_REG_SI, UC_X86_REG_DI, UC_X86_REG_DX,
                                   UC_X86_REG_EFLAGS)

    header = int.from_bytes(executable[8:10], "little") * 16
    code = executable[header:]
    # The MOG codec is identical in both executables, at different code offsets.
    signature = bytes.fromhex("ac22c0792ba87074")
    decoder = code.find(signature)
    if decoder < 0:
        raise ValueError("Original MOG loader signature not found")
    shift = decoder - 0x100D
    machine = Uc(UC_ARCH_X86, UC_MODE_16)
    machine.mem_map(0, 0x110000)
    machine.mem_write(0x10000, code)
    machine.reg_write(UC_X86_REG_CS, 0x1000)
    machine.reg_write(UC_X86_REG_SS, 0x4000)
    machine.reg_write(UC_X86_REG_BP, 0x6000)
    machine.reg_write(UC_X86_REG_EFLAGS, 2)
    width_bytes = result["width"] // 8
    height = result["height"]
    position = 64
    decoded = bytearray()
    for x in range(width_bytes):
        machine.mem_write(0x20000, compressed[position:position + 65536])
        machine.mem_write(0x30000, bytes(height * 4))
        machine.reg_write(UC_X86_REG_DS, 0x2000)
        machine.reg_write(UC_X86_REG_ES, 0x3000)
        machine.reg_write(UC_X86_REG_SI, 0)
        machine.reg_write(UC_X86_REG_DI, 0)
        machine.reg_write(UC_X86_REG_DX, 0)
        machine.mem_write(0x46008, struct.pack("<H", 0x105B + shift))
        machine.mem_write(0x4600E, struct.pack("<H", result["origin"] + x))
        machine.mem_write(0x46018, bytes(2))
        machine.mem_write(0x46016, struct.pack("<H", 1))
        commands = 0
        while machine.reg_read(UC_X86_REG_DX) < height:
            machine.reg_write(UC_X86_REG_SP, 0x7000)
            machine.mem_write(0x47000, struct.pack("<H", 0xF000))
            machine.emu_start(0x10000 + decoder, 0x1F000, count=100000)
            commands += 1
            if commands > height * 8 or machine.reg_read(UC_X86_REG_DI) > height * 4:
                raise ValueError("Original loader failed to finish column")
        if machine.reg_read(UC_X86_REG_DI) != height * 4:
            raise ValueError("Original loader output size mismatch")
        column = bytes(machine.mem_read(0x30000, height * 4))
        decoded.extend(column)
        position += machine.reg_read(UC_X86_REG_SI)
        for y in range(height):
            for plane, segment in enumerate((0xA8000, 0xB0000, 0xB8000, 0xE0000)):
                machine.mem_write(segment + result["origin"] + x + y * 80,
                                  column[y * 4 + plane:y * 4 + plane + 1])
    if bytes(decoded) != result["planar"] or compressed[position:] != b"\0":
        raise ValueError("Python decoder differs from original x86 loader")
    return True
