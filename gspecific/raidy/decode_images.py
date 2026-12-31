"""Decode the active PC-98 MOG archives for Raidy HD/CD editions."""

import argparse
from pathlib import Path

from PIL import Image

from module.pc98_image.indexed import IndexedImage
from module.pc98_image.pillow_adapter import to_pillow
from gspecific.raidy.image_codec import decode_mog
from gspecific.raidy.scripts import DEFAULT_WORKSPACE, archive_members, sha256, write_json


PREVIEW_PALETTE = [(0, 0, 0), (0, 0, 170), (170, 0, 0), (170, 0, 170),
                   (0, 170, 0), (0, 170, 170), (170, 170, 0), (170, 170, 170),
                   (85, 85, 85), (85, 85, 255), (255, 85, 85), (255, 85, 255),
                   (85, 255, 85), (85, 255, 255), (255, 255, 85), (255, 255, 255)]
VERIFY_NAMES = {"BASE.MOG", "CMK.MOG", "MAP01F.MOG", "PARTS.MOG", "R_BAK.MOG", "WIN.MOG"}


def save_png(path, result, palette):
    path.parent.mkdir(parents=True, exist_ok=True)
    to_pillow(IndexedImage.create(result["width"], result["height"], result["indices"], palette)).save(path)
    with Image.open(path) as image:
        if image.mode != "P" or image.tobytes() != result["indices"]:
            raise ValueError("PNG pixel round-trip failed")
        expected = [v for color in palette for v in color]
        if image.getpalette()[:48] != expected:
            raise ValueError("PNG palette round-trip failed")


def decode_edition(workspace, edition, cache, verify="sample"):
    suffix = "-cd" if edition == "cd" else ""
    source = workspace / f"jpn-pc98{suffix}"
    output = workspace / f"image-pc98{suffix}"
    archives = [source / "MOG"] if edition == "cd" else sorted(source.glob("MOG[0-9][0-9]"))
    if not archives or not all(p.is_file() for p in archives):
        raise FileNotFoundError("No MOG archives found")
    executable = (source / ("ZVA21.EXE" if edition == "cd" else "ZVA.EXE")).read_bytes()
    records, errors, verified = [], [], set()
    for path in archives:
        data = path.read_bytes()
        original_hash = sha256(data)
        for member in archive_members(data):
            raw = data[member["start"]:member["end"]]
            digest = sha256(raw)
            try:
                if digest not in cache:
                    cache[digest] = decode_mog(raw)
                result = cache[digest]
                loader_checked = False
                if verify == "all" or (verify == "sample" and member["name"] in VERIFY_NAMES):
                    from gspecific.raidy.verify_images import verify_original_loader
                    if digest not in verified:
                        verify_original_loader(executable, raw, result, edition)
                        verified.add(digest)
                    loader_checked = True
                root = output / path.name
                root.mkdir(parents=True, exist_ok=True)
                stem = f"{member['start']:06X}"
                (root / f"{stem}.cmp.jpn.bin").write_bytes(raw)
                (root / f"{stem}.pln.jpn.bin").write_bytes(result["planar"])
                (root / f"{stem}.idx.jpn.bin").write_bytes(result["indices"])
                png = root / "png" / (Path(member["name"]).stem + ".jpn.png")
                save_png(png, result, result["palette"])
                inherited = not any(any(color) for color in result["palette"])
                preview = None
                if inherited:
                    preview = png.with_name(png.name.replace(".jpn.png", ".preview.png"))
                    save_png(preview, result, PREVIEW_PALETTE)
                meta = dict(source=path.relative_to(workspace).as_posix(), edition=edition,
                            member=member["name"], offset=member["start"], original_size=len(raw),
                            source_sha256=original_hash, compressed_sha256=digest,
                            encoded_size=None, stored_size=None, padding_byte=None,
                            compression="raidy-mog-column", width=result["width"], height=result["height"],
                            planes=4, plane_order="BRGI", bit_order="msb-first",
                            planar_layout="column-major-interleaved-planes",
                            planar_offset_formula="((x_byte * height + y) * 4) + plane",
                            vram_origin=result["origin"], palette=result["palette"],
                            palette_source="embedded-BRG444", palette_all_black=inherited,
                            png=png.relative_to(workspace).as_posix(),
                            preview=preview.relative_to(workspace).as_posix() if preview else None,
                            preview_palette="diagnostic-PC98-16color" if preview else None,
                            planar_roundtrip=True, png_roundtrip=True,
                            original_x86_loader_verified=loader_checked,
                            command_counts=result["commands"])
                write_json(root / f"{stem}.meta.json", meta)
                records.append(meta)
            except Exception as error:
                errors.append(dict(source=path.name, member=member["name"],
                                   offset=member["start"], reason=str(error)))
        if sha256(path.read_bytes()) != original_hash:
            raise ValueError("Source archive changed")
        print(f"{edition}: {path.name} processed", flush=True)
    report = dict(edition=edition, decoded=len(records), failed=len(errors), errors=errors,
                  original_loader_verified_unique_images=len(verified),
                  preview_count=sum(r["palette_all_black"] for r in records), images=records)
    write_json(output / "index.json", report)
    write_json(workspace / "reverse" / "raidy" / edition / "image_validation.json", report)
    print(f"{edition}: {len(records)} images, {len(errors)} failures -> {output}", flush=True)
    if errors:
        raise ValueError(f"{len(errors)} images failed; see image_validation.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--edition", choices=("hd", "cd", "both"), default="both")
    parser.add_argument("--verify-loader", choices=("none", "sample", "all"), default="sample",
                        help="Original x86 loader validation requires Unicorn")
    args = parser.parse_args()
    cache = {}
    for edition in (("hd", "cd") if args.edition == "both" else (args.edition,)):
        decode_edition(args.workspace.resolve(), edition, cache, args.verify_loader)


if __name__ == "__main__":
    main()
