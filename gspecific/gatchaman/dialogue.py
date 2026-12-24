"""Gatchaman's little-endian JIS word stream and absolute word addresses."""
from dataclasses import dataclass
import struct


ARITY = {}
for count, codes in {
    0: '08 38 39 3a 3b 3c 51 53 72 73 75 78 79 7c',
    1: '01 09 0a 15 17 1a 1c 20 21 41 44 48 49 68 6a 74 7a 7b',
    2: '02 03 11 12 18 19 1b 40 42 43 50 52 69 70 71',
    3: '10 1d',
}.items():
    ARITY.update({int(code, 16): count for code in codes.split()})

# MAIN.EXE 0x58AC, 0x58C5, 0x58FC, 0x5C89, 0x5CAC,
# 0x5D04 and 0x5D6D: final argument becomes a script word index.
ADDRESS_OPS = {1, 2, 3, 0x48, 0x49, 0x52, 0x69}


def decode_jis(raw, *, decode_text=True):
    if len(raw) % 2:
        raise ValueError('JIS text must consist of 16-bit words')
    euc = bytearray()
    for low, high in zip(raw[::2], raw[1::2]):
        if not (0x21 <= low <= 0x7e and 0x21 <= high <= 0x7e):
            raise ValueError(f'Invalid JIS word: {high:02X}{low:02X}')
        euc.extend((high | 0x80, low | 0x80))
    return euc.decode('euc_jp') if decode_text else ''


def encode_jis(text):
    """Encode original Japanese for structural verification; not a Korean font codec."""
    result = bytearray()
    for char in text:
        encoded = char.encode('euc_jp')
        if len(encoded) != 2 or any(not 0xa1 <= value <= 0xfe for value in encoded):
            raise ValueError(f'Not a JIS X 0208 character: {char!r}')
        result.extend((encoded[1] & 0x7f, encoded[0] & 0x7f))
    return bytes(result)


@dataclass(frozen=True)
class Record:
    start: int
    end: int
    opcode: int | None
    args: tuple
    text_start: int | None = None
    text_end: int | None = None
    text: str | None = None

    @property
    def kind(self):
        return {0x20: 'speaker_name', 0x68: 'choice'}.get(self.opcode, 'dialogue')

    @property
    def id(self):
        return f'{self.kind}:{self.text_start:06X}'


def parse_script(raw, *, decode_text=True):
    if len(raw) % 2:
        raise ValueError('Odd script byte count')
    words = struct.unpack('<' + 'H' * (len(raw) // 2), raw)
    pos = 0
    records = []
    while pos < len(words):
        start = pos
        text_start = text_end = text = None
        if words[pos]:
            while pos < len(words) and words[pos]:
                pos += 1
            text_start, text_end = start * 2, pos * 2
            text = decode_jis(raw[text_start:text_end], decode_text=decode_text)
            opcode, args = None, ()
        else:
            if pos + 1 >= len(words) or words[pos + 1] not in ARITY:
                raise ValueError(f'Unknown or truncated command at {pos * 2:06X}')
            opcode = words[pos + 1]
            end = pos + 2 + ARITY[opcode]
            if end > len(words):
                raise ValueError('Truncated command arguments')
            args = words[pos + 2:end]
            pos = end
            if opcode in (0x20, 0x68):
                while pos < len(words) and words[pos]:
                    pos += 1
                if pos == len(words):
                    raise ValueError('Missing text terminator')
                text_start, text_end = end * 2, pos * 2
                text = decode_jis(raw[text_start:text_end], decode_text=decode_text)
                pos += 1
        records.append(Record(start * 2, pos * 2, opcode, args, text_start, text_end, text))
    starts = {record.start for record in records}
    for record in records:
        if record.opcode in ADDRESS_OPS and record.args[-1] * 2 not in starts:
            raise ValueError(f'Branch outside a record boundary at {record.start:06X}')
    return records


def rebuild_script(raw, translations, *, encode_text=encode_jis):
    """Encode replacements as JIS words and relocate all static addresses."""
    records = parse_script(raw)
    known = {record.id for record in records if record.text is not None}
    if translations.keys() - known:
        raise ValueError('Unknown text IDs')
    offsets, pieces = {}, []
    size = 0
    for record in records:
        offsets[record.start] = size
        piece = raw[record.start:record.end]
        translation = translations.get(record.id) if record.text is not None else None
        if translation not in (None, '', '@keep'):
            encoded = encode_text(translation)
            if not encoded:
                raise ValueError('A translated text record must not become empty')
            decode_jis(encoded, decode_text=False)
            if record.opcode in (0x20, 0x68) and len(encoded) > 30:
                raise ValueError('Name/choice exceeds its 32-byte NUL-terminated slot')
            left = record.text_start - record.start
            right = record.text_end - record.start
            piece = piece[:left] + encoded + piece[right:]
        pieces.append(bytearray(piece))
        size += len(piece)
    if size > 32000:
        raise ValueError('Script exceeds the 0x7D00-byte allocation (MAIN.EXE 0x3561)')
    for record, piece in zip(records, pieces):
        if record.opcode in ADDRESS_OPS:
            struct.pack_into('<H', piece, 4 + 2 * (len(record.args) - 1), offsets[record.args[-1] * 2] // 2)
    result = b''.join(pieces)
    # Custom glyph codes can occupy JIS cells without a Unicode assignment.
    decoded = parse_script(result, decode_text=False)
    if len(decoded) != len(records):
        raise ValueError('Rebuilt script record count differs')
    for old, new, piece in zip(records, decoded, pieces):
        if new.start != offsets[old.start] or new.opcode != old.opcode:
            raise ValueError('Rebuilt script boundaries/opcodes differ')
        if result[new.start:new.end] != piece:
            raise ValueError('Rebuilt script bytes differ')
    return result
