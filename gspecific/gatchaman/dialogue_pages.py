"""Editable dialogue blocks and command-aware wrapping for Gatchaman."""
import hashlib
import re
import struct
from .dialogue import ADDRESS_OPS, parse_script


def groups(raw):
    records = parse_script(raw)
    targets = {r.args[-1]*2 for r in records if r.opcode in ADDRESS_OPS}
    result = []
    i = 0
    while i < len(records):
        start = i
        if records[i].opcode is None:
            while (i+2 < len(records) and records[i+1].opcode == 0x3b
                   and records[i+2].opcode is None
                   and records[i+1].start not in targets
                   and records[i+2].start not in targets):
                i += 2
            result.append(records[start:i+1])
        i += 1
    return records, result


def merge_text(parts):
    # Existing rows are words/phrases; joining must not collapse word boundaries.
    text = ' '.join(p.strip(' \u3000_') for p in parts)
    text = re.sub(r'[ \u3000]+', ' ', text)
    text = re.sub(r' +([.,!?」』）)])', r'\1', text)
    text = re.sub(r'([「『（(]) +', r'\1', text)
    # Keep the user's punctuation-spacing convention.
    return re.sub(r'(?<=[.,]) +', '', text)


def blocks_document(name, raw, entries, baseline=None):
    _, runs = groups(raw)
    by_id = {e['id']: e for e in entries}
    blocks = []
    restored = 0
    for run in runs:
        rows = [by_id[r.id] for r in run if r.opcode is None]
        if any(e['translation'] in ('', '@keep') for e in rows):
            continue
        text = merge_text([e['translation'] for e in rows])
        if not text:
            continue
        if baseline and all(e['id'] in baseline for e in rows):
            candidate = merge_text([baseline[e['id']] for e in rows])
            if re.sub(r'\s', '', candidate) == re.sub(r'\s', '', text):
                restored += candidate != text
                text = candidate
        blocks.append(dict(id=rows[0]['id'], entry_ids=[e['id'] for e in rows],
                           source_translations=[e['translation'] for e in rows],
                           translation=text))
    return dict(format='gaccha-dialogue-pages-v1', source=name,
                source_sha256=hashlib.sha256(raw).hexdigest(), blocks=blocks,
                spacing_restored_from_history=restored)


def wrap(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError('Dialogue block must contain text')
    if any(ord(c)<32 and c!='\n' for c in text):
        raise ValueError('Unsupported control character in dialogue block')
    first_quote = next((char for char in text if char in '「『」』'), None)
    # A closing marker first means the quotation started in a prior block.
    quote_depth = 1 if first_quote in ('」', '』') else 0
    lines = []
    for paragraph in text.split('\n'):
        remaining = paragraph.strip(' \u3000_')
        if not remaining:
            raise ValueError('Blank manual line is not supported')
        while remaining:
            indent = ' ' if quote_depth else ''
            capacity = 18-len(indent)
            if len(remaining) <= capacity:
                line, remaining = remaining, ''
            else:
                candidates = [i for i in range(1, capacity+1)
                              if remaining[i] == ' ' or remaining[i-1] in '.,!?。！？」』)）']
                cut = max(candidates, default=0)
                if cut <= 0:
                    cut = capacity
                line, remaining = remaining[:cut].rstrip(), remaining[cut:].lstrip()
            lines.append(indent+line)
            for char in line:
                if char in '「『': quote_depth += 1
                elif char in '」』': quote_depth = max(0, quote_depth-1)
    return lines


def rebuild_pages(raw, entries, document, encode):
    expected = blocks_document(document.get('source'), raw, entries)
    if (document.get('format') != expected['format']
            or document.get('source_sha256') != expected['source_sha256']):
        raise ValueError('Dialogue page source metadata differs')
    incoming = document.get('blocks')
    if not isinstance(incoming, list) or len(incoming) != len(expected['blocks']):
        raise ValueError('Dialogue page block count differs')
    blocks = {}
    for old, new in zip(expected['blocks'], incoming):
        for key in ('id', 'entry_ids', 'source_translations'):
            if new.get(key) != old[key]:
                raise ValueError(f'Dialogue pages stale or IDs modified: {old["id"]}')
        blocks[old['id']] = new['translation']
    records, runs = groups(raw)
    by_start = {run[0].start: run for run in runs if run[0].id in blocks}
    translations = {e['id']: e['translation'] for e in entries}
    offsets = {}; pieces = []; size = 0; i = 0; segments = []; reports = []
    old_breaks = new_breaks = 0
    while i < len(records):
        record = records[i]
        offsets[record.start] = size
        if record.start in by_start:
            run = by_start[record.start]
            if blocks[record.id] == '@keep':
                for consumed in run:
                    offsets[consumed.start] = size
                    part = bytearray(raw[consumed.start:consumed.end])
                    pieces.append((consumed, part)); size += len(part)
                i += len(run)
                continue
            lines = wrap(blocks[record.id])
            body = bytearray()
            for n, line in enumerate(lines):
                if n:
                    # Every full 18-cell line already wraps automatically.
                    # Page transition after four rows: use existing opcode 38 semantics.
                    if n % 4 == 0:
                        if len(lines[n-1]) < 18:
                            body.extend(struct.pack('<2H', 0, 0x38))
                    elif len(lines[n-1]) < 18:
                        body.extend(struct.pack('<2H', 0, 0x3b)); new_breaks += 1
                body.extend(encode(line))
            for consumed in run:
                offsets[consumed.start] = size
            old_breaks += sum(r.opcode == 0x3b for r in run)
            segments.append(dict(id=record.id, start=size, end=size+len(body),
                                 payload_sha256=hashlib.sha256(body).hexdigest()))
            reports.append(dict(id=record.id, original_lines=(len(run)+1)//2,
                                lines=lines, pages=(len(lines)+3)//4))
            pieces.append((record, body)); size += len(body); i += len(run)
            continue
        piece = raw[record.start:record.end]
        text = translations.get(record.id) if record.text is not None else None
        if text not in (None, '', '@keep'):
            encoded = encode(text)
            if not encoded or (record.opcode in (0x20,0x68) and len(encoded)>30):
                raise ValueError(f'Invalid name/choice or empty text: {record.id}')
            left=record.text_start-record.start; right=record.text_end-record.start
            piece=piece[:left]+encoded+piece[right:]
        pieces.append((record,bytearray(piece))); size+=len(piece); i+=1
    if size > 32000:
        raise ValueError('Reflowed scenario exceeds the 32000-byte buffer')
    for record,piece in pieces:
        if record.opcode in ADDRESS_OPS:
            struct.pack_into('<H',piece,4+2*(len(record.args)-1),offsets[record.args[-1]*2]//2)
    output=b''.join(bytes(p) for _,p in pieces)
    parsed=parse_script(output,decode_text=False)
    actual={r.start:r for r in parsed}
    # Every original non-layout command survives in order and with identical arguments,
    # except address arguments which must point to their relocated original targets.
    for record,piece in pieces:
        if record.opcode is None: continue
        new=actual[offsets[record.start]]
        if new.opcode != record.opcode:
            raise ValueError('Preserved command opcode changed')
        wanted=(record.args[:-1]+(offsets[record.args[-1]*2]//2,)
                if record.opcode in ADDRESS_OPS else record.args)
        if new.args != wanted or output[new.start:new.end] != bytes(piece):
            raise ValueError('Preserved command arguments or bytes changed')
    return output, dict(segments=segments, warnings=[],
                        static_addresses=sum(r.opcode in ADDRESS_OPS for r in records),
                        dialogue_layout=reports, old_linebreaks=old_breaks,
                        new_linebreaks=new_breaks)
