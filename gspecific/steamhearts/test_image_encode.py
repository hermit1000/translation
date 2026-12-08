"""Encoder contracts, including edits rather than only unchanged passthrough."""
import struct

import pytest

from .image_codec import Picture, decode_gem, decode_hat, decode_hp2, decode_toy, huffman_decode
from .image_encode import (BitWriter, encode_gem, encode_hat, encode_hp2, encode_toy5, huffman_encode,
                           packed_resource, png_pixels, sprite_bytes)


@pytest.mark.parametrize("data", [bytes(1000), b"ABBA", bytes(range(256)) * 3])
def test_huffman(data):
    assert huffman_decode(huffman_encode(data)) == data


def test_hat_edits_over_64k_and_monochrome_validation():
    original = huffman_encode(bytes(38 * 1800))
    picture = decode_hat(original)
    assert encode_hat(original, picture.indices) == original
    pixels = bytearray(picture.indices)
    pixels[0] = pixels[-1] = pixels[65536 * 8] = 1
    encoded = encode_hat(original, bytes(pixels))
    decoded = decode_hat(encoded)
    assert (decoded.width, decoded.height) == (304, 1800)
    assert decoded.indices == pixels
    pixels[0] = 2
    with pytest.raises(ValueError, match="black/white"):
        encode_hat(original, bytes(pixels))


def test_toy5_cache_and_run_edit():
    flags = BitWriter()
    flags.put(1, 1)
    flags.put(1, 1)
    flags.put(0, 14)
    flags.put(32000, 15)
    packed = flags.finish()
    original = b"TOY5\x1a\x00" + struct.pack("<H", len(packed)) + bytes(48) + packed + b"\x00"
    reference = decode_toy(original)
    assert encode_toy5(original, reference.indices) == original
    changed = bytearray(reference.indices)
    changed[0:16] = bytes(range(16))
    changed[-1] = 15
    encoded = encode_toy5(original, bytes(changed))
    assert encoded[:6] == original[:6] and encoded[8:56] == original[8:56]
    assert decode_toy(encoded).indices == changed


def test_gem_edit_column_order_and_patterns():
    header = b"Gem\x02\x04\x00" + struct.pack("<HHHI", 65535, 2, 8, 45)
    original = header + bytes(24) + bytes(5) + b"\x00\x00"
    pixels = bytes((x * 3 + y * 7) % 16 for y in range(8) for x in range(16))
    result = encode_gem(original, pixels)
    assert decode_gem(result).indices == pixels
    assert result[:12] == original[:12]
    assert result[16:41] == original[16:41]


def test_hp2_edit_masks_black_and_preserve_other_frames():
    palette = [(i * 17,) * 3 for i in range(16)]
    ref = Picture(16, 8, bytes(128), palette, b"", {"x": -32, "y": 24, "alpha": bytes(128)})
    frame = sprite_bytes(ref, bytes(128), bytes(128))
    raw = bytearray(16)
    struct.pack_into("<HH", raw, 0, 1, 4)
    raw.extend(frame)
    raw.extend(bytes(64 - len(raw)))
    raw.extend(frame)
    original = packed_resource(bytes(raw))
    indices = bytes([0, 15, 8, 1] + [0] * 124)
    alpha = bytes([255] * 4 + [0] * 124)
    result = encode_hp2(original, palette, {0: (indices, alpha)})
    pictures = decode_hp2(result, palette)
    assert pictures[0].indices == indices
    assert pictures[0].metadata["alpha"] == alpha
    assert pictures[0].metadata["x"] == -32 and pictures[0].metadata["y"] == 24
    assert pictures[1].metadata["alpha"] == bytes(128)


def test_png_rejects_color_and_fractional_alpha(tmp_path):
    from PIL import Image

    ref = Picture(16, 8, bytes(128), [(0, 0, 0)] * 16, b"", {"alpha": bytes(128)})
    path = tmp_path / "edit.png"
    Image.new("RGBA", (16, 8), (1, 2, 3, 255)).save(path)
    with pytest.raises(ValueError, match="outside original palette"):
        png_pixels(path, ref)
    Image.new("RGBA", (16, 8), (0, 0, 0, 128)).save(path)
    with pytest.raises(ValueError, match="alpha"):
        png_pixels(path, ref)


def test_encoder_artifacts_and_partial_frame_input(tmp_path):
    from .decode_images import image_for
    from .encode_images import encode_file

    source = tmp_path / "source"
    source.mkdir()
    edits = tmp_path / "edits"
    edits.mkdir()
    output = tmp_path / "output"
    header = b"Gem\x02\x04\x00" + struct.pack("<HHHI", 65535, 2, 8, 45)
    gem = header + bytes(24) + bytes(5) + b"\x00\x00"
    (source / "SH_CF.HEM").write_bytes(packed_resource(gem))
    palette = decode_gem(gem).palette
    ref = Picture(16, 8, bytes(128), palette, b"", {"x": 0, "y": 0, "alpha": bytes(128)})
    raw = bytearray(16)
    struct.pack_into("<H", raw, 0, 1)
    raw.extend(sprite_bytes(ref, ref.indices, ref.metadata["alpha"]))
    original = packed_resource(bytes(raw))
    path = source / "SH_CFC.HP2"
    path.write_bytes(original)
    assert encode_file(path, edits, output)["status"] == "no edited PNGs"
    ref.metadata["alpha"] = bytes([255] + [0] * 127)
    png = edits / "SH_CFC.HP2.0000.kor.png"
    image_for(ref).save(png)
    input_bytes = png.read_bytes()
    report = encode_file(path, edits, output)
    result = decode_hp2((output / "SH_CFC.HP2/SH_CFC.kor.HP2").read_bytes(), palette)
    assert result[0].metadata["alpha"] == ref.metadata["alpha"]
    assert report["pixel_roundtrip"] == "passed"
    assert (output / "png/SH_CFC.HP2.0000.encoded.kor.png").exists()
    assert (output / "SH_CFC.HP2/SH_CFC.0000.alpha.kor.bin").exists()
    assert path.read_bytes() == original and png.read_bytes() == input_bytes
