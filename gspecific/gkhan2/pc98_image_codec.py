"""Genghis Khan II PC-98 sector-aligned image archives.

Records contain little-endian pixel width/height, followed by interleaved
B/R/G planes. Two literal rows precede 0x96 two-row vertical-copy coding.
The next record begins on a 512-byte boundary. Only the three verified
archives are supported; other game files use different layouts.
"""

from dataclasses import dataclass, replace
from pathlib import Path
import struct

from PIL import Image

from gspecific.nobu2.pc98_image_codec import decode_planar, encode_pak, unpack_pak
from module.pc98_image.palette import PC98_PALETTE_3BPP
from module.pc98_image.planar import encode_interleaved_planar

ARCHIVES = ("PICDATA.DAT", "PACDATA.DAT", "ENDDATA.DAT")
ALIGNMENT = 512


@dataclass(frozen=True)
class Frame:
    offset: int
    width: int
    height: int
    encoded_size: int
    stored_size: int
    planar: bytes

    @property
    def stem(self) -> str:
        return f"{self.offset:06X}"


def read_frames(data: bytes) -> list[Frame]:
    """Parse every record, validating geometry, padding and archive coverage."""
    frames = []
    offset = 0
    while offset < len(data):
        if len(data) - offset >= ALIGNMENT and not any(data[offset:offset + ALIGNMENT]):
            if not frames:
                raise ValueError("Archive begins with an empty sector")
            frames[-1] = replace(frames[-1], stored_size=frames[-1].stored_size + ALIGNMENT)
            offset += ALIGNMENT
            continue
        if offset + 4 > len(data):
            raise ValueError(f"Truncated header at {offset:06X}")
        width, height = struct.unpack_from("<HH", data, offset)
        if not (0 < width <= 640 and width % 8 == 0 and 2 <= height <= 400):
            raise ValueError(f"Invalid geometry at {offset:06X}: {width}x{height}")
        planar, consumed = unpack_pak(data[offset + 4:], width, height, 2, 2)
        encoded_size = 4 + consumed
        end = offset + encoded_size
        aligned_end = (end + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT
        if aligned_end > len(data):
            raise ValueError(f"Truncated sector padding at {offset:06X}")
        if any(data[end:aligned_end]):
            raise ValueError(f"Nonzero sector padding at {offset:06X}")
        frames.append(Frame(offset, width, height, encoded_size, aligned_end - offset, planar))
        offset = aligned_end
    return frames


def image_pixels(path: Path, width: int, height: int) -> bytes:
    """Accept exact PC-98 colors only, avoiding silent color quantization."""
    with Image.open(path) as source:
        if source.size != (width, height):
            raise ValueError(f"{path}: expected {width}x{height}, got {source.size}")
        if "A" in source.getbands() and source.getchannel("A").getextrema() != (255, 255):
            raise ValueError(f"{path}: transparency is not supported")
        pixels = list(source.convert("RGB").getdata())
    palette = {color: index for index, color in enumerate(PC98_PALETTE_3BPP)}
    unknown = set(pixels) - palette.keys()
    if unknown:
        raise ValueError(f"{path}: colors outside PC-98 palette: {sorted(unknown)[:8]}")
    return bytes(palette[color] for color in pixels)


def encode_frame(path: Path, frame: Frame) -> tuple[bytes, bytes, bytes, int]:
    """Encode and round-trip verify a replacement, keeping its original slot."""
    pixels = image_pixels(path, frame.width, frame.height)
    planar = bytes(encode_interleaved_planar(pixels, frame.width, frame.height, 3))
    compressed = encode_pak(planar, frame.width, frame.height, 2, 2)
    decoded, consumed = unpack_pak(compressed, frame.width, frame.height, 2, 2)
    if decoded != planar or consumed != len(compressed):
        raise ValueError(f"{path}: compression round-trip failed")
    _, decoded_pixels = decode_planar(decoded, frame.width, frame.height)
    if decoded_pixels != pixels:
        raise ValueError(f"{path}: pixel round-trip failed")
    record = struct.pack("<HH", frame.width, frame.height) + compressed
    encoded_size = len(record)
    if encoded_size > frame.stored_size:
        raise ValueError(f"{path}: {encoded_size} bytes exceeds slot {frame.stored_size}")
    record += bytes(frame.stored_size - encoded_size)
    return record, planar, pixels, encoded_size
