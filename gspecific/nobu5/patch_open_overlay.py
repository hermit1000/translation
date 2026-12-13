"""Replace the 24 prerecorded monochrome opening title frames and their table."""

import argparse
import hashlib
import json
import shutil
import struct
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

from gspecific.nobu5.common import DEFAULT_WORKSPACE, save_json

TABLE = 0x1568E
START = 0x43C00
END = 0x7FC00
GROUPS = ((8, 0xA600), (4, 0xC000), (4, 0xCC00), (4, 0xD600), (4, 0xB800))


def encode_frame(mask):
    words = struct.unpack("<16000H", np.packbits(mask, axis=1, bitorder="big").tobytes())
    output = bytearray()
    position = 0
    while position < len(words):
        value = words[position]
        position += 1
        output += struct.pack("<H", value)
        if value in (0, 0xFFFF):
            count = 1
            while position < len(words) and words[position] == value:
                count += 1
                position += 1
            output += struct.pack("<H", count - 1)
    return bytes(output)


def decode_frame(data):
    words = []
    position = 0
    while len(words) < 16000:
        value = struct.unpack_from("<H", data, position)[0]
        position += 2
        count = 1
        if value in (0, 0xFFFF):
            count = struct.unpack_from("<H", data, position)[0] + 1
            position += 2
        words.extend([value] * count)
    # The actual routine stops after exactly 16000 words; source final runs
    # sometimes include one additional repeated word.
    return struct.pack("<16000H", *words[:16000]), position


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    w = args.workspace.resolve()
    folder = w / "binary_inputs-pc98/OPEN.DAT"
    source_exe = (w / "jpn-pc98/OPEN.EXE").read_bytes()
    assert struct.unpack_from("<5H", source_exe, TABLE) == tuple(size for _, size in GROUPS)
    indexed = Image.open(folder / "title_joined.indexed.kor.png")
    assert indexed.mode == "P" and indexed.size == (640, 216)
    mask = (np.array(indexed) & 8) != 0
    base = Image.fromarray(mask.astype(np.uint8) * 255)
    frames = []
    packed = []
    raw_frames = []
    for i in range(24):
        remaining = 23 - i
        scale = 1 + remaining / 32
        enlarged = base.resize((640 + 20 * remaining, round(216 * scale)), Image.Resampling.NEAREST)
        y = 384 - 16 * i if i < 7 else 80 + 12 * remaining
        frame = Image.new("L", (640, 400))
        frame.paste(enlarged, (-10 * remaining, y))
        binary = np.array(frame) > 0
        data = encode_frame(binary)
        raw = np.packbits(binary, axis=1, bitorder="big").tobytes()
        assert decode_frame(data) == (raw, len(data))
        frames.append(frame)
        packed.append(data)
        raw_frames.append(raw)
    counts = [count for count, _ in GROUPS]
    sizes = [size for _, size in GROUPS]
    required = []
    index = 0
    for count in counts:
        required.append(sum((len(data) + 511) // 512 * 512 for data in packed[index : index + count]))
        index += count
    # Transfer spare sectors from a following buffer, keeping total size and
    # the final title's start fixed. All allocated RAM buffers are >= 0xF400.
    for i in range(4):
        excess = max(0, required[i] - sizes[i])
        if excess:
            sizes[i] += excess
            sizes[i + 1] -= excess
    assert all(need <= size <= 0xF400 for need, size in zip(required, sizes))
    assert sum(sizes) == END - START
    table = bytearray(struct.pack("<5H", *sizes))
    block = bytearray()
    index = 0
    records = []
    for count, size in zip(counts, sizes):
        group = bytearray()
        for _ in range(count):
            assert len(group) % 512 == 0 and len(group) // 512 < 128
            table += struct.pack("<H", len(group) // 512)
            data = packed[index]
            records.append(dict(frame=index, offset=f"{START + len(block) + len(group):06X}", compressed=len(data)))
            group += data
            group += bytes((-len(group)) % 512)
            index += 1
        group += bytes(size - len(group))
        block += group
    assert len(table) == 58 and len(block) == END - START
    # Decode all frames from their relocated slots, not just standalone streams.
    for record, expected in zip(records, raw_frames):
        offset = int(record["offset"], 16) - START
        assert decode_frame(block[offset:])[0] == expected
    # Final blue frame is exactly the approved final title's intensity plane.
    final = np.array(frames[-1]) > 0
    assert np.array_equal(final[80:296], mask)
    frames[-1].save(folder / "title_overlay.final.kor.png")
    frames[0].save(folder / "title_overlay.first.kor.png")
    frames[0].save(
        folder / "title_overlay.animation.kor.gif", save_all=True, append_images=frames[1:], duration=90, loop=0
    )
    (folder / "043c00.overlay.kor.bin").write_bytes(block)
    report = dict(
        frames=records,
        group_lengths=sizes,
        required_lengths=required,
        table_offset=f"{TABLE:05X}",
        table_length=len(table),
        mask_sha256=hashlib.sha256(mask.tobytes()).hexdigest(),
        timing="Original frame selection and timing code retained",
        geometry="Reconstructed centered zoom and vertical progression; nearest-neighbor mask scaling",
        round_trip_frames=24,
        applied=args.apply,
    )
    if args.apply:
        paths = [
            w / "kor-pc98/OPEN.DAT",
            w / "kor-pc98/OPEN.EXE",
            w / "script-pc98/OPEN.DAT_kor.json",
            w / "script-pc98/OPEN.EXE_jpn.json",
            w / "script-pc98/OPEN.EXE_kor.json",
        ]
        backup = w / "backup" / ("open_overlay_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
        backup.mkdir(parents=True)
        for p in paths:
            if p.exists():
                shutil.copy2(p, backup / p.name)
        dat_path, exe_path = paths[:2]
        old_dat = dat_path.read_bytes()
        dat = bytearray(old_dat)
        dat[START:END] = block
        assert dat[:START] == old_dat[:START] and dat[END:] == old_dat[END:]
        old_exe = exe_path.read_bytes()
        exe = bytearray(old_exe)
        exe[TABLE : TABLE + 58] = table
        assert len(exe) == len(old_exe) and len(dat) == len(old_dat)
        docs = {p: json.loads(p.read_text("utf-8-sig")) for p in paths[2:]}
        docs[paths[2]].setdefault("binary_input", {})[f"{START:05X}={END - 1:05X}"] = "OPEN.DAT/043c00.overlay.kor.bin"
        key = f"{TABLE:05X}={TABLE + 57:05X}"
        docs[paths[3]][key] = (
            "0x:"
            + source_exe[TABLE : TABLE + 58].hex().upper()
            + "# Original opening mask lengths and frame sector offsets"
        )
        docs[paths[4]][key] = "0x:" + table.hex().upper() + "# Korean opening mask lengths and frame sector offsets"
        for p, doc in docs.items():
            save_json(p, doc)
        dat_path.write_bytes(dat)
        exe_path.write_bytes(exe)
        report["backup"] = str(backup)
    save_json(folder / "overlay_encoding_report.json", report)
    encoding_report = folder / "encoding_report.json"
    if args.apply and encoding_report.exists():
        main_report = json.loads(encoding_report.read_text("utf-8"))
        main_report["initial_overlay"] = "24 separate animation frames replaced; see overlay_encoding_report.json"
        save_json(encoding_report, main_report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
