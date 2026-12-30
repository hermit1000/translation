# Mission 11 clear transition: verified SD error 6 fix

The last dialogue in `CJ_SC14C.DAG` is paragraph `00B99` (Talos). Its
translation and relocated labels are valid. The following command sequence
in the Japanese original contains:

```text
picture 15,4,full_c11.gkg
pon     15,4
```

The PON handler at main code offsets `4CD6..4D60` compares its second argument
against 0 and 3 at `4D10..4D1C`. Values outside 0..3 write 6 to the engine
error variable at DS:7362 and terminate. The error screen misleadingly gives
generic low-memory advice; this is an invalid PON mode, not a translation
length failure. All three clear-screen assets match the original and decode.
An audit found no other PON modes above 3 in the 40 Japanese DAGs.

An isolated DOSBox-X PC-98 test was prepared by `prepare_crash14_test.py`.
Its scene setup is retained, dialogue pages auto-advance, and progress is
written after transition commands. Both the original packed EXE and the
translated uncompressed EXE stopped with SD error 6 after loading FULL_C11,
before completing PON. The `--fix-pon` test changed only `pon 15,4` to
`pon 15,0` and reached stage 24 (save-window opened) without an engine error.
The diagnostic scene intentionally ends before presenting the save question.
Results are in `crash14_test/{patched,original}_exit.txt`, the trace files,
and `stages.json`; no ZIP backups were produced.

`script_fixes.apply_runtime_fixes` now applies that same one-byte change after
ordinary encoding, only for CJ_SC14C and only in the exact known command
context. File length and GKL offsets do not change. Source files, translation
JSON and metadata remain unchanged. The encoding report lists the fix under
`runtime_fixes`. `--check` verifies it without writing game files.
