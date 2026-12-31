"""Menu coordinates, selection windows and fixed item-description bounds."""

import re

from gspecific.raidy.scripts import relocate_script


def center_start_menu(decoded, records, entries, encoder):
    """Center title/menu labels, including the standalone ending title."""
    menu_originals = {"最初から始める", "続きから始める", "使用音源の選択",
                      "メッセージ選択", "ゲーム終了", "回想モード"}
    mode_originals = {"ボイス／テキストの選択", "ボイスメッセージ", "テキストメッセージ",
                      "現在ボイスメッセージ", "現在テキストメッセージ"}
    ending_title = "『雷の戦士　ライディ』"
    output = bytearray(decoded)
    changes = []
    for record in records:
        entry = entries[record["id"]]
        original = entry["original"].strip()
        if original not in menu_originals | mode_originals | {ending_title}:
            continue
        if entry["translation"] in ("", "@keep"):
            continue
        text = entry["translation"]
        width = len(text) * 16
        max_width = 640 if original == ending_title else 176 if original in mode_originals else 112
        if width > max_width:
            raise ValueError(f"Menu text exceeds {max_width} pixels: {entry['id']}")
        start = record["start"]
        prefix = 8 if original == ending_title else 6
        if decoded[start - prefix] != 0x71 or decoded[start - 1] != 0xFF:
            raise ValueError("Title/menu coordinate instruction changed")
        if original == ending_title and decoded[start - 3:start - 1] != b"\x01\x0f":
            raise ValueError("Ending title rendering attributes changed")
        x = 320 - width // 2
        output[start - prefix + 1:start - prefix + 3] = x.to_bytes(2, "big")
        changes.append(dict(id=entry["id"], text=text, x=x, width=width, center=320))
    return bytes(output), changes


def align_game_menu(decoded, member, records, entries, encoder, reader, edition):
    """Position each in-game menu label inside its unchanged selection box."""
    if not member["name"].startswith("TF"):
        return decoded, [], []
    spans, _ = reader.scan(decoded)
    edits, aligned = [], []
    for record in records:
        entry = entries[record["id"]]
        original = entry["original"]
        if entry["translation"] in ("", "@keep"):
            continue
        if edition == "cd":
            if not all(word in original for word in ("セーブ", "ロード", "ゲーム終了")):
                continue
            labels = re.split(r"[ \u3000]{2,}", entry["translation"].strip())
            if len(labels) != 3:
                raise ValueError(f"Expected three separated game-menu labels: {entry['id']}")
            centers, limits = (200, 280, 376), (64, 64, 96)
        else:
            if original not in {"セーブ／ロード", "ＢＧＭ", "ゲーム終了"}:
                continue
            labels, centers, limits = [entry["translation"]], (216,), (112,)
        payload = encoder.encode(entry["translation"])
        matches = [s for s in spans if decoded[s["start"]:s["end"]] == payload]
        if len(matches) != 1:
            raise ValueError(f"Ambiguous in-game menu string: {entry['id']}")
        span = matches[0]
        start, end = span["start"] - 6, span["end"] + 2
        if decoded[start] != 0x71 or decoded[span["start"] - 1] != 0xFF or decoded[span["end"]:end] != b"\0\0":
            raise ValueError("Unexpected in-game menu position command")
        y = int.from_bytes(decoded[start + 3:start + 5], "big")
        commands = bytearray()
        for text, center, limit in zip(labels, centers, limits):
            width = len(text) * 16
            if width > limit:
                raise ValueError(f"In-game menu label is wider than its selection box: {entry['id']}")
            x = center - width // 2
            commands.extend(b"\x71" + x.to_bytes(2, "big") + y.to_bytes(2, "big") +
                            b"\xFF" + encoder.encode(text) + b"\0\0")
            aligned.append(dict(id=entry["id"], member=member["name"], text=text,
                                x=x, y=y, width=width, selection_center=center))
        edits.append((start, end, bytes(commands)))
    if not edits:
        return decoded, [], []
    result = relocate_script(decoded, edits, text_only=False)
    _, structure = reader.scan(result)
    if structure["labels_inside_instructions"]:
        raise ValueError("In-game menu alignment broke label targets")
    return result, aligned, edits


def fit_choice_windows(decoded, member, records, entries, encoder, reader):
    """Leave one spare text cell so explicit newlines cannot double-wrap."""
    _, structure = reader.scan(decoded)
    instructions = structure["instructions"]
    output, changes = bytearray(decoded), []
    for index, instruction in enumerate(instructions):
        at = instruction["start"]
        if instruction["opcode"] != 0x82 or decoded[at + 9] != 0:
            continue
        following = instructions[index + 1:index + 20]
        conditions = 0
        while conditions < len(following) and following[conditions]["opcode"] == 0x4A:
            conditions += 1
        if (conditions >= len(following) or following[conditions]["opcode"] != 0x72 or
                decoded[following[conditions]["start"] + 1] != 1):
            continue
        cursor = conditions + 1
        while cursor < len(following) and following[cursor]["opcode"] == 0x70:
            cursor += 1
        if (cursor == conditions + 1 or cursor + 1 >= len(following) or
                following[cursor]["opcode"] != 0x72 or
                decoded[following[cursor]["start"] + 1] != 0 or
                following[cursor + 1]["opcode"] != 0xAA):
            continue
        selector = following[cursor + 1]
        selected = [r for r in records if at < r["start"] < selector["start"]]
        if not selected or any(entries[r["id"]]["translation"] in ("", "@keep") for r in selected):
            continue
        width = int.from_bytes(decoded[at + 5:at + 7], "big")
        required = max(len(encoder.encode(entries[r["id"]]["translation"])) * 8 for r in selected) + 48
        delta = max(0, required - width)
        if not delta:
            continue
        x = int.from_bytes(decoded[at + 1:at + 3], "big")
        y = int.from_bytes(decoded[at + 3:at + 5], "big")
        if x + width + delta > 640:
            raise ValueError("Translated choice window exceeds the screen")
        output[at + 5:at + 7] = (width + delta).to_bytes(2, "big")
        right = selector["start"] + 5
        output[right:right + 2] = (int.from_bytes(decoded[right:right + 2], "big") + delta).to_bytes(2, "big")
        # The following background restoration covers the frame's inner width.
        restore = next((i for i in following if i["start"] > selector["start"] and i["opcode"] == 0x12), None)
        if restore:
            p = restore["start"]
            if decoded[p + 1:p + 5] == (x + 8).to_bytes(2, "big") + y.to_bytes(2, "big"):
                output[p + 5:p + 7] = (int.from_bytes(decoded[p + 5:p + 7], "big") + delta).to_bytes(2, "big")
        changes.append(dict(member=member["name"], start=at, original_width=width,
                            width=width + delta, condition_tables=conditions,
                            ids=[r["id"] for r in selected]))
    return bytes(output), changes


def validate_item_text(decoded, member, reader):
    """Keep item descriptions inside the original 208-pixel clearing region."""
    if not member["name"].startswith("TF"):
        return []
    original = bytes.fromhex("3a0f0000b0008c00d00046")
    spans, structure = reader.scan(decoded)
    changes = []
    for instruction in structure["instructions"]:
        start, end = instruction["start"], instruction["end"]
        if decoded[start:end] != original:
            continue
        following = [s for s in spans if s["start"] >= end][:2]
        if len(following) != 2 or any((s["end"] - s["start"]) * 8 > 208 for s in following):
            raise ValueError(f"Item text exceeds 208 pixels: {member['name']} at {start:04X}")
        changes.append(dict(member=member["name"], start=start, x=176, y=140,
                            width=208, height=70))
    return changes
