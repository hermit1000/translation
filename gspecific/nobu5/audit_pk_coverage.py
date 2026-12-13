"""Read-only PK/base text coverage audit, including pointer-adjacent strings.

Searches XOR-decoded originals and normalizes PK external glyph spellings.
No script or game binary is modified; candidates still need contextual review.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from gspecific.nobu5.common import DEFAULT_PK_WORKSPACE, DEFAULT_WORKSPACE, ROOT, decoded_binary
from gspecific.nobu5.common import load_json as load
from gspecific.nobu5.common import save_json as save
from gspecific.nobu5.records import SN_REGION_START, SN_REGION_STRIDE, extract_region_records
from gspecific.nobu5.text_codec import encode_words
from gspecific.nobu5.text_regions import VERIFIED_MAIN_UI, decode_text, excluded
from module.font_table import FontTable


def japanese(text):
    return any("\u3041" <= c <= "\u30ff" or "\u4e00" <= c <= "\u9fff" or "\uff61" <= c <= "\uff9f" for c in text)


def reference_parts(doc, binary, table):
    refs = defaultdict(set)
    for key, value in doc.items():
        if "=" not in key or not isinstance(value, str) or value.startswith("0x:"):
            continue
        lo, hi = (int(x, 16) for x in key.split("="))
        variants = []
        if hi < len(binary):
            variants.append(binary[lo : hi + 1])
        plain = re.sub(r"\{([^{}]+)\}", lambda m: m[1].split(":")[0], value.split("#", 1)[0])
        try:
            variants.append(encode_words(plain, {}, table))
        except (TypeError, KeyError, ValueError):
            pass
        for raw in variants:
            for part in raw.split(b"\0"):
                if len(part) < 2 or len(part) > 512:
                    continue
                try:
                    label = part.decode("cp932")
                except UnicodeDecodeError:
                    continue
                if japanese(label):
                    refs[part].add(key)
    return refs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--pk-workspace", type=Path, default=DEFAULT_PK_WORKSPACE)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    w = args.workspace
    pk = args.pk_workspace
    s = w / "script-pc98"
    root = ROOT
    table = FontTable(root / "font_table/font_table-jpn.json", s / "custom_char.json")
    candidates = {}
    files = []
    untranslated = []
    confirmed = []
    for path in sorted(s.glob("*_jpn.json")):
        if path.name.startswith("custom"):
            continue
        filename = path.name[:-9]
        source = w / "jpn-pc98" / filename
        reference = pk / "script-pc98" / path.name
        if filename == "OPEN.EXE":
            reference = pk / "script-pc98/SOPEN.EXE_jpn.json"
        if not source.exists() or not reference.exists():
            continue
        doc = load(path)
        kor = load(s / path.name.replace("_jpn", "_kor"))
        pdoc = load(reference)
        pk_source = pk / "jpn-pc98" / reference.name[:-9]
        if not pk_source.exists():
            continue
        binary = decoded_binary(source, doc)
        pbinary = decoded_binary(pk_source, pdoc)
        coverage = np.zeros(len(binary), dtype=bool)
        for key, value in doc.items():
            if "=" not in key:
                continue
            lo, hi = (int(x, 16) for x in key.split("="))
            coverage[lo : min(hi + 1, len(binary))] = True
            translated = kor.get(key)
            if (
                isinstance(value, str)
                and japanese(value)
                and (
                    translated == value
                    or (isinstance(translated, str) and translated.startswith("0x:") and value in translated)
                )
            ):
                untranslated.append(dict(file=filename, key=key, jpn=value, kor=translated))
        for key in kor.get("binary_input", {}):
            lo, hi = (int(x, 16) for x in key.split("="))
            coverage[lo : min(hi + 1, len(binary))] = True
        refs = reference_parts(pdoc, pbinary, table)
        matches = 0
        if filename == "MAIN.EXE":
            # Manually reviewed suffixes also have real UI/context evidence;
            # retaining this checklist prevents them disappearing in future audits.
            for lo, hi, expected, description in VERIFIED_MAIN_UI:
                assert binary[lo:hi] == expected.encode("cp932")
                if not coverage[lo:hi].all():
                    confirmed.append(
                        dict(
                            file=filename,
                            address=f"{lo:05X}={hi - 1:05X}",
                            kind="dialogue_ui",
                            description=description,
                            jpn=decode_text(binary[lo:hi], table),
                            evidence="Reviewed source bytes and adjoining UI strings; pointer-prefixed first field",
                        )
                    )
        elif re.fullmatch(r"SN[123]\.NB5", filename):
            # 173 castles, not just the 166 records starting at 51FE. The first
            # seven begin at 50F4; the last ends immediately before princess data.
            for address, label in extract_region_records(binary).items():
                lo, last = (int(x, 16) for x in address.split("="))
                hi = last + 1
                index = (lo - SN_REGION_START - 6) // SN_REGION_STRIDE
                if not coverage[lo:hi].all():
                    confirmed.append(
                        dict(
                            file=filename,
                            address=address,
                            kind="castle_name",
                            jpn=label,
                            record=index,
                            field_end=f"{lo + 7:05X}",
                            pk_addresses=[a for a in pdoc if "=" in a and int(a.split("=")[0], 16) == lo],
                            evidence="Fixed 38-byte castle record, name field +6",
                        )
                    )
        for raw, keys in refs.items():
            position = 0
            while True:
                lo = binary.find(raw, position)
                if lo < 0:
                    break
                position = lo + 1
                hi = lo + len(raw)
                if coverage[lo:hi].all():
                    continue
                if filename == "MAIN.EXE" and (lo < 0x41200 or lo >= 0x5D200 or excluded(lo, hi)):
                    continue
                before = binary[lo - 1 : lo]
                after = binary[hi : hi + 1]
                # Never admit a suffix beginning inside a two-byte source glyph.
                parent_start = binary.rfind(b"\0", 0, lo) + 1
                if before != b"\0":
                    try:
                        binary[parent_start:lo].decode("cp932")
                    except UnicodeDecodeError:
                        continue
                bounded = before == b"\0" and after == b"\0"
                if len(raw) < 4 and not bounded and after != b"\0":
                    continue
                if filename == "MAIN.EXE" and lo < 0x59000 and not bounded and len(raw) < 8:
                    continue
                matches += 1
                key = (filename, lo, hi)
                row = candidates.setdefault(
                    key,
                    dict(
                        file=filename,
                        address=f"{lo:05X}={hi - 1:05X}",
                        start=lo,
                        end=hi,
                        jpn=decode_text(raw, table) or raw.decode("cp932"),
                        pk_addresses=[],
                        bounded=bounded,
                        ends_at_nul=after == b"\0",
                        partial=bool(coverage[lo:hi].any()),
                        raw_hex=raw.hex().upper(),
                        context_before=binary[max(0, lo - 8) : lo].hex().upper(),
                        context_after=binary[hi : hi + 8].hex().upper(),
                    ),
                )
                row["pk_addresses"] = sorted(set(row["pk_addresses"]) | keys)
        files.append(
            dict(
                file=filename,
                reference=reference.name,
                references=len(refs),
                uncovered_matches=matches,
                xor_encoding=doc.get("encoding"),
                source_size=len(binary),
            )
        )
    # Prefer complete matching strings over overlapping suffix candidates.
    accepted = []
    for row in sorted(candidates.values(), key=lambda r: (-(r["end"] - r["start"]), r["file"], r["start"])):
        if not any(
            row["file"] == v["file"] and row["start"] >= v["start"] and row["end"] <= v["end"] for v in accepted
        ):
            accepted.append(row)
    accepted.sort(key=lambda r: (r["file"], r["start"]))
    report = dict(
        files=files,
        candidates=accepted,
        confirmed_missing=confirmed,
        registered_source_placeholders=untranslated,
        note="Read-only audit. Binary coincidences, name/glyph tables and source-only placeholders require review.",
    )
    save(w / "PK_text_coverage_audit.json", report)
    print("FILES", len(files), "CANDIDATES", len(accepted), "REGISTERED SOURCE PLACEHOLDERS", len(untranslated))
    print("BY FILE", dict(Counter(row["file"] for row in accepted)))
    print("CONFIRMED", len(confirmed), dict(Counter(row["kind"] for row in confirmed)))
    if not args.summary:
        for row in accepted:
            print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
