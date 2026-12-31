"""CD-only caption branches that preserve the native voice playback sequence."""

from gspecific.raidy.scripts import map_offset, relocate_script


def caption_text(body):
    """Keep text/control bytes, removing only explicit input waits (control 02)."""
    output = bytearray()
    position = 0
    strings = []
    cleared = False
    while position < len(body):
        if body[position] != 0x70:
            raise ValueError("Voice subtitle block contains a non-text instruction")
        output.append(0x70)
        position += 1
        while True:
            value = body[position]
            position += 1
            if value == 0xFF:
                end = body.index(0, position)
                strings.append(body[position:end])
                output.append(0xFF)
                output.extend(body[position:end + 1])
                position = end + 1
            elif value == 2:
                continue
            elif value < 13:
                # One voiced line spans two original text commands (C029).
                # Keep both captions visible instead of clearing the first.
                output.append(6 if value == 3 and cleared else value)
                if value == 3:
                    cleared = True
                size = 1 if value in (1, 4, 7, 8, 11, 12) else 3 if value in (9, 10) else 0
                output.extend(body[position:position + size])
                position += size
                if value == 0:
                    break
            else:
                # The text engine stops before the next VM opcode.
                position -= 1
                break
    return bytes(output), strings


def add_voice_captions(decoded, member, text_replacements, reader):
    branches = member.get("voice_text_branches", [])
    if not branches:
        return decoded, []
    table_size = int.from_bytes(decoded[:2], "big")
    count = table_size // 2 - 1
    new_table_size = table_size + len(branches) * 2
    edits, captions, plans = [], [], []
    for index, branch in enumerate(branches):
        label = count + index
        start = table_size + int.from_bytes(decoded[2 + branch["text_label"] * 2:4 + branch["text_label"] * 2], "big")
        end = table_size + int.from_bytes(decoded[2 + branch["end_label"] * 2:4 + branch["end_label"] * 2], "big")
        preview, strings = caption_text(decoded[start:end])
        at = map_offset(branch["jump_operand_start"] - 2, text_replacements)
        prepare_at = at - 7
        audio_prepare = b"\x66" + branch["voice"].encode("ascii") + b"\x00\x00"
        expected = audio_prepare + b"\x67\x28" + branch["end_label"].to_bytes(2, "big")
        if decoded[prepare_at:at + 4] != expected:
            raise ValueError("Voice preparation/playback pattern differs from metadata")
        # Fast paint, restore normal text speed, stream audio with captions on
        # screen, then use the native input wait before continuing the scene.
        # Keep preparation (66) immediately beside playback (67), as in the
        # original: drawing text must not run between audio initialization and
        # streaming or touch any preloaded audio / driver state.
        caption = (b"\x72\x01" + preview + b"\x72\x00" + audio_prepare +
                   b"\x67\x70\x02\x00\x28" + branch["end_label"].to_bytes(2, "big"))
        captions.append(caption)
        edits.append((prepare_at, at + 4, b"\x28" + label.to_bytes(2, "big")))
        plans.append(dict(voice=branch["voice"], label=label,
                          original_text_label=branch["text_label"], end_label=branch["end_label"],
                          native_audio_sequence_hex=(audio_prepare + b"\x67").hex(),
                          caption_strings=[text.hex() for text in strings]))
    routed = relocate_script(decoded, edits, text_only=False)
    original_code = routed[table_size:]
    table = bytearray(routed[:table_size])
    table[:2] = new_table_size.to_bytes(2, "big")
    cursor = len(original_code)
    for caption in captions:
        table.extend(cursor.to_bytes(2, "big"))
        cursor += len(caption)
    result = bytes(table) + original_code + b"".join(captions)
    if len(result) + 7 > 65535:
        raise ValueError(f"CD captions exceed script size limit: {member['name']}")
    spans, structure = reader.scan(result)
    if structure["labels_inside_instructions"]:
        raise ValueError("Caption branch labels do not point to instructions")
    # Validate each appended path: render text -> play voice -> input -> resume.
    by_start = {i["start"]: i for i in structure["instructions"]}
    for plan, caption in zip(plans, captions):
        at = new_table_size + structure["pointers"][plan["label"]]
        if result[at:at + len(caption)] != caption:
            raise ValueError("Caption entry-point verification failed")
        voice_at = at + len(caption) - 7
        if result[voice_at:voice_at + 7] != b"\x67\x70\x02\x00\x28" + plan["end_label"].to_bytes(2, "big"):
            raise ValueError("Caption playback/input order is invalid")
        if voice_at not in by_start:
            raise ValueError("Voice playback is not on an instruction boundary")
        if result[voice_at - 7:voice_at + 1].hex() != plan["native_audio_sequence_hex"]:
            raise ValueError("Native audio preparation/playback sequence was interrupted")
        plan["new_start"] = at
    return result, plans
