"""Font-table encoding, source validation and Gatchaman lang reconstruction."""
import hashlib
from pathlib import Path
import re
import unicodedata

from gspecific.gatchaman.dialogue import ADDRESS_OPS, decode_jis, parse_script, rebuild_script
from gspecific.gatchaman.prepare_scripts import battle_documents, scenario_documents


LANG_FORMATS = {'gaccha-sc-lang-v1', 'gaccha-battle-lang-v1', 'gaccha-fixed-names-lang-v1'}


def sjis_to_jis(pair):
    if len(pair) != 2:
        raise ValueError('A glyph must have a two-byte Shift-JIS code')
    lead, trail = pair
    if not (0x81 <= lead <= 0x9f or 0xe0 <= lead <= 0xef):
        raise ValueError(f'Invalid Shift-JIS lead byte: {pair.hex()}')
    if not (0x40 <= trail <= 0xfc) or trail == 0x7f:
        raise ValueError(f'Invalid Shift-JIS trail byte: {pair.hex()}')
    row = (lead - (0x81 if lead < 0xa0 else 0xc1)) * 2 + 0x21
    if trail >= 0x9f:
        row += 1
        column = trail - 0x7e
    else:
        column = trail - 0x1f - (trail > 0x7f)
    result = bytes((column, row))
    decode_jis(result, decode_text=False)
    return result


def encode_sjis(text, font=None):
    """Use two-byte font codes for every glyph; no command/ASCII injection."""
    output = bytearray()
    for char in text:
        if unicodedata.category(char) in ('Cc', 'Cs'):
            raise ValueError(f'Control character is not permitted in translation: {char!r}')
        if font is None:
            candidate = '\u3000' if char in (' ', '_') else char
            if 0x21 <= ord(candidate) <= 0x7e:
                candidate = chr(ord(candidate) + 0xfee0)
            pair = candidate.encode('cp932')
        else:
            candidate = '_' if char in (' ', '\u3000') else char
            code = font.get_code(candidate)
            if code is None:
                folded = unicodedata.normalize('NFKC', candidate)
                if len(folded) == 1:
                    candidate = folded
                    code = font.get_code(candidate)
            if code is None or len(code) != 4:
                raise ValueError(f'Unmapped two-byte font character: {char!r}')
            if font.get_char(code.upper()) != candidate:
                raise ValueError(f'Font mapping round trip failed: {char!r}')
            pair = bytes.fromhex(code)
        sjis_to_jis(pair)
        output.extend(pair)
    return bytes(output)


def encode_words(text, font=None):
    encoded = encode_sjis(text, font)
    return b''.join(sjis_to_jis(encoded[i:i + 2]) for i in range(0, len(encoded), 2))


def validate_documents(name, raw, info, lang):
    if re.fullmatch(r'SC_\d{3}\.DAT', name):
        expected_info, expected_lang = scenario_documents(name, raw)
    elif name == 'BTLMES.DAT':
        expected_info, expected_lang = battle_documents(Path(name), raw)
    else:
        raise ValueError(f'Unsupported lang resource: {name}')
    if info != expected_info:
        raise ValueError('Source hash, text offsets or command metadata differ from original')
    if not isinstance(lang, dict) or not isinstance(lang.get('entries'), list):
        raise ValueError('Invalid language document')
    entries = lang['entries']
    if any(not isinstance(e, dict) or not isinstance(e.get('translation'), str) for e in entries):
        raise ValueError('Every translation must be a string')
    probe = dict(lang, entries=[dict(e, translation='') for e in entries])
    if probe != expected_lang:
        raise ValueError('Language format, source, ID, original text, order or slot metadata changed')


def is_kept(entry):
    return entry['translation'] in ('', '@keep')


def rebuild_scenario(raw, entries, font):
    def trim_line_starts(text):
        if text in ('', '@keep'):
            return text
        result = []
        for char in text:
            if len(result) % 18 == 0 and char in (' ', '\u3000', '_'):
                continue
            result.append(char)
        # A whitespace-only timing record must retain a glyph.
        return ''.join(result) or text

    translations = {e['id']: e['translation'] for e in entries}
    quoted = False
    continuation = False
    for record in parse_script(raw):
        if record.opcode is None:
            text = translations[record.id]
            if not continuation:
                quoted = text.lstrip(' \u3000_').startswith('「')
            clean = trim_line_starts(text)
            if quoted and continuation and text not in ('', '@keep'):
                clean = ' ' + clean
                if len(clean) > 18:
                    raise ValueError(f'Indented dialogue exceeds 18 cells: {record.id}')
            translations[record.id] = clean
            continuation = True
        elif record.opcode != 0x3b:
            quoted = continuation = False
    output = rebuild_script(raw, translations, encode_text=lambda text: encode_words(text, font))
    old_records = parse_script(raw)
    new_records = parse_script(output, decode_text=False)
    offsets = {old.start: new.start for old, new in zip(old_records, new_records)}
    segments, notices = [], []
    for old, new in zip(old_records, new_records):
        if old.opcode in ADDRESS_OPS:
            expected = old.args[:-1] + (offsets[old.args[-1] * 2] // 2,)
            if new.args != expected:
                raise ValueError('Relocated branch address differs')
        elif old.args != new.args:
            raise ValueError('Non-address command arguments changed')
        if old.text is None:
            if old.opcode not in ADDRESS_OPS and raw[old.start:old.end] != output[new.start:new.end]:
                raise ValueError('Untranslated command bytes changed')
            continue
        text = translations[old.id]
        payload = (raw[old.text_start:old.text_end] if text in ('', '@keep')
                   else encode_words(text, font))
        if output[new.text_start:new.text_end] != payload:
            raise ValueError(f'Translated payload differs: {old.id}')
        if old.opcode is not None:
            if raw[old.start:old.text_start] != output[new.start:new.text_start]:
                raise ValueError('String command prefix changed')
            if raw[old.text_end:old.end] != output[new.text_end:new.end]:
                raise ValueError('String terminator changed')
        if old.opcode == 0x20 and text not in ('', '@keep') and len(payload) > 20:
            notices.append(f'{old.id}: speaker name exceeds the default 10-cell display width')
        segments.append(dict(id=old.id, start=new.text_start, end=new.text_end,
                             payload_sha256=hashlib.sha256(payload).hexdigest()))
    return output, dict(segments=segments, static_addresses=sum(r.opcode in ADDRESS_OPS for r in old_records),
                        warnings=notices)


def runtime_line_words(line):
    """Count converted fullwidth glyphs; DOS loader skips non-lead bytes."""
    pos, words = 0, 0
    while pos < len(line):
        if 0x81 <= line[pos] <= 0x9f or 0xe0 <= line[pos] <= 0xef:
            sjis_to_jis(line[pos:pos + 2])
            pos += 2
            words += 1
        else:
            pos += 1
    return words


def rebuild_battle(raw, entries, font):
    lines = raw[:-1].split(b'\r\n')
    for entry in entries:
        if not is_kept(entry):
            from gspecific.gatchaman.battle_layout import layout_battle_text
            lines[entry['line']] = encode_sjis(layout_battle_text(entry['translation']), font)
    output = b'\r\n'.join(lines) + b'\x1a'
    converted_bytes = 2 * sum(runtime_line_words(line) + 1 for line in lines[:-1])
    if len(output) > 32000 or converted_bytes > 32000:
        raise ValueError('Battle messages exceed the raw or converted 32000-byte buffer')
    if output.count(b'\r\n') != raw.count(b'\r\n') or not output.endswith(b'\r\n\x1a'):
        raise ValueError('Battle line slots or EOF changed')
    # Validate actual slices and preserve all empty/non-edited line slots.
    changed = {e['line'] for e in entries if not is_kept(e)}
    old_lines = raw[:-1].split(b'\r\n')
    for number, (old, new) in enumerate(zip(old_lines, lines)):
        if number not in changed and old != new:
            raise ValueError('Unedited battle line changed')
    return output, dict(line_slots=len(lines) - 1, converted_bytes=converted_bytes, warnings=[])


def rebuild(name, raw, info, lang, font=None, *, dialogue_pages=None):
    if name in ('CHR.DAT', 'WEPON.DAT'):
        from gspecific.gatchaman.fixed_names import rebuild_fixed
        return rebuild_fixed(name, raw, info, lang, lambda text: encode_words(text, font))

    if dialogue_pages is not None and dialogue_pages.get('format') == 'gaccha-dialogue-pages-v2':
        from gspecific.gatchaman.page_storage import unpack
        lang, dialogue_pages = unpack(raw, dialogue_pages)
    validate_documents(name, raw, info, lang)
    entries = lang['entries']
    if dialogue_pages is not None and name != 'BTLMES.DAT' and any(not is_kept(e) for e in entries):
        from gspecific.gatchaman.dialogue_pages import rebuild_pages
        if dialogue_pages.get('source') != name:
            raise ValueError('Dialogue pages resource name differs')
        output, details = rebuild_pages(raw, entries, dialogue_pages, lambda text: encode_words(text, font))
    else:
        output, details = (rebuild_battle(raw, entries, font) if name == 'BTLMES.DAT'
                           else rebuild_scenario(raw, entries, font))
    if all(is_kept(e) for e in entries) and output != raw:
        raise ValueError('Untranslated reconstruction differs from original')
    report = dict(file=name, source_bytes=len(raw), output_bytes=len(output),
                  source_sha256=hashlib.sha256(raw).hexdigest(),
                  output_sha256=hashlib.sha256(output).hexdigest(), entries=len(entries),
                  translated=sum(not is_kept(e) for e in entries),
                  preserved=sum(is_kept(e) for e in entries), **details)
    return output, report
