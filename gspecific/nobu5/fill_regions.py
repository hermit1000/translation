"""Fill SN regional records from PK MAIN translations, preserving safe NUL bounds."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from gspecific.nobu5.common import DEFAULT_PK_WORKSPACE, DEFAULT_WORKSPACE, ROOT, write_script_documents
from gspecific.nobu5.common import save_json as save
from gspecific.nobu5.records import (
    SN_REGION_COUNT,
    SN_REGION_END,
    SN_REGION_START,
    SN_REGION_STRIDE,
    extract_region_records,
)
from gspecific.nobu5.text_codec import clean_japanese, compact_encoder, encode_words, padded
from module.font_table import FontTable
from write_script_auto import load_custom_words


def plan_region_updates(workspace, pk):
    """Prepare validated scenario edits without writing files."""
    scripts = workspace / "script-pc98"
    pj = json.loads((pk / "script-pc98/MAIN.EXE_jpn.json").read_text(encoding="utf-8-sig"))
    pk_translated = json.loads((pk / "script-pc98/MAIN.EXE_kor.json").read_text(encoding="utf-8-sig"))
    references = defaultdict(list)
    for address, text in pj.items():
        if "=" in address and 0x5DED6 <= int(address.split("=")[0], 16) < 0x5F884:
            references[clean_japanese(text)].append((address, pk_translated[address]))
    # Some castle names exist only in later PK scenarios, not its MAIN table.
    scenario_references = defaultdict(list)
    for path in sorted((pk / "script-pc98").glob("SN[1-4].NB5_jpn.json")):
        source_doc = json.loads(path.read_text(encoding="utf-8-sig"))
        target_doc = json.loads(path.with_name(path.name.replace("_jpn", "_kor")).read_text(encoding="utf-8-sig"))
        for address, text in source_doc.items():
            if "=" not in address:
                continue
            start = int(address.split("=")[0], 16)
            if SN_REGION_START + 6 <= start < SN_REGION_END and (start - SN_REGION_START - 6) % SN_REGION_STRIDE == 0:
                scenario_references[clean_japanese(text)].append((f"{path.name}:{address}", target_doc[address]))
    region_db = json.loads((ROOT / "name_db/region_db.json").read_text(encoding="utf-8"))
    words = {lang: load_custom_words(scripts, lang) for lang in ("jpn", "kor")}
    tables = {
        lang: FontTable(ROOT / "font_table" / filename, scripts / "custom_char.json")
        for lang, filename in (("jpn", "font_table-jpn.json"), ("kor", "font_table-kor-jin.json"))
    }
    compact = compact_encoder(json.loads((scripts / "custom_word.json").read_text(encoding="utf-8")), tables["kor"])
    changes, skipped, documents, originals = [], [], {}, {}
    stats = Counter()
    for filename in ("SN1.NB5", "SN2.NB5", "SN3.NB5"):
        jp, kp = (scripts / f"{filename}_{lang}.json" for lang in ("jpn", "kor"))
        originals.update({jp: jp.read_bytes(), kp: kp.read_bytes()})
        j, k = (json.loads(originals[path].decode("utf-8-sig")) for path in (jp, kp))
        raw = (workspace / "jpn-pc98" / filename).read_bytes()
        data = bytes(value ^ 0xB4 for value in raw)
        for exact_address, name in extract_region_records(data).items():
            start, name_end = (int(value, 16) for value in exact_address.split("="))
            overlaps = [
                address
                for address in j
                if "=" in address
                and int(address.split("=")[0], 16) <= name_end
                and int(address.split("=")[1], 16) >= start
            ]
            if len(overlaps) > 1:
                raise ValueError(f"Multiple entries overlap region {filename} {exact_address}")
            old_address = overlaps[0] if overlaps else None
            if old_address is not None and int(old_address.split("=")[0], 16) != start:
                raise ValueError(f"Misaligned existing regional name: {filename} {old_address}")
            source = j[old_address] if old_address else name
            existing = k[old_address] if old_address else name
            if existing != source:
                stats["existing_translation_preserved"] += 1
                continue
            candidates = references.get(name, []) or scenario_references.get(name, [])
            translations = {target for _, target in candidates}
            if len(translations) == 1:
                target = next(iter(translations))
                method = "PK_MAIN_region_pair" if name in references else "PK_SN_region_pair"
                reference = candidates[0][0]
            elif translations:
                skipped.append(dict(file=filename, region=name, reason="ambiguous_PK_MAIN_region_pair"))
                continue
            else:
                info = region_db.get(name)
                if not isinstance(info, dict) or "nb5" not in info.get("game", []):
                    skipped.append(dict(file=filename, region=name, reason="no_PK_or_region_DB_reference"))
                    if old_address is None:
                        j[exact_address] = name
                        k[exact_address] = name
                        changes.append(
                            dict(
                                file=filename,
                                region=name,
                                old_address=None,
                                new_address=exact_address,
                                source_before=name,
                                source_after=name,
                                target_after=name,
                                added_entry=True,
                                null_bytes_added=0,
                                method="untranslated_placeholder",
                                reference=None,
                            )
                        )
                        stats["untranslated_placeholder"] += 1
                    continue
                encoded = compact(info["kor"])
                if encoded is None:
                    skipped.append(dict(file=filename, region=name, reason="unsupported_region_encoding"))
                    continue
                # Keep a terminating NUL when fallback compaction leaves room.
                target = encoded[0] + ("|␀" if encoded[1] < 8 else "")
                method, reference = "region_db", name
            length = len(encode_words(target, words["kor"], tables["kor"]))
            old_length = int(old_address.split("=")[1], 16) - start + 1 if old_address else name_end - start + 1
            final_length = max(old_length, length)
            if final_length > 8:
                raise ValueError(f"Region exceeds eight-byte field: {filename} {name}")
            if encode_words(source, words["jpn"], tables["jpn"]) != data[start : start + old_length]:
                raise ValueError(f"Original region does not match source: {filename} {name}")
            if any(data[start + old_length : start + final_length]):
                raise ValueError(f"Region expansion crosses nonzero source: {filename} {name}")
            for address in j:
                if "=" not in address or address == old_address:
                    continue
                lo, hi = (int(value, 16) for value in address.split("="))
                if start <= hi and start + final_length > lo:
                    raise ValueError(f"Region expansion overlaps another entry: {filename} {name}")
            new_address = f"{start:05X}={start + final_length - 1:05X}"
            source_after = padded(source, final_length - old_length)
            target_after = padded(target, final_length - length)
            if old_address:
                del j[old_address], k[old_address]
            j[new_address], k[new_address] = source_after, target_after
            changes.append(
                dict(
                    file=filename,
                    region=name,
                    old_address=old_address,
                    new_address=new_address,
                    source_before=source,
                    source_after=source_after,
                    target_after=target_after,
                    added_entry=old_address is None,
                    null_bytes_added=final_length - old_length,
                    method=method,
                    reference=reference,
                )
            )
            stats[method] += 1
        documents.update({jp: j, kp: k})
    return documents, originals, changes, skipped, stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--pk-workspace", type=Path, default=DEFAULT_PK_WORKSPACE)
    args = parser.parse_args()
    workspace, pk = args.workspace.resolve(), args.pk_workspace.resolve()
    documents, originals, changes, skipped, stats = plan_region_updates(workspace, pk)
    backup = write_script_documents(documents, workspace, "SN_region_fill", originals=originals)
    save(
        workspace / "SN_region_fill_report.json",
        dict(
            backup=str(backup),
            statistics=dict(stats),
            changes=changes,
            skipped=skipped,
            records_per_file=SN_REGION_COUNT,
            note="PK MAIN regional source/translation pairs preferred; missing names checked with nb5 region DB. Original decoded NULs and eight-byte fields verified. No binaries built.",
        ),
    )
    print(dict(stats))
    print(
        f"Updated {len(changes)} regions; recovered {sum(row['added_entry'] for row in changes)} missing entries; skipped {len(skipped)}"
    )


if __name__ == "__main__":
    main()
