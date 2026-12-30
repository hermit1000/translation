"""Extract missed ending lines and align credit columns; no ZIP/game writes."""
import json
import argparse
from pathlib import Path
if __package__:
    from .dialogue import documents, rebuild
    from .font_encoding import make_encoder
    from .paths import DEFAULT_WORKSPACE, DEFAULT_FONT_TABLE, DATA_DIR
else:
    from dialogue import documents, rebuild
    from font_encoding import make_encoder
    from paths import DEFAULT_WORKSPACE, DEFAULT_FONT_TABLE, DATA_DIR

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',type=Path,default=DEFAULT_WORKSPACE)
    root=parser.parse_args().workspace.resolve()
    source = root/'jpn-pc98/CJ_SC15C.DAG'
    dag,gkl = source.read_bytes(),source.with_suffix('.GKL').read_bytes()
    info,expected = documents(source.name,dag,gkl)
    assert rebuild(source.name,dag,gkl,info,expected)==(dag,gkl)
    layout = json.loads((DATA_DIR/'credits_layout.json').read_text(encoding='utf-8'))
    encoder = make_encoder(root,DEFAULT_FONT_TABLE)
    def width(text):return len(encoder(text))
    def column(text,target):
        if width(text)>target:raise ValueError(f'Credit column overflow at {target}: {text!r}')
        return text+' '*(target-width(text))
    def format_row(value):
        text = ''
        if value.get('role'):
            role = value['role']+':'
            if width(role)>22:raise ValueError('Credit role exceeds its column')
            text = ' '*(22-width(role))+role
        text = column(text,24)+value['names'][0]
        if len(value['names'])==2:
            text = column(text,42)+value['names'][1]
        return text
    footers = {
        '06AA9':'(C)다카치호 & 스튜디오 누에·선라이즈',
        '06AD3':'(C)1994 패밀리 소프트',
    }
    pending = {}; added=changed=0
    report_rows=[]
    for folder in ('script-pc98','script_init-pc98'):
        path=root/folder/(source.name+'_lang.json')
        old=json.loads(path.read_text(encoding='utf-8-sig'))
        new=json.loads(json.dumps(expected))
        for section in ('entries','paragraphs'):
            previous={row['id']:row for row in old[section]}
            for row in new[section]:
                if row['id'] in previous:
                    assert row['original']==previous[row['id']]['original']
                    row['translation']=previous[row['id']]['translation']
                elif folder=='script-pc98':added+=1
                if folder!='script-pc98' or section!='entries':continue
                before=row['translation']
                if row['id'] in layout:
                    row['translation']=format_row(layout[row['id']])
                elif row['id'] in footers:
                    text=footers[row['id']]
                    assert width(text)<=40
                    row['translation']=' '*(40-width(text))+text
                elif row['id'] not in previous:
                    raise ValueError(f"Untranslated new ending entry: {row['id']}")
                if before!=row['translation']:changed+=1
                if row['id'] in layout or row['id'] in footers:
                    report_rows.append(dict(id=row['id'],columns=width(row['translation']),
                        translation=row['translation'],limit=row['limits'].get('max_columns')))
            assert set(previous)<={row['id'] for row in new[section]}
        rebuild(source.name,dag,gkl,info,new,encoder)
        pending[path]=new
        pending[path.with_name(source.name+'_info.json')]=info
    for path,value in pending.items():
        path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    report=dict(added_entries=added,changed_translations=changed,
        role_end_column=22,name_columns=[24,42],footer_right_edge=40,rows=report_rows,
        captures={
            'cjxsd_004.png':['02B60','02B95'], 'cjxsd_005.png':['02EEC','02F31'],
            'cjxsd_006.png':['03489','034BC'], 'cjxsd_007.png':['03811','0384F','03893'],
            'cjxsd_008.png':['0384F','03893'], 'cjxsd_009.png':['03EA8','03EEC','03F2E'],
            'cjxsd_010.png':['03EA8','03EEC','03F2E'], 'cjxsd_011.png':['047D4','04819'],
            'cjxsd_012.png':['04B84','04BC9'], 'cjxsd_013.png':['05123'],
            'cjxsd_014.png':['053C9','053FE'], 'cjxsd_015.png':['05944','05986','059C8'],
            'cjxsd_016.png':['05944','05986','059C8','05A0A'], 'cjxsd_017.png':['05EE3','05F25'],
            'cjxsd_018.png':['06462','064A4'], 'cjxsd_019.png':['06AA9','06AD3']},
        game_files_written=False,zip_created=False)
    (root/'ending_credits_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'Added {added} entries; repaired {changed} credit rows. No ZIP or game files written.')


if __name__=='__main__':main()
