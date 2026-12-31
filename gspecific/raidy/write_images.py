"""Encode shared binary_inputs-pc98/*.kor.png into both Raidy editions."""

import argparse
from collections import Counter
import json
from pathlib import Path
import shutil

from PIL import Image

from module.pc98_image.palette import exact_palette_index
from gspecific.raidy.image_codec import decode_mog, encode_mog
from gspecific.raidy.scripts import DEFAULT_WORKSPACE, archive_members, pack_archive, sha256, write_json
from gspecific.raidy.verify_images import verify_original_loader


def image_indices(path, original):
    palette = original["palette"]
    with Image.open(path) as image:
        if image.size != (original["width"], original["height"]):
            raise ValueError(f"Image size differs from original: {path}")
        if image.mode == "P" and "transparency" not in image.info and image.getpalette()[:48] == [v for c in palette for v in c]:
            raw = image.tobytes()
            if any(v > 15 for v in raw):
                raise ValueError(f"PNG index outside 16-color palette: {path}")
            return raw
        pixels = list(image.convert("RGBA").getdata())
    colors = set(color[:3] for color in pixels)
    lookup = {color: exact_palette_index(color, palette) for color in colors}
    frequencies = Counter(original["indices"])
    for color in colors:
        matches = [i for i, entry in enumerate(palette) if entry == color]
        lookup[color] = max(matches, key=lambda i: frequencies[i])
    output = bytearray()
    for index, color in enumerate(pixels):
        if color[3] != 255:
            raise ValueError(f"Transparent pixels are not supported: {path}")
        old = original["indices"][index]
        # Duplicate white palette slots can have sprite-mask significance.
        # Keep the original slot wherever an RGB edit did not change the color.
        output.append(old if palette[old] == color[:3] else lookup[color[:3]])
    return bytes(output)


def write_workspace(workspace, *, editions=("hd", "cd"), check_only=False, sync_runtime=True):
    inputs = sorted((workspace / "binary_inputs-pc98").glob("*.kor.png"))
    if not inputs:
        raise FileNotFoundError("No binary_inputs-pc98/*.kor.png images")
    mapping = {}
    for path in inputs:
        name = path.name[:-len(".kor.png")] + ".MOG"
        if name in mapping:
            raise ValueError(f"Duplicate MOG replacement: {name}")
        mapping[name] = path
    builds, verification_cache = [], set()
    for edition in editions:
        suffix = "-cd" if edition == "cd" else ""
        source = workspace / f"jpn-pc98{suffix}"
        executable = (source / ("ZVA21.EXE" if suffix else "ZVA.EXE")).read_bytes()
        archives = [source / "MOG"] if suffix else sorted(source.glob("MOG[0-9][0-9]"))
        found, archive_reports, assets = set(), [], []
        for path in archives:
            raw = path.read_bytes()
            members = archive_members(raw)
            if not any(m["name"] in mapping for m in members):
                continue
            replacements, edits = {}, []
            for member in members:
                block = raw[member["start"]:member["end"]]
                if member["name"] not in mapping:
                    replacements[member["name"]] = block
                    continue
                png = mapping[member["name"]]
                decoded = decode_mog(block)
                indices = image_indices(png, decoded)
                encoded, result = encode_mog(block, indices)
                key = (sha256(executable), sha256(encoded))
                if key not in verification_cache:
                    verify_original_loader(executable, encoded, result, edition)
                    verification_cache.add(key)
                replacements[member["name"]] = encoded
                found.add(member["name"])
                edit = dict(member=member["name"], original_offset=member["start"],
                            original_bytes=len(block), encoded_bytes=len(encoded),
                            input=str(png), input_sha256=sha256(png.read_bytes()),
                            changed_pixels=sum(a != b for a, b in zip(indices, decoded["indices"])),
                            pixel_roundtrip=True, original_x86_loader_verified=True,
                            palette_preserved=True)
                edits.append(edit)
                assets.append(dict(archive=path.name, offset=member["start"],
                                   png=png, encoded=encoded, result=result, edit=edit))
            output = pack_archive(raw, replacements)
            checked = archive_members(output)
            for member in checked:
                if output[member["start"]:member["end"]] != replacements[member["name"]]:
                    raise ValueError("Repacked archive content/offset mismatch")
            new_offsets = {m["name"]: m["start"] for m in checked}
            for edit in edits:
                edit["encoded_offset"] = new_offsets[edit["member"]]
            archive_reports.append(dict(name=path.name, source_sha256=sha256(raw),
                                        original_bytes=len(raw), encoded_bytes=len(output),
                                        output_sha256=sha256(output), edited_members=edits,
                                        untouched_members_preserved=len(members) - len(edits)))
            builds.append(dict(edition=edition, suffix=suffix, source=path,
                               raw=raw, output=output, report=archive_reports[-1]))
        missing = set(mapping) - found
        if missing:
            raise ValueError(f"No {edition} resource for input PNGs: {sorted(missing)}")
        if not check_only and sync_runtime and not (workspace / f"kor-pc98-dosbox-x{suffix}").is_dir():
            raise FileNotFoundError(f"Missing {edition} runtime directory")
        if not check_only:
            for asset in assets:
                stem = f"{asset['offset']:06X}"
                artifacts = workspace / f"image-pc98{suffix}" / asset["archive"]
                artifacts.mkdir(parents=True, exist_ok=True)
                for stage, data in [("cmp", asset["encoded"]), ("pln", asset["result"]["planar"]),
                                    ("idx", asset["result"]["indices"])]:
                    (artifacts / f"{stem}.{stage}.kor.bin").write_bytes(data)
                png_output = artifacts / "png" / asset["png"].name
                png_output.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(asset["png"], png_output)
                final_inputs = workspace / f"binary_inputs-pc98{suffix}" / asset["archive"]
                final_inputs.mkdir(parents=True, exist_ok=True)
                (final_inputs / f"{stem}.cmp.kor.bin").write_bytes(asset["encoded"])
                meta_path = artifacts / f"{stem}.meta.json"
                if meta_path.exists():
                    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
                    metadata.update(encoded_size=len(asset["encoded"]), stored_size=len(asset["encoded"]),
                                    padding_byte=None, encoded_archive_offset=asset["edit"]["encoded_offset"],
                                    korean_png=str(asset["png"].relative_to(workspace)),
                                    korean_pixel_roundtrip=True, korean_original_loader_verified=True)
                    write_json(meta_path, metadata)
        print(f"{edition}: verified {sum(len(r['edited_members']) for r in archive_reports)} images in {len(archive_reports)} archives", flush=True)
    # Commit game archives only after every requested edition validates.
    for build in builds:
        report = build["report"]
        report.update(written=False, runtime_copied=False)
        if not check_only:
            target = workspace / f"kor-pc98{build['suffix']}" / build["source"].name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(build["output"])
            if target.read_bytes() != build["output"]:
                raise ValueError("Saved image archive differs")
            report["written"] = True
            if sync_runtime:
                runtime = workspace / f"kor-pc98-dosbox-x{build['suffix']}" / target.name
                runtime.write_bytes(build["output"])
                if runtime.read_bytes() != build["output"]:
                    raise ValueError("Runtime image archive differs")
                report["runtime_copied"] = True
        if build["source"].read_bytes() != build["raw"]:
            raise ValueError("Original image archive changed")
    for edition in editions:
        reports = [b["report"] for b in builds if b["edition"] == edition]
        write_json(workspace / "reverse/raidy" / edition / "image_write_validation.json",
                   dict(edition=edition, input_folder="binary_inputs-pc98", check_only=check_only,
                        input_files=[p.name for p in inputs], archives=reports))
    return builds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--edition", choices=("hd", "cd", "both"), default="both")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--sync-runtime", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()
    write_workspace(args.workspace.resolve(), editions=("hd", "cd") if args.edition == "both" else (args.edition,),
                    check_only=args.check_only, sync_runtime=args.sync_runtime)


if __name__ == "__main__":
    main()
