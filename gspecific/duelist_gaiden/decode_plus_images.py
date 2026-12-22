"""Decode Alpha+ image resources without running the game or installer."""

from pathlib import Path
import argparse
import math
import struct
import hashlib
import json
from PIL import Image, ImageDraw
from module.pc98_image.formats.agumix_px import decode_px

from unicorn import Uc, UC_ARCH_X86, UC_MODE_16, UC_HOOK_INTR
from unicorn.x86_const import *


def decompress_acmp(data, exe):
    if not data.startswith(b"ACMP"):
        return data
    expected = struct.unpack_from("<I", data, 8)[0]
    machine = Uc(UC_ARCH_X86, UC_MODE_16)
    machine.mem_map(0, 0x200000)
    machine.mem_write(0x10000, exe[0x200:])
    machine.mem_write(0x1701C, struct.pack("<7H", 0x4000, 0, 0x800, 0x7F0, 0, 0, 0))
    position = 0

    def interrupt(uc, number, _):
        nonlocal position
        assert number == 0x21
        ah = uc.reg_read(UC_X86_REG_AH)
        if ah == 0x3F:
            count = uc.reg_read(UC_X86_REG_CX)
            chunk = data[position:position + count]
            address = uc.reg_read(UC_X86_REG_DS) * 16 + uc.reg_read(UC_X86_REG_DX)
            uc.mem_write(address, chunk)
            position += len(chunk)
            uc.reg_write(UC_X86_REG_AX, len(chunk))
        elif ah == 0x3E:
            uc.reg_write(UC_X86_REG_AX, 0)
        else:
            raise ValueError(f"Unexpected DOS call: {ah:02X}")
        uc.reg_write(UC_X86_REG_EFLAGS, uc.reg_read(UC_X86_REG_EFLAGS) & ~1)

    machine.hook_add(UC_HOOK_INTR, interrupt)
    for register, value in [(UC_X86_REG_CS, 0x1000), (UC_X86_REG_IP, 0x7043),
                            (UC_X86_REG_DS, 0x4000), (UC_X86_REG_ES, 0x6000),
                            (UC_X86_REG_DI, 0), (UC_X86_REG_BX, 5),
                            (UC_X86_REG_SS, 0xE000), (UC_X86_REG_SP, 0xFF00)]:
        machine.reg_write(register, value)
    machine.mem_write(0xEFF00, struct.pack("<H", 0xFF00))
    machine.emu_start(0x17043, 0x1FF00, count=10000000)
    assert machine.reg_read(UC_X86_REG_IP) == 0xFF00, "Decoder did not return"
    size = machine.reg_read(UC_X86_REG_AX) | machine.reg_read(UC_X86_REG_DX) << 16
    assert size == expected, (size, expected)
    return bytes(machine.mem_read(0x60000, size))


def decode_sprites(raw, *, allow_missing_tail=False):
    """Read four-pixel columns, two scanlines per masked planar group.

    DGP.EXE 0x4BBF walks this stream; 0x4BF9 reads the two nibble masks
    and their four planar nibbles. Frame dimensions are stored in units
    of four horizontal pixels and eight vertical pixels.
    """
    size, count = struct.unpack_from("<HH", raw)
    assert size * 16 == len(raw) or (allow_missing_tail and size * 16 > len(raw)), (size * 16, len(raw))
    palette = [tuple(v * 17 for v in raw[o:o + 3]) for o in range(4, 52, 3)]
    assert all(v <= 255 for color in palette for v in color)
    frames = []
    for number in range(count):
        offset = struct.unpack_from("<H", raw, 52 + number * 2)[0] * 16
        if allow_missing_tail and offset == len(raw) and size * 16 > len(raw):
            assert number == count - 1, (number, count)
            continue
        assert 512 <= offset < len(raw), (number, offset, len(raw))
        blocks, columns = raw[offset:offset + 2]
        assert blocks and columns, (number, offset, blocks, columns)
        width, height = blocks * 4, columns * 8
        indices = bytearray(width * height)
        alpha = bytearray(width * height)
        pos = offset + 2
        for block in range(blocks):
            group = 0
            while group < columns * 4:
                command = raw[pos]
                pos += 1
                if command == 0:
                    break
                if command < 128:
                    group += command
                    assert group <= columns * 4, (number, offset, pos, group, columns * 4)
                    continue
                length = command & 127
                assert group + length <= columns * 4, (number, offset, pos, group, length, columns * 4)
                for _ in range(length):
                    mask = raw[pos]
                    pos += 1
                    if mask == 0:
                        pos += 1
                        group += 1
                        continue
                    for half in range(2):
                        bits = (mask >> (4 if half == 0 else 0)) & 15
                        if bits:
                            planes = raw[pos:pos + 2]
                            pos += 2
                            nibbles = [planes[0] >> 4, planes[0] & 15,
                                       planes[1] >> 4, planes[1] & 15]
                        else:
                            pos += 1
                            nibbles = [0] * 4
                        for pixel in range(4):
                            x = block * 4 + pixel
                            y = group * 2 + half
                            at = y * width + x
                            value = sum(((v >> (3 - pixel)) & 1) << plane
                                        for plane, v in enumerate(nibbles))
                            indices[at] = value
                            alpha[at] = 255 if bits & (8 >> pixel) else 0
                    group += 1
        image = Image.frombytes("P", (width, height), bytes(indices))
        image.putpalette([v for color in palette for v in color])
        image = image.convert("RGBA")
        image.putalpha(Image.frombytes("L", (width, height), bytes(alpha)))
        frames.append((offset, image, bytes(indices), bytes(alpha)))
    return palette, frames


def write_json(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + "\n")
                     .replace("\n", "\r\n").encode("utf-8"))


def sheet(images, labels, columns=8):
    cell_width = max(image.width for image in images) + 12
    cell_height = max(image.height for image in images) + 28
    result = Image.new("RGB", (cell_width * min(columns, len(images)),
                               cell_height * math.ceil(len(images) / columns)), (72, 72, 72))
    draw = ImageDraw.Draw(result)
    for i, (image, label) in enumerate(zip(images, labels)):
        x, y = (i % columns) * cell_width, (i // columns) * cell_height
        result.paste(image, (x + 6, y + 22), image if image.mode == "RGBA" else None)
        draw.text((x + 6, y + 4), label, fill="white")
    return result


def decode_resource(source, destination, png_folder, exe):
    data = source.read_bytes()
    name, stem = source.name, source.stem
    folder = destination / name
    folder.mkdir(parents=True, exist_ok=True)
    png_folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{stem}.jpn{source.suffix}").write_bytes(data)
    metadata = dict(source=str(source), source_sha256=hashlib.sha256(data).hexdigest(),
                    original_size=len(data), encoded_size=None, stored_size=None,
                    padding_byte=None, images=[])

    def save_image(image, label, indices=None, alpha=None, **extra):
        filename = label + ".jpn.png"
        image.save(folder / filename)
        flat = png_folder / (name + "__" + filename)
        image.save(flat)
        with Image.open(flat) as saved:
            assert saved.convert("RGBA").tobytes() == image.convert("RGBA").tobytes()
        if indices is not None:
            (folder / (label + ".idx.jpn.bin")).write_bytes(indices)
        if alpha is not None:
            (folder / (label + ".alpha.jpn.bin")).write_bytes(alpha)
        metadata["images"].append(dict(png=filename, width=image.width, height=image.height, **extra))

    def px(payload, label, **extra):
        width, height, palette, indices, position = decode_px(payload)
        assert len(indices) == width * height and max(indices) < 16
        image = Image.frombytes("P", (width, height), indices)
        image.putpalette([v for color in palette for v in color])
        save_image(image, label, indices, compression="agumix-px", bpp=4,
                   palette_rgb=palette, consumed_bits=position, **extra)
        return image

    if source.suffix in (".PX", ".BGX"):
        metadata["format"] = "agumix-px"
        px(data, stem)
    elif source.suffix == ".PXL":
        metadata["format"] = "paragraph-archive"
        for offset in range(0, 512, 16):
            entry = data[offset:offset + 16]
            if not entry[0]:
                continue
            member = entry[:12].split(b"\0")[0].decode("ascii")
            start, size = struct.unpack_from("<HH", entry, 12)
            start, size = start * 16, size * 16
            assert 512 <= start < start + size <= len(data)
            payload = data[start:start + size]
            if member.endswith(".PX"):
                label = f"{start:06X}"
                (folder / (label + ".cmp.jpn.bin")).write_bytes(payload)
                px(payload, label, member=member, offset=start, original_size=size)
            else:
                metadata.setdefault("non_image_members", []).append(dict(name=member, offset=start, size=size))
    elif source.suffix in (".SP2", ".SPZ", ".SZ0", ".SZ2", ".SZP"):
        metadata["format"] = "agumix-masked-planar-sprites"
        raw = decompress_acmp(data, exe)
        if source.suffix == ".SZ0":
            second = source.with_suffix(".SZ1")
            continuation = second.read_bytes()
            raw += decompress_acmp(continuation, exe)
            metadata["continuation"] = dict(source=str(second),
                sha256=hashlib.sha256(continuation).hexdigest(), size=len(continuation))
            (folder / (second.stem + ".jpn.SZ1")).write_bytes(continuation)
        (folder / (stem + ".decompressed.jpn.bin")).write_bytes(raw)
        palette, frames = decode_sprites(raw, allow_missing_tail=source.suffix == ".SZ0")
        declared_size, declared_frames = struct.unpack_from("<HH", raw)
        metadata["declared_decompressed_size"] = declared_size * 16
        metadata["actual_decompressed_size"] = len(raw)
        metadata["declared_frames"] = declared_frames
        metadata["unavailable_tail_frames"] = declared_frames - len(frames)
        if declared_frames > len(frames):
            metadata["tail_note"] = "Last frame points exactly to EOF; its pixel bytes are absent from the input pair. No image was fabricated."
        for i, (offset, image, indices, alpha) in enumerate(frames):
            save_image(image, f"{i:03d}", indices, alpha, frame=i, offset=offset,
                       bpp=4, palette_rgb=palette)
        contact = sheet([f[1] for f in frames], [f"{i:03d}" for i in range(len(frames))])
        contact.save(png_folder / (name + "__sheet.png"))
        contact.save(folder / (stem + ".sheet.jpn.png"))
    elif name == "DGLOGO1.BIN":
        assert len(data) == 4096
        metadata["format"] = "16-masked-nibble-32x32-glyphs"
        metadata["bit_order"] = "msb-first; high nibble black interior, low nibble coverage mask"
        metadata["bytes_per_row"] = 8
        metadata["bytes_per_glyph"] = 256
        metadata["raw_pixel_size"] = [32, 32]
        metadata["display_pixel_size"] = [64, 64]
        metadata["display_verification"] = "round1 at screenshot x=288,y=104; all 4368 covered pixels match"
        metadata["draw_scale"] = [2, 1]
        metadata["renderer"] = "unpacked DGA.EXE file 0x1836C; lookup tables 0x18990 and 0x18A90"
        metadata["loader"] = "DGA.EXE unpacked file 0x5383; 256 bytes per selected glyph"
        frames = []
        for number in range(16):
            chunk = data[number * 256:(number + 1) * 256]
            ink = bytearray()
            mask = bytearray()
            for value in chunk:
                for bit in (8, 4, 2, 1):
                    ink.append(0 if (value >> 4) & bit else 255)
                    mask.append(255 if value & bit else 0)
            image = Image.frombytes("L", (32, 32), bytes(ink)).convert("RGBA")
            image.putalpha(Image.frombytes("L", (32, 32), bytes(mask)))
            rebuilt = bytes(sum((8 >> bit) for bit in range(4) if not ink[n * 4 + bit]) << 4 |
                            sum((8 >> bit) for bit in range(4) if mask[n * 4 + bit])
                            for n in range(256))
            assert rebuilt == chunk
            image = image.resize((64, 32), Image.Resampling.NEAREST)
            frames.append(image)
            save_image(image, f"{number * 256:06X}", frame=number,
                       offset=number * 256, original_size=256, bpp=1, mask_bpp=1)
        atlas = Image.new("RGBA", (64, 512))
        for number, frame in enumerate(frames):
            atlas.paste(frame, (0, number * 32))
        save_image(atlas, stem, bpp=1)
        for label, sequence in [("round1", (0, 3, 4)), ("round2", (1, 3, 4)),
                                ("round3", (2, 3, 4)), ("retry", (5, 6, 7)),
                                ("after-round", (12, 13, 14))]:
            image = Image.new("RGBA", (64, 96))
            for row, number in enumerate(sequence):
                image.paste(frames[number], (0, row * 32))
            save_image(image, label, glyph_sequence=sequence, bpp=1)
            display = image.resize((64, 192), Image.Resampling.NEAREST)
            save_image(display, label + ".display", glyph_sequence=sequence, preview_scale=[1, 2], bpp=1)
            black = Image.new("RGBA", display.size, "black")
            black.alpha_composite(display)
            save_image(black.convert("RGB"), label + ".display.black", glyph_sequence=sequence, preview_scale=[1, 2], bpp=1)
        sheet(frames, [f"{i:02d} / {i * 256:04X}" for i in range(16)]).save(folder / (stem + ".sheet.jpn.png"))
    elif name == "DGFONT.BIN":
        assert len(data) == 4096
        image = Image.new("L", (128, 256))
        for glyph in range(256):
            for row in range(16):
                bits = data[glyph * 16 + row]
                for bit in range(8):
                    image.putpixel(((glyph % 16) * 8 + bit, (glyph // 16) * 16 + row),
                                   255 if bits & (128 >> bit) else 0)
        metadata["format"] = "8x16-monochrome-glyph-sheet"
        save_image(image, stem)
    else:
        raise ValueError(f"Unsupported image resource: {name}")
    write_json(folder / (stem + ".meta.json"), metadata)
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path(r"C:\work_han\workspace11"))
    args = parser.parse_args()
    root = args.workspace.resolve()
    source = root / "jpn-pc98-alt1"
    exe = (source / "DGP.EXE").read_bytes()
    destination = root / "image-pc98"
    report = dict(plus=[], comparisons=[], unhandled=[])
    suffixes = (".PX", ".PXL", ".SP2", ".SPZ", ".SZ2", ".SZP")
    sources = [p for p in sorted(source.iterdir())
               if p.suffix in suffixes or p.name == "DGLOGO1.BIN"]
    for p in sources:
        meta = decode_resource(p, destination, destination / "png/alpha-plus", exe)
        report["plus"].append(dict(name=p.name, images=len(meta["images"]),
                                   sha256=meta["source_sha256"]))
        print("Plus", p.name, len(meta["images"]), flush=True)
        for version, existing in [("gaiden", root.parent / "workspace1/jpn-pc98"),
                                  ("alpha", root.parent / "workspace2/jpn-pc98")]:
            previous = existing / p.name
            if not previous.exists():
                continue
            other = decode_resource(previous, destination / ("compare-" + version),
                                    destination / "png" / ("compare-" + version), exe)
            report["comparisons"].append(dict(name=p.name, version=version,
                bytes_identical=previous.read_bytes() == p.read_bytes(),
                images=len(other["images"]), sha256=other["source_sha256"]))
    report["unhandled"] = [p.name for p in source.iterdir() if p not in sources]
    write_json(destination / "alpha_plus_decode_report.json", report)
    print("Plus frames:", sum(x["images"] for x in report["plus"]))
    print("Comparison frames:", sum(x["images"] for x in report["comparisons"]))


if __name__ == "__main__":
    main()
