"""Normalize automatic 15-cell battle message continuations without adding slots."""
WIDTH=15
SPACES=' \u3000_'


def layout_battle_text(text):
    """Use character filling, not word wrapping; quote indent consumes one cell."""
    quoted=text.lstrip(SPACES).startswith(('「','『'))
    if quoted:text=text.lstrip(SPACES)
    output=[]
    for char in text:
        if output and len(output)%WIDTH==0:
            if char in SPACES:
                continue
            if quoted:
                output.append(' ')
        output.append(char)
    # Some slots intentionally contain a blank; never erase the slot content.
    return ''.join(output) or text
