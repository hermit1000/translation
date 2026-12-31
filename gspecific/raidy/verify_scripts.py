"""Verify rebuilt label resolution with the original DOS x86 routine."""


def verify_original_label_resolver(executable, decoded, edition):
    from unicorn import Uc, UC_ARCH_X86, UC_MODE_16
    from unicorn.x86_const import (UC_X86_REG_CS, UC_X86_REG_DS, UC_X86_REG_SS,
                                   UC_X86_REG_SP, UC_X86_REG_CX, UC_X86_REG_SI)

    header = int.from_bytes(executable[8:10], "little") * 16
    code = executable[header:]
    # The original label resolver reads table[2 + label * 2], then adds
    # the table-size word to get the next script instruction address.
    pattern = bytes.fromhex("8bd9d1e383c3028a378a570133db8a278a47018bf003f2c3")
    routine = code.find(pattern)
    if routine < 3:
        raise ValueError("Original label resolver signature not found")
    routine -= 5  # mov ax, script_segment; mov ds, ax
    machine = Uc(UC_ARCH_X86, UC_MODE_16)
    machine.mem_map(0, 0x110000)
    machine.mem_write(0x10000, code)
    script_segment = 0x2086 if edition == "cd" else 0x203A
    machine.mem_write(script_segment * 16, decoded)
    machine.reg_write(UC_X86_REG_CS, 0x1000)
    machine.reg_write(UC_X86_REG_SS, 0x4000)
    table_size = int.from_bytes(decoded[:2], "big")
    for index in range(table_size // 2 - 1):
        machine.reg_write(UC_X86_REG_SP, 0x7000)
        machine.mem_write(0x47000, bytes.fromhex("00f0"))
        machine.reg_write(UC_X86_REG_CX, index)
        machine.emu_start(0x10000 + routine, 0x1F000, count=100)
        expected = table_size + int.from_bytes(decoded[2 + index * 2:4 + index * 2], "big")
        if machine.reg_read(UC_X86_REG_SI) != expected or machine.reg_read(UC_X86_REG_DS) != script_segment:
            raise ValueError("Original engine resolves a rebuilt label incorrectly")
    return table_size // 2 - 1
