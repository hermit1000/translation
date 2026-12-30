# Crusher Joe dialogue dictionary

This follows Briganty's `make_dialogue_dictionary.py` and
`apply_dialogue_dictionary.py`. It groups exact original text, not individual
words or substrings. Both `paragraphs` and `entries` in the 40 DAG language
documents are included. The EXE UI JSON is outside this dialogue workflow.
Originals, speaker metadata, quotes, IDs, controls and limits remain unchanged.

Run with `C:\Users\hyunx\miniconda3\python.exe`:

```text
C:\work_han\translation\gspecific\crusher_joe\make_dialogue_dictionary.py
C:\work_han\translation\gspecific\crusher_joe\apply_dialogue_dictionary.py --dry-run
C:\work_han\translation\gspecific\crusher_joe\apply_dialogue_dictionary.py --apply
```

Default workspace is `C:\work_han\workspace1`; override with `--workspace`.
The generator writes `dictionary.json` with occurrence counts, candidate
translations and `file:section:id` references, and `annoying.json` with originals
having multiple different translations. Generation replaces these two files.

To resolve a conflict, edit its `translated` list in `annoying.json` to contain
exactly one chosen translation. Preview, then apply. As in Briganty, applying
overwrites existing translations for every exact matching original. Multiple
nonempty candidates are skipped. Empty candidates are ignored; `@keep` is
never selected as a reusable translation. Whitespace is significant, including
fullwidth spaces, indentation and embedded newlines. The current conflict for
`戦闘中メッセージ` is intentional layout padding (menu versus heading), so leave
its two candidates unresolved.

`--dictionary PATH` accepts another file with the same `translated` list
structure. The apply command writes JSON by default; `--dry-run` writes nothing.
Before any JSON is changed, all affected DAG/GKL files are rebuilt in memory
using the real font encoding and the normal source, control, row, column and
buffer checks. A failure leaves all language documents unchanged. No backup ZIP files are created. No game files are encoded or copied by these commands.
