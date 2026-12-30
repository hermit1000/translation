"""Verified engine-command fixes applied only to encoded output."""
if __package__:
    from .dialogue import decode
else:
    from dialogue import decode


def apply_runtime_fixes(name, dag):
    if name.upper() == 'CJ_SC15C.DAG':
        plain = decode(dag)
        bad = b'\\n\\n\r\n\\M12,13;'
        # Raw 20h is skipped by the script reader. Keep file/GKL offsets intact.
        good = b'\\n  \r\n\\M12,13;'
        if plain.count(good) == 1 and bad not in plain:
            return dag, []
        if plain.count(bad) != 1 or good in plain:
            raise ValueError('CJ_SC15C credit line-gap fix context changed')
        offset = plain.index(bad)+2
        patched = plain.replace(bad,good)
        assert len(patched) == len(plain)
        return bytes(value^0xD9 for value in patched), [dict(
            file=name,id='ending-key-animation-line-gap',offset=offset,
            before='two explicit line breaks',after='one explicit line break',
            reason='Remove the empty row between ending key-animation names')]
    if name.upper() != 'CJ_SC14C.DAG':
        return dag, []
    plain = decode(dag)
    prefix = b'\tpicture\t15,4,full_c11.gkg\r\n\tpon\t15,'
    bad, good = prefix+b'4\r\n', prefix+b'0\r\n'
    if plain.count(good) == 1 and bad not in plain:
        return dag, []
    if plain.count(bad) != 1 or good in plain:
        raise ValueError('CJ_SC14C PON fix context changed')
    offset = plain.index(bad)+len(bad)-3
    patched = plain.replace(bad,good)
    if len(patched) != len(plain):
        raise ValueError('PON fix unexpectedly changed DAG length')
    return bytes(value^0xD9 for value in patched), [dict(
        file=name, id='mission11-clear-pon-mode', offset=offset,
        before='pon 15,4', after='pon 15,0',
        reason='PON accepts modes 0..3; mode 4 terminates with SD error 6')]
