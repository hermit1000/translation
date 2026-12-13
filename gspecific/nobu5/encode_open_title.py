"""Encode the approved 640x216 opening title without rebuilding other files."""

import argparse
import hashlib
import json
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

from gspecific.nobu5.common import DEFAULT_WORKSPACE, save_json
from gspecific.nobu5pk import decode_graphics as dec
from gspecific.nobu5pk.encode_graphics import choose_sopen_patterns, encode_sopen_stream, sopen_literal_bytes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--input", type=Path, help="Approved opaque 640x216 joined PNG")
    args = parser.parse_args()
    w = args.workspace.resolve()
    out = w / "binary_inputs-pc98/OPEN.DAT"
    approved = args.input.resolve() if args.input else out / "title_joined.final.kor.png"
    image = Image.open(approved).convert("RGBA")
    if image.size != (640, 216) or image.getextrema()[3] != (255, 255):
        raise ValueError("Expected opaque 640x216 approved title")
    source = (w / "jpn-pc98/OPEN.DAT").read_bytes()
    meta = json.loads((w / "image-pc98/OPEN.DAT/07fc00.meta.json").read_text("utf-8"))
    palette = np.array([tuple(bytes.fromhex(s[1:])) for s in meta["palette"]], dtype=np.int32)
    rgb = np.array(image.convert("RGB"), dtype=np.int32)
    choices = np.array([0, 1, 2, 3, 4, 9, 10, 11, 12, 13, 14])
    distances = ((rgb[:, :, None, :] - palette[choices]) ** 2).sum(axis=3)
    indices = choices[distances.argmin(axis=2)].astype(np.uint8)
    original = np.concatenate(
        [
            np.frombuffer(dec.decode_sopen_image(source, start)[3], dtype=np.uint8).reshape(108, 640)
            for start in (0x7FC00, 0x87000)
        ]
    )
    identical = (rgb == palette[original]).all(axis=2)
    indices[identical] = original[identical]
    background = dec.decode_end_image(source, 0x6600)[3] + dec.decode_end_image(source, 0xF400)[3]
    background_indices = np.frombuffer(background, dtype=np.uint8).reshape(400, 640)
    # The temporary palette maps 4..7 to fire colors 0..3. The final palette
    # makes all four entries the same navy. Preserve the underlying fire bits
    # inside navy faces, as the original Japanese title does, rather than
    # flattening those pixels to index 4 (which briefly becomes solid black).
    navy = (indices >= 4) & (indices <= 7)
    before_rgb = palette[indices].copy()
    indices[navy] = 4 | (background_indices[40:256][navy] & 3)
    assert np.array_equal(palette[indices], before_rgb)
    preview = Image.fromarray(palette[indices].astype(np.uint8))
    preview.save(out / "title_joined.encoded.preview.png")
    native = Image.fromarray(indices, "P")
    native.putpalette(palette.astype(np.uint8).ravel().tolist() + [0] * (768 - 48))
    native.save(out / "title_joined.indexed.kor.png")
    screen = background_indices.copy()
    screen[40:256] = indices
    _, height, _, cavalry, alpha, _ = dec.decode_sopen_image(source, 0x8C000)
    cavalry = np.frombuffer(cavalry, dtype=np.uint8).reshape(height, 640)
    visible = np.frombuffer(alpha, dtype=np.uint8).reshape(height, 640) > 0
    screen[256 : 256 + height][visible] = cavalry[visible]
    Image.fromarray(palette[screen].astype(np.uint8)).save(out / "title_screen.final.preview.png")
    replacement = bytearray(source)
    entries = {}
    records = []
    for start, end, row in ((0x7FC00, 0x87000, 0), (0x87000, 0x8C000, 108)):
        pixels = indices[row : row + 108]
        groups = np.zeros((108, 160), dtype=np.uint16)
        for bit in range(4):
            for plane in range(4):
                groups |= (((pixels[:, bit::4] >> plane) & 1).astype(np.uint16) * (8 >> bit)) << (plane * 4)
        groups = groups.ravel().tolist()
        counts = Counter(groups)
        weighted = sorted(
            (p for p in counts if p), key=lambda p: (-counts[p] * (len(sopen_literal_bytes(p, 1, ())) - 1), p)
        )[:8]
        weighted = tuple(weighted + [0] * (8 - len(weighted)))
        original_patterns = tuple(int.from_bytes(source[i : i + 2], "little") for i in range(start + 4, start + 20, 2))
        candidates = (choose_sopen_patterns(groups), weighted, original_patterns)
        stream, patterns = min(
            ((encode_sopen_stream(groups, 640, 108, p), p) for p in candidates), key=lambda pair: len(pair[0])
        )
        encoded = (
            (640).to_bytes(2, "little")
            + (108).to_bytes(2, "little")
            + b"".join(p.to_bytes(2, "little") for p in patterns)
            + stream
        )
        if len(encoded) > end - start:
            raise ValueError(f"Compressed title exceeds slot at {start:06X}: {len(encoded)} > {end - start}")
        width, height, planar, decoded, alpha, consumed = dec.decode_sopen_image(encoded, 0)
        assert (width, height) == (640, 108) and consumed == len(encoded)
        assert decoded == pixels.tobytes() and all(v == 255 for v in alpha)
        # Keep unused bytes of the original slot rather than moving subsequent data.
        block = encoded + source[start + len(encoded) : end]
        filename = f"{start:06x}.kor.bin"
        (out / filename).write_bytes(block)
        entries[f"{start:05X}={end - 1:05X}"] = f"OPEN.DAT/{filename}"
        replacement[start:end] = block
        records.append(dict(offset=f"{start:06X}", compressed=len(encoded), capacity=end - start, round_trip=True))
    assert len(replacement) == len(source)
    assert replacement[:0x7FC00] == source[:0x7FC00] and replacement[0x8C000:] == source[0x8C000:]
    for start, row in ((0x7FC00, 0), (0x87000, 108)):
        assert dec.decode_sopen_image(replacement, start)[3] == indices[row : row + 108].tobytes()
    overlay_status = "Separate animation source not yet verified"
    overlay_report = out / "overlay_encoding_report.json"
    if overlay_report.exists():
        previous = json.loads(overlay_report.read_text("utf-8"))
        if previous.get("mask_sha256") == hashlib.sha256(((indices & 8) != 0).tobytes()).hexdigest():
            overlay_status = "Existing 24-frame overlay matches this intensity mask; no regeneration needed"
    report = dict(
        input=str(approved),
        input_sha256=hashlib.sha256(approved.read_bytes()).hexdigest(),
        records=records,
        output_size=len(replacement),
        palette="original; no EXE palette patch",
        changed_rgb_pixels=int(np.any(palette[indices] != rgb, axis=2).sum()),
        unchanged_input_pixels=int(identical.sum()),
        navy_background_bits_preserved=int(navy.sum()),
        initial_overlay=overlay_status,
        applied=args.apply,
    )
    if args.apply:
        backup = w / "backup" / ("encode_open_title_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
        backup.mkdir(parents=True)
        targets = [w / "kor-pc98/OPEN.DAT", w / "script-pc98/OPEN.DAT_jpn.json", w / "script-pc98/OPEN.DAT_kor.json"]
        for target in targets:
            if target.exists():
                shutil.copy2(target, backup / target.name)
        # Preserve any existing language entries and binary replacements.
        documents = {}
        for lang in ("jpn", "kor"):
            path = w / f"script-pc98/OPEN.DAT_{lang}.json"
            documents[lang] = json.loads(path.read_text("utf-8-sig")) if path.exists() else {}
        documents["kor"].setdefault("binary_input", {}).update(entries)
        for lang, doc in documents.items():
            save_json(w / f"script-pc98/OPEN.DAT_{lang}.json", doc)
        target = w / "kor-pc98/OPEN.DAT"
        if target.exists():
            current = target.read_bytes()
            if len(current) != len(source):
                raise ValueError("Existing OPEN.DAT has unexpected size")
            merged = bytearray(current)
            merged[0x7FC00:0x8C000] = replacement[0x7FC00:0x8C000]
        else:
            merged = replacement
        target.write_bytes(merged)
        assert target.read_bytes()[0x7FC00:0x8C000] == replacement[0x7FC00:0x8C000]
        report["backup"] = str(backup)
    save_json(out / "encoding_report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
