"""Gatchaman APR variant: external palette and Votoms-compatible RLE planes."""
import struct

from module.pc98_image.formats.votoms_apr import decode_apr as decode_votoms
from module.pc98_image.formats.votoms_apr import encode_apr as encode_votoms


def as_votoms(raw, palette):
    if len(raw) < 14 or struct.unpack_from('<H', raw)[0] != 0:
        raise ValueError('Expected palette-less Gatchaman APR version 0')
    if len(palette) != 48 or any(value > 15 for value in palette):
        raise ValueError('Expected 16 RGB triplets with 4-bit components')
    return b'\x00\x01' + raw[2:14] + palette + raw[14:]


def decode_apr(raw, palette):
    return decode_votoms(as_votoms(raw, palette))


def encode_apr(indices, template, palette):
    encoded = encode_votoms(indices, as_votoms(template, palette))
    result = b'\x00\x00' + encoded[2:14] + encoded[62:]
    if decode_apr(result, palette).indices != indices:
        raise ValueError('Gatchaman APR round trip failed')
    return result
