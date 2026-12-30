"""Prepare and rebuild Crusher Joe DAG/GKL language documents."""

import argparse
import json
from pathlib import Path

if __package__:
    from .dialogue import documents, rebuild
    from .font_encoding import make_encoder
else:
    from dialogue import documents, rebuild
    from font_encoding import make_encoder


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    path.write_bytes(content.replace("\n", "\r\n").encode("utf-8"))


def prepare(workspace, refresh=False):
    count = 0
    for source in sorted((workspace / "jpn-pc98").glob("*.DAG")):
        name = source.name
        dag = source.read_bytes()
        gkl = source.with_suffix(".GKL").read_bytes()
        info, lang = documents(name, dag, gkl)
        if rebuild(name, dag, gkl, info, lang) != (dag, gkl):
            raise ValueError(f"Round trip failed: {name}")
        for folder in ("script_init-pc98", "script-pc98"):
            root = workspace / folder
            info_path = root / (name + "_info.json")
            lang_path = root / (name + "_lang.json")
            if info_path.exists() and read_json(info_path) != info:
                old_info = read_json(info_path)
                if not refresh or (old_info.get("dag_sha256"), old_info.get("gkl_sha256")) != (info["dag_sha256"], info["gkl_sha256"]):
                    raise ValueError(f"Source metadata changed: {info_path}")
            if lang_path.exists():
                existing = read_json(lang_path)
                if refresh:
                    if any(row.get("translation") not in ("", "@keep")
                           for key in ("entries", "paragraphs") for row in existing.get(key, [])):
                        raise ValueError(f"Refusing to overwrite translations: {lang_path}")
                    write_json(lang_path, lang)
                    existing = lang
                if existing != lang and all(entry.get("translation") == "" for entry in existing.get("entries", [])):
                    without_limits = lambda rows: [{key: value for key, value in row.items() if key != "limits"}
                                                   for row in rows]
                    if (existing.get("format") == lang["format"]
                            and existing.get("source_info") == lang["source_info"]
                            and without_limits(existing.get("entries", [])) == without_limits(lang["entries"])):
                        write_json(lang_path, lang)
                        existing = lang
                rebuild(name, dag, gkl, info, existing)
            else:
                write_json(lang_path, lang)
            if refresh or not info_path.exists():
                write_json(info_path, info)
        count += len(lang["entries"])
    return count


def font_encoder(workspace, font_path):
    """Compatibility name for callers of the original scripts.py interface."""
    return make_encoder(workspace, font_path)


def write(workspace, check, encoder=None):
    count = 0
    for lang_path in sorted((workspace / "script-pc98").glob("*.DAG_lang.json")):
        name = lang_path.name.removesuffix("_lang.json")
        source = workspace / "jpn-pc98" / name
        dag = source.read_bytes()
        gkl = source.with_suffix(".GKL").read_bytes()
        info = read_json(lang_path.with_name(name + "_info.json"))
        lang = read_json(lang_path)
        output_dag, output_gkl = rebuild(name, dag, gkl, info, lang, encoder)
        if not check and output_dag != dag:
            target = workspace / "kor-pc98" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(output_dag)
            target.with_suffix(".GKL").write_bytes(output_gkl)
        count += output_dag != dag
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "refresh", "check", "write"))
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--font-table", type=Path,
                        help="Korean font mapping; limits use its encoded byte lengths")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    encoder = font_encoder(workspace, args.font_table) if args.font_table else None
    result = prepare(workspace, args.action == "refresh") if args.action in ("prepare", "refresh") else write(workspace, args.action == "check", encoder)
    print(f"{args.action}: {result}")


if __name__ == "__main__":
    main()
