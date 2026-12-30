"""Validate and encode Korean paragraph/entry translations into DAG/GKL files."""
import argparse
import json
from pathlib import Path
import shutil

if __package__:
    from .dialogue import rebuild, gkl_entries
    from .exe_ui import build_executable
    from .script_fixes import apply_runtime_fixes
    from .font_encoding import make_encoder
    from .paths import DEFAULT_WORKSPACE, DEFAULT_FONT_TABLE
else:
    from dialogue import rebuild, gkl_entries
    from exe_ui import build_executable
    from script_fixes import apply_runtime_fixes
    from font_encoding import make_encoder
    from paths import DEFAULT_WORKSPACE, DEFAULT_FONT_TABLE


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',type=Path,default=DEFAULT_WORKSPACE)
    parser.add_argument('--font-table',type=Path,default=DEFAULT_FONT_TABLE)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--exe-only',action='store_true',help='Only rebuild CJXSD.EXE UI strings')
    args=parser.parse_args()
    root=args.workspace
    encode=make_encoder(root,args.font_table)
    errors=[]; outputs=[]; runtime_fixes=[]
    for path in ([] if args.exe_only else sorted((root/'script-pc98').glob('*.DAG_lang.json'))):
        name=path.name.removesuffix('_lang.json')
        source=root/'jpn-pc98'/name
        lang=json.loads(path.read_text(encoding='utf-8-sig'))
        file_errors=[]
        for kind in ('paragraphs','entries'):
            for row in lang[kind]:
                if row['translation'] in ('','@keep'):continue
                # Newline is a paragraph layout command, encoded by rebuild.
                for char in set(row['translation'].replace('\n','') if kind=='paragraphs' else row['translation']):
                    try:encode(char)
                    except ValueError as error:file_errors.append(dict(file=name,id=row['id'],error=str(error)))
        if file_errors:
            errors.extend(file_errors);continue
        try:
            dag=source.read_bytes();gkl=source.with_suffix('.GKL').read_bytes()
            info=json.loads(path.with_name(name+'_info.json').read_text(encoding='utf-8-sig'))
            out_dag,out_gkl=rebuild(name,dag,gkl,info,lang,encode)
            out_dag,fixes=apply_runtime_fixes(name,out_dag)
            runtime_fixes.extend(fixes)
            if any(offset>=len(out_dag) for _,offset,_ in gkl_entries(out_gkl)):
                raise ValueError('Relocated GKL target outside DAG')
            if out_dag!=dag:outputs.append((name,out_dag,out_gkl))
        except (ValueError,UnicodeError) as error:errors.append(dict(file=name,error=str(error)))
    exe_output=None; exe_report=None
    if (root/'script-pc98/CJXSD.EXE.runtime_ui_lang.json').exists():
        try:
            exe_output,exe_report=build_executable(root,lambda text:encode(text,False))
        except (ValueError,UnicodeError,ImportError,OSError,KeyError) as error:
            errors.append(dict(file='CJXSD.EXE',error=str(error)))
    elif args.exe_only:
        errors.append(dict(file='CJXSD.EXE',error='Runtime UI JSON is missing'))
    report=root/'dialogue_encoding_report.json'
    report.write_text(json.dumps(dict(font_table=str(args.font_table),files_ready=len(outputs),executable=exe_report,runtime_fixes=runtime_fixes,errors=errors),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if errors:
        print(f'Validation failed: {len(errors)} issues. See {report}. No game files written.')
        return 1
    if not args.check:
        destination=root/'kor-pc98';destination.mkdir(exist_ok=True)
        for name,dag,gkl in outputs:
            (destination/name).write_bytes(dag)
            (destination/Path(name).with_suffix('.GKL')).write_bytes(gkl)
        if exe_output is not None:
            (destination/'CJXSD.EXE').write_bytes(exe_output)
        runtime=root/'kor-pc98-dosbox-x'
        runtime.mkdir(exist_ok=True)
        copied=0
        for source_file in sorted(destination.rglob('*')):
            if source_file.is_symlink():
                raise ValueError(f'Symlink not supported during copy: {source_file}')
            if not source_file.is_file():
                continue
            target=runtime/source_file.relative_to(destination)
            if not target.resolve().is_relative_to(runtime.resolve()):
                raise ValueError(f'Copy target outside runtime folder: {target}')
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(source_file,target)
            if source_file.read_bytes()!=target.read_bytes():
                raise ValueError(f'Runtime copy verification failed: {target}')
            copied+=1
        print(f'Copied and verified {copied} files: {runtime}')
    print(f'{"Validated" if args.check else "Encoded"}: {len(outputs)} DAG/GKL pairs')
    if exe_report is not None:
        print(f'CJXSD.EXE: {len(exe_report["edits"])} UI strings, {exe_report["relocation_count"]} relocations verified')
    if runtime_fixes:
        print(f'Verified engine-command fixes: {len(runtime_fixes)}')
    return 0


if __name__=='__main__':raise SystemExit(main())
