"""Translation normalization and dialogue layout for both Raidy editions."""

from copy import deepcopy
import re

from gspecific.raidy.scripts import ScriptReader, archive_members, decode_member


def normalize_punctuation(lang, encoder):
    """Prepare explicit JSON edits; the glyph encoder never removes spaces."""
    updated = deepcopy(lang)
    changes = []
    for entry in updated["entries"]:
        if entry["translation"] in ("", "@keep"):
            continue
        before = entry["translation"]
        after = before
        for punctuation in (",", ".", "\uff0c", "\uff0e"):
            raw = encoder.glyph(punctuation)
            if len(raw) == 2:
                after = re.sub(re.escape(punctuation) + r"[ \u3000]+", punctuation, after)
        if after != before:
            entry["translation"] = after
            changes.append(dict(id=entry["id"], before=before, after=after))
    return updated, changes


def normalize_menu_labels(lang):
    """Persist the agreed short title labels even after translation imports."""
    updated = deepcopy(lang)
    changes = []
    aliases = {"最初から始める": {"처음부터 시작하기": "처음부터 시작"},
               "続きから始める": {"이어서 시작하기": "이어서 시작"},
               "使用音源の選択": {"사용할 음원 선택": "음원 선택"}}
    for entry in updated["entries"]:
        if not entry["id"].startswith("START.ZSD:") or entry["translation"] in ("", "@keep"):
            continue
        original = entry["original"].strip()
        before = entry["translation"]
        after = aliases.get(original, {}).get(before.strip(), before)
        if original in {"ゲーム終了", "回想モード"}:
            after = after.strip()
        if after != before:
            entry["translation"] = after
            changes.append(dict(id=entry["id"], before=before, after=after))
    return updated, changes


def indent_text_fragment(text, column, capacity, pending, *, indent=True):
    output = []
    for character in text:
        if character == "\n":
            output.append(character)
            column, pending = 0, True
            continue
        if pending:
            if not indent and character in (" ", "\u3000"):
                continue
            if indent and character not in (" ", "\u3000"):
                output.append(" ")
                column += 1
            pending = False
        output.append(character)
        column += 1
        if column >= capacity:
            column, pending = 0, True
    return "".join(output), column, pending


def normalize_dialogue_indent(lang, info, raw, executable):
    """Indent quoted dialogue and trim narration at each native line start."""
    updated = deepcopy(lang)
    entries = {entry["id"]: entry for entry in updated["entries"]}
    records = {(r["member"], r["start"]): r for r in info["entries"]}
    reader = ScriptReader(executable, info["edition"])
    changes = []
    for member in archive_members(raw):
        data, envelope = decode_member(raw[member["start"]:member["end"]])
        if envelope["kind"] != "xor-byte":
            continue
        _, structure = reader.scan(data)
        instructions = structure["instructions"]
        by_start = {i["start"]: index for index, i in enumerate(instructions)}

        def called_windows(label, visiting=()):
            if label in visiting or label >= len(structure["pointers"]):
                return []
            target = structure["table_size"] + structure["pointers"][label]
            index = by_start.get(target)
            if index is None:
                return []
            effects = []
            for command in instructions[index:]:
                start, opcode = command["start"], command["opcode"]
                if opcode == 0x91:
                    return effects
                if opcode == 0x82:
                    effects.append((data[start + 9], int.from_bytes(data[start + 5:start + 7], "big")))
                elif opcode == 0x2B:
                    effects.extend(called_windows(int.from_bytes(data[start + 1:start + 3], "big"), visiting + (label,)))
                elif opcode in (0x28, 0x40, 0x41, 0x43, 0x44, 0x70, 0x71, 0x52):
                    # A conditional/text routine is not a deterministic frame preset.
                    return []
            return []

        windows, window = {}, 0
        for instruction in structure["instructions"]:
            at = instruction["start"]
            op = instruction["opcode"]
            if op in (0x82, 0x2B):
                effects = ([(data[at + 9], int.from_bytes(data[at + 5:at + 7], "big"))]
                           if op == 0x82 else called_windows(int.from_bytes(data[at + 1:at + 3], "big")))
                for slot, width in effects:
                    window = slot
                    windows[slot] = dict(cells=(width - 32) // 16, active=False,
                                         column=0, pending=False)
            elif op == 0x70 and window in windows:
                state = windows[window]
                position = at + 1
                while position < instruction["end"]:
                    control = data[position]
                    position += 1
                    if control == 0xFF:
                        record = records.get((member["name"], position))
                        end = data.index(0, position)
                        if record and state["active"]:
                            entry = entries[record["id"]]
                            before = entry["translation"]
                            if state.pop("await_quote", False):
                                state["indent"] = before.lstrip(" \u3000").startswith("「")
                                state["pending"] = not state["indent"]
                            if before in ("", "@keep"):
                                state["active"] = False
                            elif state["active"]:
                                after, state["column"], state["pending"] = indent_text_fragment(
                                    before, state["column"],
                                    state["cells"] - (5 if state.get("speaker") else 0),
                                    state["pending"], indent=state.get("indent", False))
                                if after != before:
                                    entry["translation"] = after
                                    changes.append(dict(id=entry["id"], before=before, after=after,
                                                        window_cells=state["cells"],
                                                        mode="dialogue" if state.get("indent") else "narration"))
                        position = end + 1
                    elif control == 3:
                        state.update(active=state["cells"] >= 20, column=0, pending=True,
                                     speaker=False, await_quote=True, indent=False)
                    elif control == 4:
                        # Native NAME_F0 has a five-cell field before the quote.
                        state.update(active=state["cells"] >= 20, column=0, pending=False,
                                     speaker=True, await_quote=True)
                        position += 1
                    elif control == 6 and state["active"]:
                        state.update(column=0, pending=True)
                    elif control == 0:
                        state["active"] = False
                    elif control in (1, 7, 8, 11, 12):
                        position += 1
                    elif control in (9, 10):
                        # Variable-width numeric insertion cannot be laid out statically.
                        state["active"] = False
                        position += 3
    return updated, changes


def normalize_item_descriptions(lang):
    updated = deepcopy(lang)
    changes = []
    for entry in updated["entries"]:
        if not entry["id"].startswith("TF"):
            continue
        before = entry["translation"]
        after = before.replace("를 그럭저럭 회복합니다.", "를 제법 회복합니다.")
        after = after.replace("를 상당히 회복합니다.", "를 많이 회복합니다.")
        if after != before:
            entry["translation"] = after
            changes.append(dict(id=entry["id"], before=before, after=after))
    return updated, changes


def normalize_fragment_spacing(lang, info, raw):
    """Separate punctuation from the next string when input waits are removed."""
    updated = deepcopy(lang)
    entries = {entry["id"]: entry for entry in updated["entries"]}
    decoded = {member["name"]: decode_member(raw[member["start"]:member["end"]])[0]
               for member in archive_members(raw)}
    changes = []
    for current, following in zip(info["entries"], info["entries"][1:]):
        if current["member"] != following["member"] or current["kind"] != "text":
            continue
        gap = decoded[current["member"]][current["end"]:following["start"]]
        # A terminator, optional input wait, and the next text-string marker.
        # Explicit newlines, window clears and separate commands stay unchanged.
        if gap not in (b"\0\xff", b"\0\x02\xff"):
            continue
        entry, next_entry = entries[current["id"]], entries[following["id"]]
        text, next_text = entry["translation"], next_entry["translation"]
        if (not text.endswith(("?", "!", "？", "！")) or
                next_text in ("", "@keep") or next_text[0].isspace() or
                next_text[0] in "」』）)]？?!！"):
            continue
        entry["translation"] = text + " "
        changes.append(dict(id=entry["id"], before=text, after=entry["translation"],
                            following_id=next_entry["id"]))
    return updated, changes
