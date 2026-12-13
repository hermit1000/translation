"""External glyph codecs, name spellings and NUL padding shared by text tools."""

import re
from functools import lru_cache


def decode_words(data, words, table):
    inverse = {}
    for word, code in words.items():
        inverse.setdefault(bytes.fromhex(code), []).append(word)
    if b"" in inverse:
        raise ValueError("Empty custom-word byte sequence")
    choices = sorted(inverse, key=len, reverse=True)
    text, expanded, aliases = [], [], []
    position = 0
    count = 0
    while position < len(data):
        match = next((code for code in choices if data.startswith(code, position)), None)
        if match is not None:
            keys = inverse[match]
            word = keys[0]  # same-byte aliases are binary-equivalent
            previous = next((part.split(":", 1)[0] for part in reversed(expanded) if part not in ("|_", "_")), None)
            # The supplied map distinguishes 作 in 工作 from 作 in 作事.
            if previous == "工" and "作:작" in keys:
                word = "作:작"
            if len(keys) > 1:
                aliases.append(dict(code=match.hex().upper(), chosen=word, aliases=keys))
            text.append("{" + word + "}")
            expanded.append(word)
            position += len(match)
            count += 1
            continue
        pair = data[position : position + 2].hex().upper()
        character = table.get_char(pair) if position + 1 < len(data) else None
        if character is not None:
            text.append(character)
            expanded.append(character)
            position += 2
            continue
        character = table.get_char_ascii(f"{data[position]:02X}")
        if character is None:
            raise ValueError(f"Unmapped byte at {position:#x}")
        text.append("|" + character)
        expanded.append("|" + character)
        position += 1
    return "".join(text), "".join(expanded), count, aliases


def encode_words(text, words, table):
    output = bytearray()
    position = 0
    while position < len(text):
        if text[position] == "{":
            end = text.index("}", position + 1)
            output.extend(bytes.fromhex(words[text[position + 1 : end]]))
            position = end + 1
        elif text[position] == "|":
            output.extend(bytes.fromhex(table.get_code_ascii(text[position + 1])))
            position += 2
        else:
            output.extend(bytes.fromhex(table.get_code(text[position])))
            position += 1
    return bytes(output)


def clean_japanese(text):
    text = re.sub(r"(?:\|␀|␀)+$", "", text)
    return re.sub(r"\{([^{}]+)\}", lambda match: match[1], text)


def display_korean(text):
    text = re.sub(r"\{([^{}]+)\}", lambda match: match[1].split(":")[-1], text)
    return text.replace("|", "").replace("_", "").replace("␀", "").replace(" ", "")


def padded(text, count):
    return text + "␀" * (count // 2) + ("|␀" if count % 2 else "")


def compact_encoder(words, table):
    choices = []
    for key, code in words.items():
        visible = key.removeprefix("|")
        if visible and all("가" <= char <= "힣" for char in visible):
            choices.append((visible, "{" + key + "}", len(bytes.fromhex(code))))

    @lru_cache(None)
    def encode(name):
        if not name:
            return "", 0
        candidates = []
        for visible, token, length in choices:
            if name.startswith(visible):
                rest = encode(name[len(visible) :])
                if rest is not None:
                    candidates.append((token + rest[0], length + rest[1]))
        code = table.get_code(name[0])
        rest = encode(name[1:])
        if code is not None and rest is not None:
            candidates.append((name[0] + rest[0], len(bytes.fromhex(code)) + rest[1]))
        return min(candidates, key=lambda value: (value[1], len(value[0]))) if candidates else None

    return encode
