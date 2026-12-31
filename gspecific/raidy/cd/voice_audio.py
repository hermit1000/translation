"""Preserve preloaded PCM86 speech when starting the CD voice stream."""

import struct


def patch_voice_fifo(executable):
    """Move the FIFO reset before the two initial PCM buffer writes."""
    if executable[:2] != b"MZ":
        raise ValueError("Not a DOS executable")
    header = int.from_bytes(executable[8:10], "little") * 16
    start = 0x79B9

    def calls(targets):
        return b"".join(b"\xE8" + struct.pack("<H", (target - (start + index * 3) - 3) & 0xFFFF)
                        for index, target in enumerate(targets))

    before = calls((0x7B60, 0x7B2E, 0x7B60, 0x7B9F))
    after = calls((0x7B9F, 0x7B60, 0x7B2E, 0x7B60))
    offset = header + start
    if executable[offset:offset + len(before)] != before:
        raise ValueError("Unrecognized ZVA21 PCM86 prefill/reset sequence")
    result = executable[:offset] + after + executable[offset + len(before):]
    if len(result) != len(executable):
        raise ValueError("Voice FIFO patch changed executable size")
    return result, dict(offset=offset, before_hex=before.hex(), after_hex=after.hex(),
                        reason="Reset PCM86 FIFO before prefilling; retain first 16384 speech samples")
