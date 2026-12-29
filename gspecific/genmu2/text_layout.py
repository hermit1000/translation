"""Maintain dialogue layout in half-width display columns."""
import argparse
import json
import re
from pathlib import Path


def width(text):
    return sum(1 if ord(char) < 128 else 2 for char in text)


def dialogue_lines(text, columns, spaces_only=False):
    if spaces_only:
        text = re.sub(r"[ \u3000\r\n]+", " ", text)
    else:
        text = re.sub(r"\r?\n[ \u3000]*", " ", text)
    opening = text.find("「")
    indent = " " * width(text[:opening + 1]) if opening >= 0 else ""
    lines, prefix = [], ""
    remaining = text
    while width(prefix + remaining) > columns:
        limit = columns - width(prefix)
        used = end = 0
        for char in remaining:
            if used + width(char) > limit:
                break
            used += width(char)
            end += 1
        if not end:
            raise ValueError("Speaker indent leaves no room for dialogue")
        space = remaining.rfind(" ", 0, end + 1)
        if space > 0:
            end = space
        else:
            raise ValueError(f"Word exceeds available line width ({limit} columns)")
        lines.append(prefix + remaining[:end].rstrip())
        remaining = remaining[end:].lstrip(" ")
        prefix = indent
    lines.append(prefix + remaining)
    return lines


def format_dialogue(text, member):
    if not text:
        return text
    if member == "CHRINT.DEF":
        return "\r\n".join(dialogue_lines(text, 48))
    if member == "VISUAL.DEF":
        lines = dialogue_lines(text, 68, spaces_only=True)
        return "".join(line + " " * (68 - width(line)) for line in lines[:-1]) + lines[-1]
    return text


def validate_profile_names(document):
    for index, entry in enumerate(document["entries"]):
        if index % 3 == 0:
            text = entry.get("translation") or entry["original"]
            if "\r" in text or "\n" in text or width(text) > 20:
                raise ValueError(f"Profile name exceeds 20 columns: {entry['id']} {text!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--write", action="store_true", help="Save formatted translation fields; otherwise report only")
    args = parser.parse_args()
    total = 0
    for member in ("CHRINT.DEF", "VISUAL.DEF", "PROFILE.DEF"):
        path = args.workspace / "script-pc98" / f"BB1.NSX__{member}_lang.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        if member == "PROFILE.DEF":
            validate_profile_names(doc)
            continue
        changed = 0
        for entry in doc["entries"]:
            before = entry.get("translation", "")
            after = format_dialogue(before, member)
            if re.sub(r"\s", "", before) != re.sub(r"\s", "", after):
                raise ValueError(f"Text changed during layout: {member}:{entry['id']}")
            if format_dialogue(after, member) != after:
                raise ValueError(f"Unstable layout: {member}:{entry['id']}")
            changed += before != after
            entry["translation"] = after
        if changed and args.write:
            temp = path.with_suffix(path.suffix + ".tmp")
            with temp.open("w", encoding="utf-8", newline="") as stream:
                stream.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
            temp.replace(path)
        total += changed
    print(f"Layout: {total} entries {'updated' if args.write else 'need formatting'}; profile names verified")


if __name__ == "__main__":
    main()
