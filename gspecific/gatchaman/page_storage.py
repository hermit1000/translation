"""Compact single-source scenario translations, with metadata derived from source."""
import hashlib
import json
from .dialogue import parse_script
from .dialogue_pages import blocks_document, groups
from .prepare_scripts import scenario_documents

FORMAT='gaccha-dialogue-pages-v2'


def scenario_paths(workspace):
    folder=workspace/'script-pc98'
    names={p.name.removesuffix('_lang.json') for p in folder.glob('*_lang.json')}
    for p in folder.glob('*_pages.json'):
        doc=json.loads(p.read_text(encoding='utf-8-sig'))
        if doc.get('format')==FORMAT:names.add(doc['source'])
    return [folder/(name+('_pages.json' if (folder/(name+'_pages.json')).exists()
                           and json.loads((folder/(name+'_pages.json')).read_text(encoding='utf-8-sig')).get('format')==FORMAT
                          else '_lang.json')) for name in sorted(names)]



def source_originals(raw):
    records,runs=groups(raw)
    blocks={run[0].id:'\n'.join(r.text for r in run if r.opcode is None) for run in runs}
    entries={r.id:r.text for r in records if r.text is not None}
    return blocks,entries


def with_originals(raw,pages):
    """Add immutable Japanese source display, retaining explicit original linebreaks."""
    unpack(raw,pages)
    import copy
    result=copy.deepcopy(pages)
    blocks,entries=source_originals(raw)
    result['blocks']=[dict(id=b['id'],original=blocks[b['id']],translation=b['translation']) for b in pages['blocks']]
    result['entries']=[dict(id=e['id'],original=entries[e['id']],translation=e['translation']) for e in pages['entries']]
    return result


def unpack(raw, pages):
    name=pages.get('source')
    if pages.get('format')!=FORMAT or pages.get('source_sha256')!=hashlib.sha256(raw).hexdigest():
        raise ValueError('Compact page format/source hash differs')
    _,lang=scenario_documents(name,raw)
    by_id={e['id']:e for e in lang['entries']}
    _,runs=groups(raw)
    by_block={run[0].id:[r.id for r in run if r.opcode is None] for run in runs}
    original_blocks,original_entries=source_originals(raw)
    seen=set();covered=set()
    for block in pages.get('blocks',[]):
        if (set(block) not in ({'id','translation'}, {'id','original','translation'}) or block['id'] not in by_block
                or block['id'] in seen or not isinstance(block['translation'],str)):
            raise ValueError('Invalid compact dialogue block')
        if 'original' in block and block['original'] != original_blocks[block['id']]:
            raise ValueError('Japanese original text or linebreaks modified')
        seen.add(block['id'])
        for identifier in by_block[block['id']]:
            covered.add(identifier)
            by_id[identifier]['translation']=by_id[identifier]['original']
    expected_ids=set(by_id)-covered
    supplied=set()
    for item in pages.get('entries',[]):
        if (set(item) not in ({'id','translation'}, {'id','original','translation'}) or item['id'] not in expected_ids
                or item['id'] in supplied or not isinstance(item['translation'],str)):
            raise ValueError('Invalid compact name/choice/uncovered entry')
        if 'original' in item and item['original'] != original_entries[item['id']]:
            raise ValueError('Japanese original entry modified')
        supplied.add(item['id']);by_id[item['id']]['translation']=item['translation']
    if supplied!=expected_ids:
        raise ValueError('Compact page entries missing or duplicated')
    internal=blocks_document(name,raw,lang['entries'])
    if {b['id'] for b in internal['blocks']}!=seen:
        raise ValueError('Compact block coverage differs from source layout')
    values={b['id']:b['translation'] for b in pages['blocks']}
    for block in internal['blocks']:block['translation']=values[block['id']]
    return lang,internal


def compact(raw, lang, old_pages):
    covered={identifier for block in old_pages['blocks'] for identifier in block['entry_ids']}
    result=dict(format=FORMAT,source=lang['source'],source_sha256=hashlib.sha256(raw).hexdigest(),
                blocks=[dict(id=b['id'],translation=b['translation']) for b in old_pages['blocks']],
                entries=[dict(id=e['id'],translation=e['translation']) for e in lang['entries'] if e['id'] not in covered])
    return with_originals(raw,result)


def editable_items(raw,pages):
    lang,internal=unpack(raw,pages)
    by_id={e['id']:e for e in lang['entries']}
    originals={b['id']:''.join(by_id[i]['original'] for i in b['entry_ids']) for b in internal['blocks']}
    return [(b,originals[b['id']]) for b in pages['blocks']]+[(e,by_id[e['id']]['original']) for e in pages['entries']]
