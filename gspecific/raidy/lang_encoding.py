"""Validate and rebuild Raidy scripts using shared text/menu rules and CD captions."""

from copy import deepcopy
import unicodedata

from module.font_table import FontTable
from gspecific.raidy.scripts import (ScriptReader, archive_members, create_documents,
                                     decode_member, encode_member, map_offset, pack_archive,
                                     relocate_script, sha256)
# Keep these imports available for existing callers of lang_encoding.
from gspecific.raidy.text_rules import (indent_text_fragment, normalize_dialogue_indent,
                                        normalize_fragment_spacing, normalize_item_descriptions,
                                        normalize_menu_labels, normalize_punctuation)
from gspecific.raidy.menu_layout import (align_game_menu, center_start_menu,
                                         fit_choice_windows, validate_item_text)
from gspecific.raidy.cd.voice_captions import add_voice_captions, caption_text


def validate_documents(raw, executable, info, lang, edition):
    expected_info, expected_lang, _ = create_documents(raw, executable, edition)
    actual_info = dict(info)
    actual_info.pop("source", None)
    actual_info.pop("executable", None)
    if actual_info != expected_info:
        raise ValueError("Info JSON differs from the source archive/executable")
    actual_lang = deepcopy(lang)
    actual_lang.pop("source", None)
    for actual, expected in zip(actual_lang.get("entries", []), expected_lang["entries"]):
        if not isinstance(actual.get("translation"), str):
            raise ValueError("Translation must be a string")
        actual["translation"] = ""
        # Voice is explanatory metadata; a translation editor may omit it.
        if "voice" not in actual and "voice" in expected:
            actual["voice"] = expected["voice"]
    if actual_lang != expected_lang:
        raise ValueError("Language IDs, order, original text or metadata changed")


class GlyphEncoder:
    def __init__(self, font_path, custom_path=None):
        self.font = FontTable(font_path, custom_char_path=custom_path)
        self.required = {}
        self.aliases = {}

    def glyph(self, character):
        canonical = "_" if character in (" ", "\u3000") else character
        if canonical == "\u2014":
            canonical = "\u2015"
        code = self.font.get_code(canonical)
        if code is None:
            folded = unicodedata.normalize("NFKC", canonical)
            if len(folded) == 1:
                code = self.font.get_code(folded)
                canonical = folded
        if code is None:
            raise ValueError(f"No font mapping for U+{ord(character):04X} {character!r}")
        raw = bytes.fromhex(code)
        if len(raw) != 2 or raw[0] < 0x80 or 0 in raw:
            raise ValueError(f"Glyph cannot be represented in a Raidy text string: {code}")
        self.required[code] = self.font.get_char(code)
        if canonical != character:
            self.aliases[character] = dict(character=canonical, code=code)
        return raw

    def encode(self, text):
        result = bytearray()
        for character in text:
            if ord(character) < 32 or character in "{}":
                raise ValueError(f"Unsupported text control/metacharacter: {character!r}")
            result.extend(self.glyph(character))
        return bytes(result)

    def encode_speaker(self, text):
        # NAME_F0 is copied into 11-byte rows (10 bytes plus terminator).
        # Its direct renderer advances a single byte/8 pixels for ASCII space.
        payload = b" ".join(self.encode(part) for part in text.split(" "))
        if len(payload) > 10:
            raise ValueError(f"Speaker name exceeds its 10-byte slot: {text!r}")
        return payload

    def encode_text(self, text):
        # End the current FF string, emit newline control 06, open another FF
        # string. A bare 06 inside the string would be read as a character.
        return b"\0\x06\xff".join(self.encode(line) for line in text.split("\n"))


def rebuild(raw, executable, info, lang, encoder, *, voice_text=True):
    edition = info["edition"]
    reader = ScriptReader(executable, edition)
    by_id = {e["id"]: e for e in lang["entries"]}
    records = {}
    for record in info["entries"]:
        records.setdefault(record["member"], []).append(record)
    translated = 0
    outputs, member_reports, plans, menu_changes, game_menus, item_clears, choice_windows = {}, [], [], [], [], [], []
    for member in info["members"]:
        original = raw[member["start"]:member["end"]]
        decoded, envelope = decode_member(original)
        linebreak_spans = set()
        if envelope["kind"] == "xor-byte":
            source_spans, source_structure = reader.scan(decoded)
            for instruction in source_structure["instructions"]:
                if instruction["opcode"] == 0x70:
                    linebreak_spans.update(s["start"] for s in source_spans
                                          if instruction["start"] < s["start"] < instruction["end"])
        replacements = []
        for record in records[member["name"]]:
            if decoded[record["start"]:record["end"]].hex() != record["original_hex"]:
                raise ValueError("Source text no longer matches extraction metadata")
            entry = by_id[record["id"]]
            if entry["translation"] in ("", "@keep"):
                payload = bytes.fromhex(record["original_hex"])
            else:
                try:
                    text = entry["translation"]
                    if "\n" in text and record["start"] not in linebreak_spans:
                        raise ValueError("Newlines are supported only in streaming dialogue (opcode 70)")
                    payload = (encoder.encode_speaker(text) if record["kind"] == "speaker"
                               else encoder.encode_text(text) if record["start"] in linebreak_spans
                               else encoder.encode(text))
                except ValueError as error:
                    raise ValueError(f"{entry['id']}: {error}") from error
                translated += 1
            replacements.append((record["start"], record["end"], payload))
        if envelope["kind"] == "xor-byte" and any(
                by_id[record["id"]]["translation"] not in ("", "@keep")
                for record in records[member["name"]]):
            decoded, fitted = fit_choice_windows(decoded, member, records[member["name"]], by_id, encoder, reader)
            choice_windows.extend(fitted)
        if member["name"] in ("START.ZSD", "TF06.ZSD"):
            decoded, centered = center_start_menu(decoded, records[member["name"]], by_id, encoder)
            menu_changes.extend(centered)
        if envelope["kind"] == "xor-byte":
            rebuilt = relocate_script(decoded, replacements, text_only=False)
        else:
            rebuilt = bytearray()
            cursor = 0
            for start, end, payload in replacements:
                rebuilt.extend(decoded[cursor:start])
                rebuilt.extend(payload)
                cursor = end
            rebuilt.extend(decoded[cursor:])
            rebuilt = bytes(rebuilt)
        # Verify exactly the replaced text and the original command bytes.
        expected_spans = []
        for record, (start, end, payload) in zip(records[member["name"]], replacements):
            new_start = map_offset(start, replacements)
            if rebuilt[new_start:new_start + len(payload)] != payload or rebuilt[new_start + len(payload)] != 0:
                raise ValueError("Encoded text/terminator verification failed")
            # Explicit newlines split one source record into multiple FF strings.
            cursor = new_start
            for part in payload.split(b"\0\x06\xff"):
                if part:
                    expected_spans.append((cursor, cursor + len(part)))
                cursor += len(part) + 3
        if envelope["kind"] == "xor-byte":
            spans, structure = reader.scan(rebuilt)
            item_clears.extend(validate_item_text(rebuilt, member, reader))
            if structure["labels_inside_instructions"] or [(s["start"], s["end"]) for s in spans] != expected_spans:
                raise ValueError("Encoded script strings or labels differ from expected structure")
            member_plans = []
            if edition == "cd" and voice_text:
                rebuilt, member_plans = add_voice_captions(rebuilt, member, replacements, reader)
            rebuilt, alignment, menu_edits = align_game_menu(rebuilt, member, records[member["name"]], by_id, encoder, reader, edition)
            game_menus.extend(alignment)
            for plan in member_plans:
                plan["new_start"] = map_offset(plan["new_start"], menu_edits)
                plans.append(dict(member=member["name"], **plan))
        outputs[member["name"]] = encode_member(rebuilt, envelope)
        if decode_member(outputs[member["name"]])[0] != rebuilt:
            raise ValueError("Encoded member round-trip failed")
        member_reports.append(dict(name=member["name"], original_bytes=len(original),
                                   encoded_bytes=len(outputs[member["name"]])))
    result = pack_archive(raw, outputs)
    for member in archive_members(result):
        if result[member["start"]:member["end"]] != outputs[member["name"]]:
            raise ValueError("Encoded archive offsets differ")
    report = dict(edition=edition, entries=len(info["entries"]), translated=translated,
                  kept=len(info["entries"]) - translated, original_bytes=len(raw),
                  encoded_bytes=len(result), output_sha256=sha256(result), members=member_reports,
                  voice_caption_branches=len(plans), voice_caption_plans=plans,
                  centered_title_menu=menu_changes,
                  aligned_game_menus=game_menus,
                  item_text_regions=item_clears,
                  fitted_choice_windows=choice_windows,
                  text_and_label_validation=True, member_roundtrip=True, archive_offsets_valid=True)
    return result, report
