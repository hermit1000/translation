"""Encode binary_inputs-pc98 Korean PNGs and copy verified PX outputs."""

import argparse
import hashlib
from pathlib import Path

from PIL import Image

from module.pc98_image.formats.agumix_px import decode_px, encode_px
from gspecific.duellist.prepare_scripts import DEFAULT_WORKSPACE, write_json


def encode_png(path, source):
    data = source.read_bytes()
    width, height, palette, _, _ = decode_px(data)
    image = Image.open(path)
    if image.size != (width, height):
        raise ValueError(f"Image dimensions differ: {path.name}")
    if image.mode == "P" and image.getpalette()[:48] == [v for rgb in palette for v in rgb]:
        indices = image.tobytes()
    else:
        # RGB input is accepted only with exact original palette colors.
        lookup = {rgb: i for i, rgb in reversed(list(enumerate(palette)))}
        rgb = image.convert("RGB")
        if image.mode in ("RGBA", "LA") and image.getchannel("A").getextrema() != (255, 255):
            raise ValueError(f"Transparent PNG is not supported: {path.name}")
        try:
            indices = bytes(lookup[pixel] for pixel in rgb.getdata())
        except KeyError as error:
            raise ValueError(f"PNG color outside the original palette: {path.name}: {error}") from error
    encoded = encode_px(data, indices)
    if len(encoded) > 0xB632 - 0x1F2:
        raise ValueError(f"PX exceeds the game's image buffer: {path.name}")
    actual_width, actual_height, actual_palette, actual_indices, _ = decode_px(encoded)
    if (actual_width, actual_height, actual_palette, actual_indices) != (width, height, palette, indices):
        raise ValueError(f"PX round-trip differs: {path.name}")
    if encoded[:52] != data[:52]:
        raise ValueError(f"PX source header changed: {path.name}")
    return encoded, indices, palette


def write_workspace(workspace, *, check_only=False, sync_runtime=True):
    inputs = workspace / "binary_inputs-pc98"
    paths = sorted(inputs.rglob("*.kor.png"))
    if not paths:
        raise ValueError("No *.kor.png inputs found")
    runtime = workspace / "kor-pc98-dosbox-x"
    if sync_runtime and not check_only and not runtime.is_dir():
        raise ValueError("Missing runtime directory; run build_hdd first")
    pending = []
    for path in paths:
        relative = path.relative_to(inputs)
        resource = relative.with_name(path.name.removesuffix(".kor.png") + ".PX")
        source = workspace / "jpn-pc98" / resource
        if not source.is_file():
            raise ValueError(f"Missing source PX: {source}")
        encoded, indices, palette = encode_png(path, source)
        record = dict(source=resource.as_posix(), png=relative.as_posix(),
                      original_size=source.stat().st_size, encoded_size=len(encoded),
                      source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                      png_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                      output_sha256=hashlib.sha256(encoded).hexdigest(),
                      pixel_roundtrip=True, palette_preserved=True,
                      written=False, runtime_copied=False)
        pending.append((resource, encoded, indices, palette, record))
    # Validate every image before replacing any game resource.
    for resource, encoded, indices, palette, record in pending:
        if check_only:
            continue
        for root in [workspace / "kor-pc98"] + ([runtime] if sync_runtime else []):
            target = root / resource
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(encoded)
            if target.read_bytes() != encoded:
                raise ValueError(f"Saved PX verification failed: {target}")
        record.update(written=True, runtime_copied=sync_runtime)
        # Native output is also kept beside its editable PNG input.
        native = inputs / resource.with_name(resource.stem + ".kor.PX")
        native.write_bytes(encoded)
        artifacts = workspace / "image-pc98" / resource
        artifacts.mkdir(parents=True, exist_ok=True)
        source_data = (workspace / "jpn-pc98" / resource).read_bytes()
        width, height, _, original_indices, _ = decode_px(source_data)
        for language, data, pixels in (("jpn", source_data, original_indices),
                                       ("kor", encoded, indices)):
            (artifacts / f"{resource.stem}.{language}.PX").write_bytes(data)
            (artifacts / f"{resource.stem}.idx.{language}.bin").write_bytes(pixels)
            png = Image.frombytes("P", (width, height), pixels)
            png.putpalette([value for rgb in palette for value in rgb])
            png.save(artifacts / f"{resource.stem}.{language}.png")
        write_json(artifacts / f"{resource.stem}.meta.json", dict(
            source=resource.as_posix(), offset="0x000000", original_size=len(source_data),
            encoded_size=len(encoded), stored_size=len(encoded), padding_byte=None,
            compression="agumix-px-mtf-pixel-copy", width=width, height=height,
            bpp=4, planes=None, plane_order=None, planar_layout=None,
            bit_order="msb-first", palette_order="RGB", palette_rgb=palette,
            source_sha256=record["source_sha256"],
        ))
    for resource, _, _, _, record in pending:
        source = workspace / "jpn-pc98" / resource
        if hashlib.sha256(source.read_bytes()).hexdigest() != record["source_sha256"]:
            raise ValueError(f"Original PX changed: {source}")
    report = dict(check_only=check_only, files=[item[-1] for item in pending])
    write_json(workspace / "reverse/duellist/image_write_validation.json", report)
    print(f"Validated {len(pending)} images; wrote {0 if check_only else len(pending)}; "
          f"runtime copies {len(pending) if sync_runtime and not check_only else 0}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--sync-runtime", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()
    write_workspace(args.workspace.resolve(), check_only=args.check_only, sync_runtime=args.sync_runtime)


if __name__ == "__main__":
    main()
