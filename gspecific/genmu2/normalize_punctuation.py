"""Add ASCII spaces after sentence punctuation in translation fields only."""
import argparse
import json
import os
import re
from pathlib import Path


def normalize(text):
    # Decimal points and thousands separators are not sentence punctuation.
    # Keep closing quotation marks adjacent to punctuation and preserve newlines.
    return re.sub(r'([,.])([^ \t\r\n」』）)\]"\',.])',
                  lambda m: m.group() if m.start() > 0 and text[m.start()-1].isdigit()
                  and m.group(2).isdigit() else m.group(1) + ' ' + m.group(2), text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    root = parser.parse_args().workspace
    files = changed = 0
    for path in sorted((root / "script-pc98").glob("*_lang.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        count = 0
        for key in ("entries", "paragraphs"):
            for row in doc.get(key, []):
                before = row.get("translation", "")
                after = normalize(before)
                if after != before:
                    row["translation"] = after
                    count += 1
        if count:
            backup = path.with_suffix(path.suffix + ".before-punctuation-spaces.bak")
            if not backup.exists():
                backup.write_bytes(path.read_bytes())
            temp = path.with_suffix(path.suffix + ".tmp")
            temp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(temp, path)
            files += 1
            changed += count
    print(f"Updated {changed} translations in {files} files")


if __name__ == "__main__":
    main()
