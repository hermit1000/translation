"""Render editable Korean opening title assets; does not write game binaries."""

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from gspecific.nobu5.common import DEFAULT_WORKSPACE
from gspecific.nobu5pk import decode_graphics as codec


def mask(text, font_path, width, height, tracking=0):
    font = ImageFont.truetype(str(font_path), 256)
    try:
        font.set_variation_by_axes([900])
    except OSError:
        pass  # Static subtitle font.
    advances = [font.getlength(c) for c in text]
    bounds = [font.getbbox(c) for c in text]
    top = min(b[1] for b in bounds)
    bottom = max(b[3] for b in bounds)
    canvas = Image.new("L", (int(sum(advances) + tracking * (len(text) - 1)) + 8, bottom - top))
    draw = ImageDraw.Draw(canvas)
    x = 0
    for c, advance in zip(text, advances):
        draw.text((round(x), -top), c, font=font, fill=255)
        x += advance + tracking
    canvas = canvas.crop(canvas.getbbox())
    return canvas.resize((width, height), Image.Resampling.LANCZOS).point(lambda p: 255 if p >= 128 else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--font", type=Path, default=Path("C:/Windows/Fonts/NotoSerifKR-VF.ttf"))
    parser.add_argument(
        "--subtitle-font", type=Path, default=Path("C:/work_han/font_graph/ext/나눔/NanumGothicExtraBold.ttf")
    )
    args = parser.parse_args()
    w = args.workspace
    out = w / "binary_inputs-pc98/OPEN.DAT"
    out.mkdir(parents=True, exist_ok=True)
    target = out / "title_joined.kor.png"
    if target.exists():
        backup = w / "backup" / ("open_title_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
        backup.mkdir(parents=True)
        shutil.copy2(target, backup / target.name)
    source = (w / "jpn-pc98/OPEN.DAT").read_bytes()
    upper = codec.decode_end_image(source, 0x6600)[3]
    lower = codec.decode_end_image(source, 0xF400)[3]
    background = np.frombuffer(upper + lower, dtype=np.uint8).reshape(400, 640).copy()
    original_meta = json.loads((w / "image-pc98/OPEN.DAT/07fc00.meta.json").read_text("utf-8"))
    palette = [tuple(bytes.fromhex(c[1:])) for c in original_meta["palette"]]
    # Keep the original subtitle palette slot and its runtime colors.
    colors = np.array(palette, dtype=np.uint8)
    joined = background[40:256].copy()
    main_mask = Image.new("L", (640, 216))
    main_mask.paste(mask("노부나가의 야망", args.font, 530, 100), (55, 5))
    outer = main_mask.filter(ImageFilter.MaxFilter(9))
    body = np.asarray(main_mask) > 0
    edge = np.asarray(outer) > 0
    core = body
    # Concentric, coplanar trim: no offset sides, extrusion, or cast shadow.
    # Retain the full blue face instead of eroding it into a thin inset.
    joined[edge] = 12
    gold = np.asarray(main_mask.filter(ImageFilter.MaxFilter(7))) > 0
    joined[gold] = 11
    keyline = np.asarray(main_mask.filter(ImageFilter.MaxFilter(3))) > 0
    joined[keyline] = 9
    joined[core] = 4
    subtitle = Image.new("L", (640, 216))
    subtitle.paste(mask("패왕전", args.subtitle_font, 218, 65, tracking=20), (211, 130))
    joined[np.asarray(subtitle) > 0] = 14
    # Copy the original rules, including their native bevel and rounded ends.
    original_title = np.concatenate(
        [
            np.frombuffer(codec.decode_sopen_image(source, offset)[3], dtype=np.uint8).reshape(108, 640)
            for offset in (0x7FC00, 0x87000)
        ]
    )
    for top, bottom in ((114, 128), (199, 213)):
        joined[top:bottom, 48:592] = original_title[top:bottom, 48:592]
    Image.fromarray(colors[joined]).save(target)
    (out / "title_joined.idx.kor.bin").write_bytes(joined.tobytes())
    # The early blue silhouette corresponds to the final image's intensity bit.
    overlay = (joined & 8) != 0
    Image.fromarray(overlay.astype(np.uint8) * 255).save(out / "title_overlay.mask.png")
    (out / "title_overlay.mask.bin").write_bytes(np.packbits(overlay, axis=1, bitorder="big").tobytes())
    for stem, lo, hi in [("07fc00", 0, 108), ("087000", 108, 216)]:
        Image.fromarray(colors[joined[lo:hi]]).save(out / f"{stem}.kor.png")
        (out / f"{stem}.idx.kor.bin").write_bytes(joined[lo:hi].tobytes())
    for filename, selection in [("title_text.layer.png", edge), ("subtitle_text.layer.png", np.asarray(subtitle) > 0)]:
        rgba = np.dstack((colors[joined], selection.astype(np.uint8) * 255))
        Image.fromarray(rgba).save(out / filename)
    final = background.copy()
    final[40:256] = joined
    _, h, _, cavalry, alpha, _ = codec.decode_sopen_image(source, 0x8C000)
    cav = np.frombuffer(cavalry, dtype=np.uint8).reshape(h, 640)
    opaque = np.frombuffer(alpha, dtype=np.uint8).reshape(h, 640) > 0
    final[256 : 256 + h][opaque] = cav[opaque]
    Image.fromarray(colors[final]).save(out / "title_screen.preview.png")
    first = background.copy()
    first[80:296][joined >= 8] = 4
    Image.fromarray(colors[first]).save(out / "title_initial.preview.png")
    metadata = dict(
        font=str(args.font),
        subtitle_font=str(args.subtitle_font),
        weight=900,
        size=[640, 216],
        screen_position=[0, 40],
        split_y=108,
        palette=["#%02X%02X%02X" % c for c in palette],
        required_final_palette_override={},
        overlay_mask="index & 0x08; packed MSB-first, 80 bytes per row",
        title_style="flat navy face, 1px cream inner line, 2px gold band, 1px orange outer line; no extrusion",
        initial_preview_note="Static mask/placement study; animated fire frames are not reproduced.",
        note="Preview/assets only; no EXE/DAT updated. Preserve initial-stage palette animation.",
        title="노부나가의 야망",
        subtitle="패왕전",
    )
    with (out / "title_design.json").open("w", encoding="utf-8", newline="\r\n") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
        f.write("\n")
    assert joined.shape == (216, 640)
    assert set(np.unique(joined)) <= set(range(15))
    untouched = (joined < 8) & ~core
    for top, bottom in ((114, 128), (199, 213)):
        untouched[top:bottom, 48:592] = False
        assert np.array_equal(joined[top:bottom, 48:592], original_title[top:bottom, 48:592])
    assert np.array_equal(joined[untouched], background[40:256][untouched])
    assert np.all(joined[core] == 4)
    print(target)


if __name__ == "__main__":
    main()
