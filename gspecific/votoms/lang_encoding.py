"""Rebuild Votoms DAT scripts and fixed-window TX descriptions from lang JSON."""
from collections import Counter
import hashlib
import re
import unicodedata
import warnings

from gspecific.votoms.dialogue import create_documents


PLACEHOLDER = re.compile(r'\{(\d+)\}')
SPEAKER = re.compile(r'^<［[^］]+］>')
TX_COLUMNS = 16
TX_ROWS = 7
TX_VISIBLE_BYTES = TX_COLUMNS * TX_ROWS * 2
TX_READ_BYTES = 512
DIALOGUE_COLUMNS = 23


def indent_dialogue(text):
    """Align quoted continuation lines, excluding variable-length dialogue."""
    if PLACEHOLDER.search(text):
        return text

    def indent_quote(match):
        output = []
        column = 0
        for char in match[0]:
            if column == DIALOGUE_COLUMNS:
                column = 0
                if char not in (' ', '\u3000', '_'):
                    output.append(' ')
                    column = 1
            output.append(char)
            column += 1
        return ''.join(output)

    return re.sub(r'\u300c[^\u300c\u300d]*\u300d', indent_quote, text)


def encode_character(character, font):
    candidate = '_' if character in (' ', '\u3000') else character
    code = font.get_code(candidate)
    if code is None:
        folded = unicodedata.normalize('NFKC', candidate)
        if len(folded) == 1:
            candidate = folded
            code = font.get_code(candidate)
    if code is None or len(code) != 4:
        raise ValueError(f'Unmapped 2-byte character: {character!r}')
    encoded = bytes.fromhex(code)
    if not (0x81 <= encoded[0] <= 0x9F or 0xE0 <= encoded[0] <= 0xEF):
        raise ValueError(f'Code is not a Shift-JIS lead pair: {character!r} -> {code}')
    if encoded[1] < 0x40 or encoded[1] == 0x7F or encoded[1] > 0xFC:
        raise ValueError(f'Invalid Shift-JIS trail byte: {code}')
    # Verify the actual selected glyph code against the same table.
    if font.get_char(code.upper()) != candidate:
        raise ValueError(f'Font table round-trip failed: {character!r} -> {code}')
    return encoded


def encode_entry(entry, metadata, font):
    text = entry['translation']
    source = entry['original']
    if Counter(PLACEHOLDER.findall(text)) != Counter(PLACEHOLDER.findall(source)):
        raise ValueError(f'Placeholder mismatch: {entry["id"]}')
    source_speaker = SPEAKER.match(source)
    speaker = SPEAKER.match(text)
    if bool(source_speaker) != bool(speaker):
        raise ValueError(f'Speaker output-mode markers changed: {entry["id"]}')
    if entry['kind'] == 'choice' and len(text) > min(16, entry['limits']['max_characters']):
        raise ValueError(f'Choice exceeds 16 character slots: {entry["id"]}')
    if entry['kind'] == 'dialogue':
        text = indent_dialogue(text)
    output = bytearray()
    position = 0
    while position < len(text):
        match = PLACEHOLDER.match(text, position)
        if match:
            index = int(match[1])
            if index >= len(metadata['commands']):
                raise ValueError(f'Unknown placeholder: {match[0]}')
            output.extend(metadata['commands'][index].encode('ascii'))
            position = match.end()
            continue
        char = text[position]
        if char in '\r\n\t\x00\x1a{}':
            raise ValueError(f'Unsupported control or macro in translation: {entry["id"]}')
        if speaker and position in (0, speaker.end() - 1):
            output.extend(char.encode('ascii'))
        else:
            output.extend(encode_character(char, font))
        position += 1
    return bytes(output)


def is_kept(entry):
    return entry['translation'] in ('', '@keep')


def validate_documents(raw, info, lang):
    expected_info, expected_lang = create_documents(info['source'], raw)
    if info != expected_info:
        raise ValueError('Source info differs from regenerated original metadata')
    if lang.get('format') != expected_lang['format'] or lang.get('resource') != expected_lang['resource']:
        raise ValueError('Unexpected language format/resource')
    if lang.get('source_info') != expected_lang['source_info']:
        raise ValueError('Unexpected source_info')
    entries = lang['entries']
    if len(entries) != len(expected_lang['entries']):
        raise ValueError('Missing or extra language entries')
    for entry, expected in zip(entries, expected_lang['entries']):
        if not isinstance(entry.get('translation'), str):
            raise ValueError('Translation must be a string')
        probe = dict(entry, translation='')
        if probe != expected:
            raise ValueError(f'Original/ID/order/limits changed: {entry.get("id")}')
    if lang['resource'] == 'script':
        limit = lang.get('limits', {}).get('max_file_bytes')
        if type(limit) is not int or not 0 < limit <= 32000:
            raise ValueError('Invalid DAT file limit')


def rebuild_dat(raw, info, lang, font):
    output = bytearray()
    segments = []
    previous = 0
    for entry, metadata in zip(lang['entries'], info['entries']):
        start, end = metadata['start'], metadata['end']
        output.extend(raw[previous:start])
        encoded = raw[start:end] if is_kept(entry) else encode_entry(entry, metadata, font)
        position = len(output)
        output.extend(encoded)
        segments.append(dict(id=entry['id'], old_start=start, old_end=end,
                             start=position, end=len(output), payload=encoded))
        previous = end
    output.extend(raw[previous:])
    if len(output) > lang['limits']['max_file_bytes']:
        raise ValueError(f'DAT exceeds file buffer: {len(output)} bytes')
    # Verify every unedited byte sequence at its relocated position, not by a
    # byte-pattern scan that could mistake a glyph trail byte for a command.
    old_position = new_position = 0
    for segment in segments:
        gap = raw[old_position:segment['old_start']]
        if output[new_position:segment['start']] != gap:
            raise ValueError('DAT command/branch bytes changed')
        if output[segment['start']:segment['end']] != segment['payload']:
            raise ValueError('DAT translated payload differs')
        old_position, new_position = segment['old_end'], segment['end']
    if output[new_position:] != raw[old_position:]:
        raise ValueError('DAT trailing commands changed')
    return bytes(output), segments


def rebuild_tx(raw, info, lang, font):
    adjust_line_starts = bool(re.fullmatch(r'[PW].*\.TX', info['source'], re.IGNORECASE))
    pairs = list(zip(lang['entries'], info['entries']))
    if all(is_kept(entry) for entry, _ in pairs):
        return raw, []
    body = [(entry, metadata) for entry, metadata in pairs if metadata['start'] < TX_VISIBLE_BYTES]
    tail = [(entry, metadata) for entry, metadata in pairs if metadata['start'] >= TX_VISIBLE_BYTES]
    if any(metadata['end'] > TX_VISIBLE_BYTES for _, metadata in body):
        raise ValueError('Original TX paragraph crosses the visible window')
    if any(metadata['start'] < TX_READ_BYTES for _, metadata in tail):
        raise ValueError('Unexpected non-body TX text inside the read buffer')
    encoded_body = bytearray()
    segments = []
    space = encode_character(' ', font)
    for entry, metadata in body:
        encoded = (raw[metadata['start']:metadata['end']] if is_kept(entry)
                   else encode_entry(entry, metadata, font))
        position = len(encoded_body)
        if adjust_line_starts and not is_kept(entry):
            cleaned = bytearray()
            for offset in range(0, len(encoded), 2):
                cell = encoded[offset:offset + 2]
                cursor = position + len(cleaned)
                if cursor > 0 and cursor % (TX_COLUMNS * 2) == 0 and cell == space:
                    continue
                cleaned.extend(cell)
            encoded = bytes(cleaned)
        encoded_body.extend(encoded)
        segments.append(dict(id=entry['id'], start=position, end=len(encoded_body), payload=encoded))
    if len(encoded_body) > TX_VISIBLE_BYTES:
        raise ValueError(f'TX description exceeds 16x7 cells: {len(encoded_body) // 2}/112')
    punctuation = {encode_character(char, font): char for char in ('.', ',')}
    for offset in range(TX_COLUMNS * 2, len(encoded_body), TX_COLUMNS * 2):
        mark = punctuation.get(bytes(encoded_body[offset:offset + 2]))
        if adjust_line_starts and mark is not None:
            entry_id = next(segment['id'] for segment in segments
                            if segment['start'] <= offset < segment['end'])
            warnings.warn(f'{info["source"]}: {entry_id}: line {offset // (TX_COLUMNS * 2) + 1} '
                          f'starts with {mark!r} (cell {offset // 2 + 1}); review line wrapping',
                          UserWarning, stacklevel=2)
    output = bytearray(encoded_body)
    output.extend(space * ((TX_VISIBLE_BYTES - len(output)) // 2))
    output.extend(raw[TX_VISIBLE_BYTES:])
    # Names at the end of TX are outside the game's 512-byte read buffer.
    # Preserve the intervening padding; their own tail may grow or shrink.
    delta = 0
    for entry, metadata in tail:
        encoded = (raw[metadata['start']:metadata['end']] if is_kept(entry)
                   else encode_entry(entry, metadata, font))
        start, end = metadata['start'] + delta, metadata['end'] + delta
        output[start:end] = encoded
        segments.append(dict(id=entry['id'], start=start, end=start + len(encoded), payload=encoded))
        delta += len(encoded) - (metadata['end'] - metadata['start'])
    if output[-1:] != b'\x1a' or output[TX_VISIBLE_BYTES:TX_READ_BYTES] != raw[TX_VISIBLE_BYTES:TX_READ_BYTES]:
        raise ValueError('TX padding/read-buffer boundary or EOF changed')
    for segment in segments:
        if output[segment['start']:segment['end']] != segment['payload']:
            raise ValueError('TX payload verification failed')
    return bytes(output), segments


def rebuild(raw, info, lang, font):
    validate_documents(raw, info, lang)
    if lang['resource'] == 'script':
        output, segments = rebuild_dat(raw, info, lang, font)
    else:
        output, segments = rebuild_tx(raw, info, lang, font)
    report = dict(file=info['source'], source_bytes=len(raw), output_bytes=len(output),
                  source_sha256=hashlib.sha256(raw).hexdigest(),
                  output_sha256=hashlib.sha256(output).hexdigest(), entries=len(lang['entries']),
                  translated=sum(not is_kept(e) for e in lang['entries']),
                  preserved=sum(is_kept(e) for e in lang['entries']),
                  segments=[{k: v for k, v in s.items() if k != 'payload'} |
                            {'payload_sha256': hashlib.sha256(s['payload']).hexdigest()} for s in segments])
    if lang['resource'] == 'description':
        report.update(columns=TX_COLUMNS, rows=TX_ROWS, visible_bytes=TX_VISIBLE_BYTES,
                      paragraph_layout='packed consecutively; automatic wrap every 16 fullwidth glyphs',
                      strip_line_start_spaces=bool(re.fullmatch(r'[PW].*\.TX', info['source'], re.IGNORECASE)))
    return output, report
