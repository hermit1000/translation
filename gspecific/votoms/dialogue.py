"""Votoms text extraction with byte-exact source spans."""
import hashlib
import re


FORMAT = 'votoms-lang-v1'
INFO_FORMAT = 'votoms-info-v1'
INLINE = {'MPN', 'MNO', 'BTM'}
COMMAND = re.compile(r'@([A-Z]+)([0-9#!,+-]*);?')
LABEL = re.compile(r'\[(\d+)\]')


def extract_dat(text):
    spans = []
    start = None
    parts = []
    label = None
    command_name = None
    i = 0

    def flush(end):
        nonlocal start, parts
        if start is not None:
            spans.append((start, end, 'dialogue', label, parts))
        start, parts = None, []

    while i < len(text):
        match = LABEL.match(text, i)
        if match:
            flush(i)
            label = int(match[1])
            i = match.end()
            continue
        match = COMMAND.match(text, i)
        if match:
            command_name = match[1]
            if start is not None and command_name in INLINE:
                parts.append({'command': match[0]})
            else:
                flush(i)
            i = match.end()
            continue
        if text[i] == '$':
            flush(i)
            end = text.find('$', i + 1)
            if end < 0:
                raise ValueError(f'Unclosed choice at character {i}')
            if command_name not in {'MST', 'MENU'}:
                raise ValueError(f'Unexpected string argument for {command_name}')
            spans.append((i + 1, end, 'choice', label, [{'text': text[i + 1:end]}]))
            i = end + 1
            continue
        speaker_open = text.startswith('<［', i)
        speaker_close = text[i] == '>' and i > 0 and text[i - 1] == '］'
        if ord(text[i]) >= 128 or speaker_open or speaker_close or (start is not None and text[i] == ' '):
            if start is None:
                start = i
            if parts and 'text' in parts[-1]:
                parts[-1]['text'] += text[i]
            else:
                parts.append({'text': text[i]})
        else:
            flush(i)
        i += 1
    flush(i)
    return spans


def extract_tx(text):
    if not text.endswith('\x1a'):
        raise ValueError('TX is missing DOS EOF')
    spans = []
    for match in re.finditer(r'[^\u3000\x1a](?:(?!\u3000{2,}|\x1a).)*', text):
        start, end = match.span()
        value = text[start:end].rstrip(' \u3000\r\n')
        if value:
            spans.append((start, start + len(value), 'description', None, [{'text': value}]))
    return spans


def restore_original(entry, metadata):
    value = entry['original']
    for index, command in enumerate(metadata['commands']):
        value = value.replace('{' + str(index) + '}', command)
    return value.encode('cp932')


def create_documents(name, raw):
    text = raw.decode('cp932')
    if text.encode('cp932') != raw:
        raise ValueError(f'CP932 round-trip failed: {name}')
    if name.endswith('.DAT'):
        if not text.startswith('[000]'):
            raise ValueError(f'Not a Votoms dialogue script: {name}')
        spans = extract_dat(text)
        resource = 'script'
    elif name.endswith('.TX'):
        spans = extract_tx(text)
        resource = 'description'
    else:
        raise ValueError(name)
    covered = bytearray(len(text))
    for start, end, *_ in spans:
        covered[start:end] = b'\x01' * (end - start)
    if any(ord(char) >= 128 and not char.isspace() and not covered[i]
           for i, char in enumerate(text)):
        raise ValueError(f'Unextracted Japanese text: {name}')
    offsets = [0]
    for char in text:
        offsets.append(offsets[-1] + len(char.encode('cp932')))
    entries, metadata = [], []
    for start, end, kind, label, parts in spans:
        commands = []
        original = ''
        for part in parts:
            if 'text' in part:
                original += part['text']
            else:
                original += '{' + str(len(commands)) + '}'
                commands.append(part['command'])
        entry_id = f'{kind}:{len(entries):05d}'
        entry = dict(id=entry_id, kind=kind, original=original, translation='')
        if kind == 'choice':
            entry['limits'] = {'max_characters': 16}
        if label is not None:
            entry['label'] = label
        record = dict(id=entry_id, start=offsets[start], end=offsets[end],
                      original_hex=raw[offsets[start]:offsets[end]].hex(), commands=commands)
        if restore_original(entry, record) != raw[record['start']:record['end']]:
            raise ValueError(f'Entry round-trip failed: {name}:{entry_id}')
        entries.append(entry)
        metadata.append(record)
    rebuilt = bytearray()
    previous = 0
    for entry, record in zip(entries, metadata):
        if record['start'] < previous:
            raise ValueError(f'Overlapping entries: {name}')
        rebuilt.extend(raw[previous:record['start']])
        rebuilt.extend(restore_original(entry, record))
        previous = record['end']
    rebuilt.extend(raw[previous:])
    if rebuilt != raw:
        raise ValueError(f'File round-trip failed: {name}')
    info = dict(format=INFO_FORMAT, source=name, encoding='cp932', size=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(), end_convention='exclusive', entries=metadata)
    lang = dict(format=FORMAT, source_info=name + '_info.json', resource=resource,
                entries=entries)
    if resource == 'script':
        lang['limits'] = {'max_file_bytes': 32000}
    return info, lang
