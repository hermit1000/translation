"""Small independent format vectors and malformed-input checks."""
import struct

import pytest

from .image_codec import Bits, decode_gem, decode_toy, huffman_decode, planar_indices


def packed_bits(text):
    text += "0" * (-len(text) % 8)
    return int(text, 2).to_bytes(len(text) // 8, "big")


def test_serialized_huffman_two_leaves():
    # Tree: branch, leaf 'A', leaf 'B'; data path 0,1,1,0.
    stream = packed_bits("1" + "0" + "01000001" + "0" + "01000010" + "0110")
    assert huffman_decode(struct.pack("<I", 4) + stream) == b"ABBA"


def test_huffman_truncation_and_trailing_bytes():
    stream = struct.pack("<I", 100) + packed_bits("1" + "0" + "01000001" + "0" + "01000010")
    with pytest.raises(ValueError, match="truncated"):
        huffman_decode(stream)
    with pytest.raises(ValueError, match="unexpected"):
        huffman_decode(struct.pack("<I", 1) + packed_bits("0" + "01000001") + b"\x00")


def test_gamma_and_bit_order():
    # Independently specified Elias gamma codes: 1,2,3,4,8.
    bits = Bits(packed_bits("1" "010" "011" "00100" "0001000"))
    assert [bits.gamma() for _ in range(5)] == [1, 2, 3, 4, 8]


def test_planar_channel_bits_and_scan_order():
    raw = bytes((128, 64, 32, 16))
    assert planar_indices(raw, 8, 1) == bytes((1, 2, 4, 8, 0, 0, 0, 0))


def test_gem_solid_two_columns():
    # One plane pattern, jump 7 positions, end. Two columns x four rows.
    header = b"Gem\x02\x04\x00" + struct.pack("<HHHI", 65535, 2, 4, 45)
    data = header + bytes(24) + b"\x00" + b"\xff\x00\x00\x00" + b"\x87\x00\x00"
    picture = decode_gem(data)
    assert (picture.width, picture.height) == (16, 4)
    assert picture.indices[:8] == bytes([1] * 8)
    assert picture.indices[-8:] == bytes([1] * 8)
    assert picture.indices[8:16] == bytes(8)


def test_reject_invalid_headers():
    with pytest.raises(ValueError):
        decode_toy(b"TOY5")
    with pytest.raises(ValueError):
        decode_gem(b"Gem\x02")
