"""Fill structured name pairs using full_name_db and verified source NUL padding."""

import argparse
import json
import re
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path

from gspecific.nobu5.common import DEFAULT_PK_WORKSPACE, DEFAULT_WORKSPACE, ROOT
from gspecific.nobu5.common import save_json as save
from gspecific.nobu5.text_codec import clean_japanese, compact_encoder, display_korean, encode_words, padded
from module.font_table import FontTable
from module.name_db import NameDB
from write_script_auto import load_custom_words

FILES = ("MAIN.EXE", "S1T.NB5", "S2T.NB5", "S3T.NB5", "SN1.NB5", "SN2.NB5", "SN3.NB5")


def layouts(name, data_size, pk=False):
    if name == "MAIN.EXE":
        first = 0x598C2 if pk else 0x52452
        return [(i, 0, (first + i * 39 + 4, first + i * 39 + 11)) for i in range(460)]
    if name.startswith("SN"):
        return [
            (i, kind, (i * 39 + a, i * 39 + b))
            for i in range(data_size // 39)
            for kind, (a, b) in enumerate(((8, 15), (19, 26)))
        ]
    return [(i, 0, (i * 30 + 4, i * 30 + 11)) for i in range(data_size // 30 - 1)]


def pair_index(document, records):
    starts = {int(key.split("=")[0], 16): key for key in document if "=" in key}
    result = {}
    for index, kind, positions in records:
        if all(position in starts for position in positions):
            addresses = tuple(starts[position] for position in positions)
            values = tuple(document[address] for address in addresses)
            if not any(value.startswith("0x:") for value in values):
                result[index, kind] = (addresses, tuple(clean_japanese(value) for value in values))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--pk-workspace", type=Path, default=DEFAULT_PK_WORKSPACE)
    args = parser.parse_args()
    workspace, pk = args.workspace.resolve(), args.pk_workspace.resolve()
    scripts = workspace / "script-pc98"
    database = NameDB(ROOT / "name_db")
    dictionary = json.loads((pk / "dictionary.json").read_text(encoding="utf-8-sig"))
    words = {lang: load_custom_words(scripts, lang) for lang in ("jpn", "kor")}
    tables = {
        lang: FontTable(ROOT / "font_table" / filename, scripts / "custom_char.json")
        for lang, filename in (("jpn", "font_table-jpn.json"), ("kor", "font_table-kor-jin.json"))
    }
    common_words = json.loads((scripts / "custom_word.json").read_text(encoding="utf-8-sig"))
    compact = compact_encoder(common_words, tables["kor"])
    documents, originals, changes, skipped = {}, {}, [], []
    stats = Counter()
    for name in FILES:
        jp, kp = (scripts / f"{name}_{lang}.json" for lang in ("jpn", "kor"))
        j, k = (json.loads(path.read_text(encoding="utf-8-sig")) for path in (jp, kp))
        originals.update({jp: jp.read_bytes(), kp: kp.read_bytes()})
        raw = (workspace / "jpn-pc98" / name).read_bytes()
        data = bytes(value ^ 0xB4 for value in raw) if name.startswith("SN") else raw
        pairs = pair_index(j, layouts(name, len(data)))
        pj = json.loads((pk / "script-pc98" / f"{name}_jpn.json").read_text(encoding="utf-8-sig"))
        pk_translated = json.loads((pk / "script-pc98" / f"{name}_kor.json").read_text(encoding="utf-8-sig"))
        pk_pairs = pair_index(pj, layouts(name, (pk / "jpn-pc98" / name).stat().st_size, pk=True))
        for identity, (addresses, pair) in pairs.items():
            full_name = " ".join(pair)
            korean = database.get_korean_name(full_name, "nb5")
            if korean is None:
                skipped.append(dict(file=name, name=full_name, reason="not_in_full_name_db"))
                continue
            stats["DB_confirmed_pairs"] += 1
            same_pk = identity in pk_pairs and pk_pairs[identity][1] == pair
            context = sum(
                (identity[0] + delta, identity[1]) in pairs
                and (identity[0] + delta, identity[1]) in pk_pairs
                and pairs[identity[0] + delta, identity[1]][1] == pk_pairs[identity[0] + delta, identity[1]][1]
                for delta in (-1, 1)
            )
            encoded_pair = [compact(korean.family), compact(korean.given)]
            if any(value is None for value in encoded_pair):
                skipped.append(dict(file=name, name=full_name, reason="no_supported_name_encoding"))
                continue
            # Match the PK convention: prefer a half-width gap before the given name.
            family, given = encoded_pair
            if given[1] + 1 <= 6:
                given = ("|_" + given[0], given[1] + 1)
            elif family[1] + 1 <= 6:
                family = (family[0] + "|_", family[1] + 1)
            encoded_pair = [family, given]
            for part, (address, expected) in enumerate(zip(addresses, (korean.family, korean.given))):
                source, target_before = j[address], k[address]
                external_alias = re.search(r"\{[\u3040-\u9fff]+:[^}]+\}", target_before) is not None
                if display_korean(target_before) == expected and not external_alias:
                    stats["existing_DB_translation_preserved"] += 1
                    continue
                if target_before != source and not external_alias:
                    skipped.append(
                        dict(
                            file=name,
                            name=full_name,
                            address=address,
                            reason="existing_translation_differs_from_DB",
                            current=target_before,
                            expected=expected,
                        )
                    )
                    continue
                target, length = encoded_pair[part]
                method = "full_name_db_compact_encoding"
                if same_pk and context:
                    pk_address = pk_pairs[identity][0][part]
                    record = dictionary.get(pj[pk_address])
                    if record and record.get("count") == 1 and len(record.get("translated", [])) == 1:
                        candidate = record["translated"][0]
                        if candidate == pk_translated.get(pk_address) and display_korean(candidate) == expected:
                            target = candidate
                            length = len(encode_words(target, words["kor"], tables["kor"]))
                            method = "full_name_db_and_PK_name_pair_dictionary"
                start, end = (int(value, 16) for value in address.split("="))
                old_length = end - start + 1
                new_length = max(old_length, length)
                try:
                    if new_length > 6:
                        raise ValueError("name_field_limit")
                    if data[start + 6] != 0:
                        raise ValueError("missing_reserved_name_terminator")
                    if len(encode_words(source, words["jpn"], tables["jpn"])) != old_length:
                        raise ValueError("source_length_mismatch")
                    if encode_words(source, words["jpn"], tables["jpn"]) != data[start : end + 1]:
                        raise ValueError("source_byte_mismatch")
                    if any(data[end + 1 : start + new_length]):
                        raise ValueError("nonzero_source_padding")
                    for other in j:
                        if "=" not in other or other == address:
                            continue
                        lo, hi = (int(value, 16) for value in other.split("="))
                        if start <= hi and start + new_length > lo:
                            raise ValueError("overlaps_neighbor_entry")
                    aligned_source = padded(source, new_length - old_length)
                    aligned_target = padded(target, new_length - length)
                    if encode_words(aligned_source, words["jpn"], tables["jpn"]) != data[start : start + new_length]:
                        raise ValueError("aligned_source_byte_mismatch")
                    if len(encode_words(aligned_target, words["kor"], tables["kor"])) != new_length:
                        raise ValueError("aligned_translation_length_mismatch")
                except (ValueError, TypeError, KeyError) as error:
                    skipped.append(dict(file=name, name=full_name, address=address, reason=str(error)))
                    continue
                new_address = f"{start:05X}={start + new_length - 1:05X}"
                del j[address], k[address]
                j[new_address], k[new_address] = aligned_source, aligned_target
                changes.append(
                    dict(
                        file=name,
                        name=full_name,
                        korean=str(korean),
                        old_address=address,
                        new_address=new_address,
                        source_before=source,
                        source_after=aligned_source,
                        target_before=target_before,
                        target_after=aligned_target,
                        null_bytes_added=new_length - old_length,
                        PK_pair_match=same_pk,
                        matching_neighbor_records=context,
                        method=method,
                    )
                )
                stats["translated_name_fields"] += 1
        for path, document in ((jp, j), (kp, k)):
            before = json.loads(originals[path].decode("utf-8-sig"))
            if document != before:
                sorted_document = {key: value for key, value in document.items() if "=" not in key}
                sorted_document.update(sorted((key, value) for key, value in document.items() if "=" in key))
                documents[path] = sorted_document
    backup = workspace / "backup" / ("name_padding_fill_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    for path in documents:
        if path.read_bytes() != originals[path]:
            raise ValueError(f"File changed during preparation: {path}")
        destination = backup / path.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
    for path, document in documents.items():
        save(path, document)
    save(
        workspace / "name_padding_fill_report.json",
        dict(
            database=str(ROOT / "name_db/full_name_db.json"),
            backup=str(backup),
            statistics=dict(stats),
            changes=changes,
            skipped=skipped,
            note="Exact full-name DB matches; paired record and PK neighbor comparison; source NULs, six-byte fields, terminators, byte lengths and overlaps verified. No binaries built.",
        ),
    )
    print(dict(stats))
    print(
        f"Changed {len(documents)} JSON files; extended {sum(row['null_bytes_added'] > 0 for row in changes)} name fields"
    )
    print("Skipped:", dict(Counter(row["reason"] for row in skipped)))


if __name__ == "__main__":
    main()
