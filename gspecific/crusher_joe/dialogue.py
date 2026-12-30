"""Crusher Joe DAG dialogue extraction and GKL relocation."""

import hashlib
import re

KEY = 0xD9
MAX_LINE_BYTES = 255
MAX_DAG_BYTES = 65535
BLOCK = re.compile(rb"\{[^{}\r\n]*\r\n.*?\r\n\}", re.S)
LINE = re.compile(rb"([^\r\n]*?)(\\[np])\r\n")
PHYSICAL_LINE = re.compile(rb"([^\r\n]*)\r\n")
TEXT_BLOCK_HEADER = re.compile(rb"\{\d+\s+\\e(?:\\n)?\r\n")
PREFIX = re.compile(rb"(?:\{\d+\s+\\e)?(?:\\M\d+,\d+;_?)?")
SUFFIX = re.compile(rb"\\M\d+,\d+;$")
INLINE_CONTROL = re.compile(rb"\\~\d+,\d+;/?_?\d*|\\n$")
DISPLAY_CONTROL = re.compile(rb"\\(?:[npe]|M\d+,\d+;|~\d+,\d+;/?_?\d*)")


def decode(raw):
    return bytes(byte ^ KEY for byte in raw)


def decode_text(raw):
    # Game-specific horizontal elongation glyph, outside standard CP932.
    return '─'.join(part.decode('cp932', 'backslashreplace') for part in raw.split(b'\x86\xa2'))


def spans(plain):
    result = []
    for block in BLOCK.finditer(plain):
        block_raw = block.group()
        lines = list(LINE.finditer(block_raw))
        if TEXT_BLOCK_HEADER.match(block_raw):
            # Some displayed lines have no trailing \n/\p command.  This
            # includes the long Joe line at CJ_SC01A:00860.
            lines += [line for line in PHYSICAL_LINE.finditer(block_raw)
                      if line.start() and not line.group(1).endswith((b"\\n", b"\\p"))
                      and line.group(1) not in (b"", b"}")]
        for line in sorted(lines, key=lambda item: item.start()):
            value = line.group(1)
            prefix = PREFIX.match(value)
            suffix = SUFFIX.search(value)
            start = block.start() + line.start(1) + prefix.end()
            stop = block.start() + line.start(1) + (suffix.start() if suffix else len(value))
            cursor = start
            for control in INLINE_CONTROL.finditer(plain[start:stop]):
                control_start = start + control.start()
                if cursor < control_start:
                    result.append(("text", cursor, control_start))
                cursor = start + control.end()
            if cursor < stop:
                result.append(("text", cursor, stop))
    if any(result[i][2] > result[i + 1][1] for i in range(len(result) - 1)):
        raise ValueError("Overlapping dialogue spans")
    return result


def gkl_entries(raw):
    count = int.from_bytes(raw[:2], "little")
    pos = 2
    result = []
    while pos < len(raw):
        offset = int.from_bytes(raw[pos:pos + 4], "little")
        end = raw.index(0, pos + 4)
        name = raw[pos + 4:end].decode("ascii")
        result.append((pos, offset, name))
        pos = end + 1
    if len(result) != count + 1:
        raise ValueError("Unexpected GKL count")
    return result


def display_columns(name, original_size):
    """Return observed halfwidth-cell limits for the known screen layouts."""
    if name == "CJ_OPEN.DAG":
        return 56
    if name.startswith("CJ_SC"):
        # CJ_SC15C also contains credits, laid out outside dialogue windows.
        return 57 if name == "CJ_SC15C.DAG" and original_size > 50 else 50
    return None


def display_size(line):
    return len(DISPLAY_CONTROL.sub(b"", line))


def paragraph_segments(name, plain):
    """Find ordinary quoted speech; keep speaker and opening quote outside edits."""
    if not name.startswith("CJ_SC"):
        return []
    result = []
    quote = "「".encode("cp932")
    for block in BLOCK.finditer(plain):
        raw = block.group()
        if not TEXT_BLOCK_HEADER.match(raw):
            continue
        lines = list(PHYSICAL_LINE.finditer(raw))
        first = next((i for i, line in enumerate(lines[1:], 1)
                      if line.group(1).startswith(quote)), None)
        if first is None or first > 2:
            continue
        body = lines[first:]
        pieces = []
        controls = []
        for i, line in enumerate(body):
            value = line.group(1)
            control = b""
            if value.endswith((b"\\n", b"\\p")):
                control, value = value[-2:], value[:-2]
            if i == 0:
                value = value[len(quote):]
            else:
                value = value.lstrip(b" ")
            decoded = decode_text(value)
            if "\\" in decoded or not decoded:
                break
            pieces.append(decoded)
            controls.append(control)
        else:
            if any(control == b"\\p" for control in controls[:-1]):
                continue
            if first == 2 and not lines[1].group(1).endswith(b"\\n"):
                continue
            start = block.start() + body[0].start(1) + len(quote)
            stop = block.start() + body[-1].end(1)
            original = "".join(piece + ("\n" if control == b"\\n" and i < len(pieces)-1 else "")
                               for i, (piece, control) in enumerate(zip(pieces, controls)))
            speaker = (lines[1].group(1)[:-2].decode("cp932", "backslashreplace")
                       if first == 2 else "")
            result.append(dict(id=f"{start:05X}", start=start, end=stop,
                               original_hex=plain[start:stop].hex(), original=original,
                               speaker=speaker, end_control=controls[-1].decode("ascii"),
                               max_rows=len(body)))
    return result


def paragraph_payload(translation, source, encoder):
    """Encode a paragraph, allowing the engine to wrap at the quoted indent."""
    if any(char in translation for char in ("\x00", "\r", "\\", "}")):
        raise ValueError(f"Paragraph contains script control bytes: {source['id']}")
    parts = translation.split("\n")
    if any(not part for part in parts):
        raise ValueError(f"Empty manual dialogue line: {source['id']}")
    rows, columns = 1, 2  # Fixed opening quote occupies one fullwidth cell.
    encoded = []
    for index, part in enumerate(parts):
        if index:
            rows, columns = rows + 1, 0
        piece = bytearray()
        for char in part:
            capacity = 50 if rows == 1 else 48
            # The engine already supplies quoted continuation indentation.
            # Do not emit a space at the start of a new display row, including
            # one reached immediately after the previous row filled exactly.
            if char in (' ', '\u3000', '_') and (
                    (rows > 1 and columns == 0)
                    or columns + (2 if char == '\u3000' else 1) >= capacity):
                continue
            glyph = bytes(encoder(char))
            if not glyph or any(byte in glyph for byte in (0, 10, 13)):
                raise ValueError(f"Invalid encoded glyph: {source['id']}")
            width = len(glyph)
            capacity = 50 if rows == 1 else 48
            if columns + width > capacity:
                if char in (' ', '\u3000', '_'):
                    continue
                rows, columns = rows + 1, 0
            columns += width
            piece.extend(glyph)
        encoded.append(bytes(piece))
    if rows > source["max_rows"]:
        raise ValueError(f"Paragraph exceeds {source['max_rows']} display rows: {source['id']}")
    payload = b"\\n\r\n".join(encoded) + source["end_control"].encode("ascii")
    if any(len(line) > MAX_LINE_BYTES - 2 for line in payload.split(b"\r\n")):
        raise ValueError(f"Paragraph exceeds line buffer: {source['id']}")
    return payload


def documents(name, dag, gkl):
    plain = decode(dag)
    segments = spans(plain)
    if name.upper() in ("CJ_OPEN.DAG", "CJ_SC15C.DAG"):
        # Static title credits have no trailing dialogue commands.
        for block in BLOCK.finditer(plain):
            raw = block.group()
            if raw.startswith(b"{10\r\n"):
                for line in PHYSICAL_LINE.finditer(raw):
                    if line.start() and line.group(1):
                        segments.append(("title-credit", block.start()+line.start(1),
                                         block.start()+line.end(1)))
    if name.upper() == "CJ_OPEN.DAG":
        # Limit extraction to the Title section; preserve branch targets and quotes.
        title_start = plain.index(b":Title\r\n")
        title_end = plain.index(b":DemoStart\r\n", title_start)
        for match in re.finditer(rb'"([^"\r\n]*)"', plain[title_start:title_end]):
            segments.append(("title-menu", title_start+match.start(1),
                             title_start+match.end(1)))
        segments.sort(key=lambda item: item[1])
    for command in re.finditer(rb'\t(?:f?menu)\t[^\r\n]*(?:\r\n\t\t[^\r\n]*)*', plain):
        for match in re.finditer(rb'"([^"\r\n]*)"', command.group()):
            if not any(value >= 128 for value in match.group(1)):
                continue
            start, stop = command.start()+match.start(1), command.start()+match.end(1)
            if not any(a == start and b == stop for _, a, b in segments):
                segments.append(('menu', start, stop))
    segments.sort(key=lambda item: item[1])
    # Inline window text. Treat SJIS trail bytes such as 0x7D as glyph bytes,
    # rather than mistaking them for the closing brace.
    sjis_atom = rb'(?:[\x81-\x9f\xe0-\xfc][\x40-\xfc]|[^{}\r\n\x81-\x9f\xe0-\xfc])'
    # \e clears the window, but append-only messages can omit it.
    for match in re.finditer(rb'\{\d+\s+(?:\\e)?('+sjis_atom+rb'*)\}', plain):
        value = match.group(1)
        if value.startswith(b'\\M') or value.endswith((b'\\c', b'\\t')) or b'\\~' in value:
            cursor = match.start(1)
            for control in re.finditer(rb'\\(?:M\d+,\d+;|~[A-Za-z0-9_]+,\d+;|[ncpte])', value):
                stop = match.start(1)+control.start()
                text = plain[cursor:stop]
                if any(v>=128 for v in text) and not any(a<stop and cursor<b for _,a,b in segments):
                    segments.append(('inline-message',cursor,stop))
                cursor=match.start(1)+control.end()
            stop=match.end(1)
            if any(v>=128 for v in plain[cursor:stop]) and not any(a<stop and cursor<b for _,a,b in segments):
                segments.append(('inline-message',cursor,stop))
            continue
        suffix = 2 if value.endswith((b'\\n', b'\\p')) else 0
        text = value[:-suffix] if suffix else value
        if not text or b'\\' in text or not any(v >= 128 for v in text):
            continue
        start,stop=match.start(1),match.end(1)-suffix
        if not any(a < stop and start < b for _,a,b in segments):
            segments.append(('inline-text',start,stop))
    # Mission title cards close with \p} on one line, unlike dialogue blocks.
    title_atom = rb'(?:[\x81-\x9f\xe0-\xfc][\x40-\xfc]|[^{}\x81-\x9f\xe0-\xfc])'
    for match in re.finditer(rb'\{\d+\s+\\e\r\n('+title_atom+rb'*?)\\p\}', plain):
        for line in PHYSICAL_LINE.finditer(match.group(1)):
            start, stop = match.start(1)+line.start(1), match.start(1)+line.end(1)
            if line.group(1) and not any(a < stop and start < b for _, a, b in segments):
                segments.append(('mission-title', start, stop))
    segments.sort(key=lambda item: item[1])
    paragraphs = paragraph_segments(name, plain)
    labels = gkl_entries(gkl)
    if any(offset >= len(dag) for _, offset, _ in labels):
        raise ValueError("GKL offset outside DAG")
    if any(start <= offset < stop for _, start, stop in segments for _, offset, _ in labels):
        raise ValueError("GKL label inside dialogue")
    if any(row["start"] <= offset < row["end"] for row in paragraphs for _, offset, _ in labels):
        raise ValueError("GKL label inside paragraph")
    info = dict(format="crusher-joe-dag-info-v2", file=name,
                dag_sha256=hashlib.sha256(dag).hexdigest(),
                gkl_sha256=hashlib.sha256(gkl).hexdigest(),
                spans=[dict(id=f"{start:05X}", kind=kind, start=start, end=stop,
                            original_hex=plain[start:stop].hex())
                       for kind, start, stop in segments],
                paragraphs=[{key: value for key, value in row.items() if key != "original"}
                            for row in paragraphs])
    lang_entries = []
    for row in info["spans"]:
        start, stop = row["start"], row["end"]
        if any(group["start"] < stop and start < group["end"] for group in paragraphs):
            continue
        line_start = plain.rfind(b"\r\n", 0, start) + 2
        line_end = plain.find(b"\r\n", stop)
        if line_end < 0:
            raise ValueError("Unterminated dialogue line")
        room = MAX_LINE_BYTES - (line_end - line_start - (stop - start))
        if room < 0:
            raise ValueError("Original dialogue line exceeds buffer")
        limits = dict(max_bytes=room)
        columns = display_columns(name, stop - start)
        if columns is not None:
            original_display = display_size(plain[start:stop])
            fixed = display_size(plain[line_start:line_end]) - original_display
            limits["max_columns"] = max(columns, display_size(plain[line_start:line_end])) - fixed
            if limits["max_columns"] < original_display:
                raise ValueError(f"Original line exceeds display width: {name}:{row['id']}")
        lang_entries.append(dict(id=row["id"], kind=row["kind"],
                                original=decode_text(bytes.fromhex(row["original_hex"])),
                                translation="", limits=limits))
        if row["kind"] == "title-menu":
            limits["max_columns"] = 16
        elif row["kind"] == "menu":
            limits["max_columns"] = stop-start
        elif row["kind"] == "mission-title":
            limits["max_columns"] = 22
    lang = dict(format="crusher-joe-dag-lang-v2", source_info=name + "_info.json",
                paragraphs=[dict(id=row["id"], speaker=row["speaker"], quote="「",
                                 original=row["original"], translation="",
                                 limits=dict(max_rows=row["max_rows"], first_columns=50,
                                             continuation_columns=48, max_line_bytes=MAX_LINE_BYTES))
                            for row in paragraphs], entries=lang_entries)
    return info, lang


def rebuild(name, dag, gkl, info, lang, encoder=None):
    expected_info, expected_lang = documents(name, dag, gkl)
    if info != expected_info or lang.get("format") != expected_lang["format"] or lang.get("source_info") != expected_lang["source_info"]:
        raise ValueError("Source metadata changed")
    entries = lang.get("entries")
    if not isinstance(entries, list) or len(entries) != len(expected_lang["entries"]):
        raise ValueError("Language entries changed")
    paragraphs = lang.get("paragraphs")
    if not isinstance(paragraphs, list) or len(paragraphs) != len(expected_lang["paragraphs"]):
        raise ValueError("Dialogue paragraphs changed")
    encoder = encoder or (lambda text: text.encode("cp932"))
    source_spans = {row["id"]: row for row in info["spans"]}
    legacy_edits = []
    for row, expected in zip(entries, expected_lang["entries"]):
        source = source_spans[expected["id"]]
        if not isinstance(row, dict) or not isinstance(row.get("translation"), str) or dict(row, translation="") != expected:
            raise ValueError(f"Invalid language entry: {source['id']}")
        if row["translation"] in ("", "@keep"):
            continue
        payload = bytes(encoder(row["translation"]))
        if len(payload) > expected["limits"]["max_bytes"]:
            raise ValueError(f"Translation exceeds line buffer: {source['id']}")
        if "max_columns" in expected["limits"] and len(payload) > expected["limits"]["max_columns"]:
            raise ValueError(f"Translation exceeds display width: {source['id']}")
        if (any(char in row["translation"] for char in ("\x00", "\r", "\n", "\\", "}"))
                or any(byte in payload for byte in (0, 10, 13))):
            raise ValueError(f"Translation contains script control bytes: {source['id']}")
        legacy_edits.append((source["start"], source["end"], payload))
    paragraph_edits = []
    for row, expected, source in zip(paragraphs, expected_lang["paragraphs"], info["paragraphs"]):
        if not isinstance(row, dict) or not isinstance(row.get("translation"), str) or dict(row, translation="") != expected:
            raise ValueError(f"Invalid dialogue paragraph: {source['id']}")
        if row["translation"] in ("", "@keep"):
            continue
        payload = paragraph_payload(row["translation"], source, encoder)
        paragraph_edits.append((source["start"], source["end"], payload))
    edits = sorted(legacy_edits + paragraph_edits)
    if any(edits[i][1] > edits[i + 1][0] for i in range(len(edits) - 1)):
        raise ValueError("Overlapping dialogue edits")
    plain = decode(dag)
    output = bytearray()
    cursor = 0
    for start, stop, payload in edits:
        output.extend(plain[cursor:start])
        output.extend(payload)
        cursor = stop
    output.extend(plain[cursor:])
    touched_lines = set()
    for start, stop, _ in legacy_edits:
        line_start = plain.rfind(b"\r\n", 0, start) + 2
        line_end = plain.find(b"\r\n", stop)
        touched_lines.add((line_start, line_end))
    for line_start, line_end in touched_lines:
        delta = sum(len(payload) - (stop - start) for start, stop, payload in legacy_edits
                    if line_start <= start and stop <= line_end)
        if line_end - line_start + delta > MAX_LINE_BYTES:
            raise ValueError(f"Dialogue line exceeds {MAX_LINE_BYTES} bytes at {line_start:X}")
        original_spans = [source for source in info["spans"]
                          if line_start <= source["start"] and source["end"] <= line_end]
        if original_spans:
            columns = max((display_columns(name, source["end"] - source["start"])
                           or 0 for source in original_spans), default=0)
            if columns:
                edited_line = bytearray(plain[line_start:line_end])
                for start, stop, payload in reversed(legacy_edits):
                    if line_start <= start and stop <= line_end:
                        edited_line[start - line_start:stop - line_start] = payload
                if display_size(bytes(edited_line)) > columns:
                    raise ValueError(f"Dialogue line exceeds {columns} display columns at {line_start:X}")
    for start, stop, payload in paragraph_edits:
        line_start = plain.rfind(b"\r\n", 0, start) + 2
        line_end = plain.find(b"\r\n", stop)
        replacement = plain[line_start:start] + payload + plain[stop:line_end]
        if any(len(line) > MAX_LINE_BYTES for line in replacement.split(b"\r\n")):
            raise ValueError(f"Paragraph line exceeds {MAX_LINE_BYTES} bytes at {start:X}")
    if len(output) > MAX_DAG_BYTES:
        raise ValueError("DAG exceeds conservative 64 KiB limit")
    relocated = bytearray(gkl)
    for pos, offset, _ in gkl_entries(gkl):
        delta = sum(len(payload) - (stop - start) for start, stop, payload in edits if stop <= offset)
        relocated[pos:pos + 4] = (offset + delta).to_bytes(4, "little")
    return decode(output), bytes(relocated)
