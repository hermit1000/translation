"""Extract verified general dialogue and title graphics from GENM*.NSX."""

import argparse
import json
import struct
from pathlib import Path

from PIL import Image

from module.compress.lzss_briganty import LZSS_Briganty


DEFAULT_WORKSPACE = Path(r"C:\work_han\workspace4")
TEXT_NAMES = {f"SERIFU{i}{j}.DAT" for i in range(1, 6) for j in (1, 2)}
TEXT_NAMES |= {f"HENSIN{i}.DAT" for i in range(1, 5)}
TEXT_NAMES |= {f"PROFILE{i}.DAT" for i in range(1, 6)}
TEXT_NAMES |= {f"HCG{i}_{j}.DAT" for i in range(1, 6) for j in (1, 2)}
EXE_TEXT_RANGES = ((0x1C2B0, 0x1D426), (0x1DD7A, 0x1EB39),
                   (0x1F103, 0x1F104), (0x1F6B0, 0x1F998),
                   (0x1FBF6, 0x1FF70))
EXE_EXTRA_TEXT_OFFSETS = {
    0x1EDFF,
    0x1f6b0, 0x1f6d6, 0x1f6ec, 0x1f70b, 0x1f720, 0x1f735, 0x1f758, 0x1f76d, 0x1f782, 0x1f797, 0x1f7ba, 0x1f7d4, 0x1f7e8, 0x1f808, 0x1f831, 0x1f86b, 0x1f883, 0x1f8c5, 0x1f8ea, 0x1f8f5, 0x1f90b, 0x1f975, 0x1f998, 0x1f9b5, 0x1f9be, 0x1f9f1, 0x1fa0b, 0x1fa46, 0x1faaf, 0x1fb01, 0x1fb50, 0x1fb7b, 0x1fbbb,
    0x1EF0E, 0x1EF79, 0x1F1F5, 0x1F25D, 0x1F2C1, 0x1F345, 0x1F4E7, 0x1F549,
    0x1E023,
    0x1E763, 0x1E780,
    0x1c298, 0x1c2b0, 0x1c2c3, 0x1c2d6, 0x1c325, 0x1c32c, 0x1c333, 0x1c33a, 0x1c341, 0x1c348, 0x1c34f, 0x1c356, 0x1c35e, 0x1c375, 0x1c38c, 0x1c3a3, 0x1c3ba, 0x1c3d1, 0x1c3e8, 0x1c3ff, 0x1c416, 0x1c42d, 0x1c444, 0x1c45b, 0x1c472, 0x1c489, 0x1c4a0, 0x1c4b7, 0x1c4ce, 0x1c4e5, 0x1c4fc, 0x1c513, 0x1c52a, 0x1c541, 0x1c558, 0x1c56f, 0x1c586, 0x1c59d, 0x1c5b4, 0x1c5cb, 0x1c5e2, 0x1c5f9, 0x1c610, 0x1c627, 0x1c63e, 0x1c655, 0x1c66c, 0x1c683, 0x1c69a, 0x1c6b1, 0x1c6c8, 0x1c6df, 0x1c6f6, 0x1c70d, 0x1c724, 0x1c73b, 0x1c752, 0x1c769, 0x1c780, 0x1c797, 0x1d426, 0x1d448, 0x1d46a, 0x1d48c, 0x1d4ae, 0x1dd7a, 0x1ddbd, 0x1de28, 0x1de51, 0x1de7a, 0x1dea3, 0x1dee5, 0x1def4, 0x1df03, 0x1df11, 0x1df1b, 0x1df2c, 0x1df3d, 0x1df4e, 0x1df5f, 0x1dfc9, 0x1dfd2, 0x1dfdb, 0x1dfe4, 0x1dfed, 0x1dff6, 0x1dfff, 0x1e008, 0x1e011, 0x1e01a, 0x1e02c, 0x1e035, 0x1e053, 0x1e06c, 0x1e087, 0x1e093, 0x1e0b6, 0x1e0c4, 0x1e0d0, 0x1e0eb, 0x1e0fe, 0x1e1b0, 0x1e28d, 0x1e29a, 0x1e2a5, 0x1e2b0, 0x1e2bb, 0x1e3fc, 0x1e419, 0x1e444, 0x1e46e, 0x1e490, 0x1e4b9, 0x1e4e2, 0x1e511, 0x1e539, 0x1e58d, 0x1e5cf, 0x1e604, 0x1e6da, 0x1e6ef, 0x1e703, 0x1e717, 0x1e726, 0x1e73a, 0x1e74e, 0x1e76f, 0x1e78c, 0x1e988, 0x1e9bd, 0x1e9e6, 0x1ea2e, 0x1ea57, 0x1eb39, 0x1eb8b, 0x1ebd5, 0x1ec10, 0x1ec74, 0x1eca9, 0x1ed0d, 0x1ed61, 0x1eda0, 0x1ee13, 0x1ee57, 0x1ef50, 0x1efd5, 0x1f103, 0x1f39f, 0x1f40d, 0x1f44e, 0x1f477, 0x1f5b1, 0x1f6b0, 0x1f70b, 0x1f758, 0x1f76d, 0x1f782, 0x1f797, 0x1f831, 0x1f883, 0x1f998, 0x1f9f1, 0x1fa0b, 0x1fa46, 0x1fb01, 0x1fbf6, 0x1fc03, 0x1fc18, 0x1fc2b, 0x1fe34, 0x1fe55, 0x1fe6e, 0x1fe8b, 0x1fe9e, 0x1febd, 0x1feca, 0x1fedd, 0x1fef7, 0x1ff06, 0x1ff27, 0x1ff5d, 0x1ff81,
    0x1EB39, 0x1EBD5, 0x1EC10, 0x1ECA9, 0x1ED0D, 0x1ED61, 0x1EF50,
    0x1d448, 0x1d46a, 0x1d48c, 0x1d4ae, 0x1dee5, 0x1df11, 0x1df1b, 0x1df2c, 0x1df3d, 0x1df4e, 0x1dfd2, 0x1dfdb, 0x1dff6, 0x1dfff, 0x1e008, 0x1e02c,
    0x1D426, 0x1EB8B, 0x1EC74, 0x1EDA0, 0x1EE13, 0x1EE57,
    0x1EFD5, 0x1F40D, 0x1F44E, 0x1F477, 0x1F5B1, 0x1F9F1, 0x1FA0B,
}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\r\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def members(path):
    data = path.read_bytes()
    if data[:4] != b"NSX\0":
        raise ValueError(f"Invalid NSX: {path}")
    count, table = struct.unpack_from("<HI", data, 4)
    if table + count * 26 != len(data):
        raise ValueError(f"Invalid directory: {path}")
    result = {}
    next_offset = 10
    for index in range(count):
        record = data[table + index * 26:table + (index + 1) * 26]
        size, offset = struct.unpack_from("<I", record, 5)[0], struct.unpack_from("<I", record, 22)[0]
        name = record[9:22].split(b"\0")[0].decode("ascii").replace(" ", "")
        if offset != next_offset or name in result:
            raise ValueError(f"Invalid member order: {path}:{name}")
        result[name] = (offset, data[offset:offset + size])
        next_offset += size
    if next_offset != table:
        raise ValueError(f"Invalid data region: {path}")
    return result


def extract_text(workspace, archive_name, entries):
    destination = workspace / "script-pc98"
    for name in sorted(TEXT_NAMES & entries.keys()):
        offset, data = entries[name]
        if not data.endswith(b"\0") or b"\0" in data[:-1]:
            raise ValueError(f"Invalid text terminator: {name}")
        original = data[:-1].decode("cp932")
        if original.encode("cp932") + b"\0" != data:
            raise ValueError(f"Text round-trip failed: {name}")
        document = {"format": "genmu-nsx-lang-v1", "archive": archive_name,
                    "member": name, "offset": offset, "size": len(data),
                    "encoding": "cp932", "entries": [
                        {"id": "text", "original": original, "translation": ""}]}
        output = destination / f"{archive_name}__{name}_lang.json"
        if output.exists():
            old = json.loads(output.read_text(encoding="utf-8"))
            if {k: v for k, v in old.items() if k != "entries"} != {
                k: v for k, v in document.items() if k != "entries"
            } or old["entries"][0].get("source_original", old["entries"][0]["original"]) != original:
                raise ValueError(f"Existing source changed: {output}")
        else:
            write_json(output, document)


def extract_image(workspace, archive_name, entries, stem):
    offset, packed = entries[f"{stem}.E16"]
    palette_entry = entries.get(f"{stem}.RGB")
    palette_offset, rgb = palette_entry if palette_entry else (None, bytes(
        channel for gray in range(16) for channel in (gray, gray, gray)))
    decoded = LZSS_Briganty().decompress(packed)
    width, height = struct.unpack_from("<HH", decoded)
    planar_size = width * height // 2
    if width <= 0 or width % 8 or height <= 0 or len(decoded) < 4 + planar_size:
        raise ValueError(f"Unexpected E16 layout: {stem}")
    planar = decoded[4:4 + planar_size]
    trailing = decoded[4 + planar_size:]
    if len(rgb) != 48 or max(rgb) > 15:
        raise ValueError(f"Unexpected palette: {stem}")
    stride = width // 8
    indices = bytearray(width * height)
    for y in range(height):
        for x in range(width):
            indices[y * width + x] = sum(
                ((planar[(y * 4 + plane) * stride + x // 8] >> (7 - x % 8)) & 1) << plane
                for plane in range(4))
    output = workspace / "image-pc98" / archive_name / stem
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{stem}.cmp.jpn.bin").write_bytes(packed)
    (output / f"{stem}.pln.jpn.bin").write_bytes(planar)
    if trailing:
        (output / f"{stem}.extra.jpn.bin").write_bytes(trailing)
    (output / f"{stem}.idx.jpn.bin").write_bytes(indices)
    image = Image.frombytes("P", (width, height), bytes(indices))
    image.putpalette([channel * 17 for channel in rgb] + [0] * (768 - len(rgb)))
    image.save(output / f"{stem}.jpn.png")
    png_dir = workspace / "image-pc98" / "png"
    png_dir.mkdir(parents=True, exist_ok=True)
    image.save(png_dir / f"{archive_name}__{stem}.jpn.png")
    write_json(output / f"{stem}.meta.json", {
        "archive": archive_name, "member": f"{stem}.E16", "offset": offset,
        "palette_member": f"{stem}.RGB" if palette_entry else None,
        "palette_offset": palette_offset,
        "palette_note": "grayscale preview; runtime palette unknown" if not palette_entry else None,
        "width": width, "height": height, "bpp": 4,
        "layout": "row-plane-byte, MSB first", "compression": "4KiB LZSS",
        "trailing_bytes": len(trailing),
        "trailing_note": "unparsed data after the preview image" if trailing else None})


def extract_exe_text(workspace):
    data = (workspace / "jpn-pc98" / "GENM.EXE").read_bytes()
    entries = []
    for start in range(len(data)):
        if start and data[start - 1] != 0:
            continue
        if start not in EXE_EXTRA_TEXT_OFFSETS and not any(
            lo <= start < hi for lo, hi in EXE_TEXT_RANGES
        ):
            continue
        end = data.find(b"\0", start, min(len(data), start + 180))
        if end - start < 4 or end < 0:
            continue
        raw = data[start:end]
        try:
            value = raw.decode("cp932")
        except UnicodeDecodeError:
            continue
        if start not in EXE_EXTRA_TEXT_OFFSETS and sum("\u3040" <= char <= "\u30ff" for char in value) < 2:
            continue
        if not all(char.isprintable() or char in "\r\n\t\x07\x1b\u3000" for char in value):
            continue
        if value.encode("cp932") != raw:
            raise ValueError(f"Non-reversible EXE text at {start:06X}")
        entries.append({"id": f"{start:06X}", "offset": start,
                        "size": len(raw) + 1, "original": value, "translation": ""})
    output = workspace / "script-pc98" / "GENM.EXE_lang.json"
    document = {"format": "genmu-exe-lang-v1", "source": "GENM.EXE",
                "encoding": "cp932", "entries": entries}
    if output.exists():
        old = json.loads(output.read_text(encoding="utf-8"))
        existing = {entry["id"]: entry for entry in old["entries"]}
        if old.get("format") != document["format"] or old.get("source") != document["source"]:
            raise ValueError(f"Existing EXE format changed: {output}")
        for entry in entries:
            previous = existing.get(entry["id"])
            if previous:
                if previous["original"] != entry["original"] or previous["size"] != entry["size"]:
                    raise ValueError(f"Existing EXE source changed: {output}:{entry['id']}")
                entry["translation"] = previous["translation"]
        if set(existing) - {entry["id"] for entry in entries}:
            raise ValueError(f"Existing EXE entries disappeared: {output}")
        write_json(output, document)
    else:
        write_json(output, document)
    return len(entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    workspace = parser.parse_args().workspace
    image_count = 0
    text_count = 0
    skipped = []
    for archive_name in ("GENM1.NSX", "GENM2.NSX"):
        entries = members(workspace / "jpn-pc98" / archive_name)
        extract_text(workspace, archive_name, entries)
        text_count += len(TEXT_NAMES & entries.keys())
        for name in entries:
            if not name.endswith(".E16"):
                continue
            try:
                extract_image(workspace, archive_name, entries, name[:-4])
                image_count += 1
            except ValueError as error:
                skipped.append(str(error))
    exe_count = extract_exe_text(workspace)
    print(f"Extracted {text_count} dialogue files, {exe_count} EXE strings and "
          f"{image_count} graphics")
    for reason in skipped:
        print(f"Skipped: {reason}")


if __name__ == "__main__":
    main()
