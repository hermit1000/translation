"""The game's shared Korean font encoding, with script/native space handling."""
import sys

if __package__:
    from .paths import CODE_ROOT, DEFAULT_FONT_TABLE
else:
    from paths import CODE_ROOT, DEFAULT_FONT_TABLE


def make_encoder(workspace, font_path=DEFAULT_FONT_TABLE):
    if str(CODE_ROOT) not in sys.path:
        sys.path.insert(0,str(CODE_ROOT))
    from module.font_table import FontTable
    custom = workspace/'script-pc98/custom_char.json'
    font = FontTable(font_path,custom_char_path=custom if custom.exists() else None)
    aliases = {'　':b'\x81\x40','！':b'!','？':b'?','·':b'\x81\x45'}

    def encode(text, script_spaces=True):
        result = bytearray()
        for char in text:
            if char == ' ':
                result.append(0x5F if script_spaces else 0x20)
            elif char in aliases:
                result.extend(aliases[char])
            elif 32 <= ord(char) < 127:
                result.append(ord(char))
            else:
                code = font.get_code(char)
                if code is None:
                    raise ValueError(f'Unmapped character: U+{ord(char):04X} {char!r}')
                result.extend(bytes.fromhex(code))
        return bytes(result)

    return encode
