# GENMU PC-98 extraction and encoding

Run with Conda base Python from the code folder (`C:\work_han\translation`):

```text
python -m gspecific.genmu.decode_dialogue --workspace C:\work_han\workspace4
python -m gspecific.genmu.decode_images --workspace C:\work_han\workspace4
python -m gspecific.genmu.encode_dialogue --workspace C:\work_han\workspace4
python -m gspecific.genmu.encode_images --workspace C:\work_han\workspace4
```

`decode_dialogue.py` creates editable `script-pc98/*_lang.json` files.
`decode_images.py` creates `image-pc98/<archive>/<member>/*.jpn.png`
and review copies in `image-pc98/png/`.

Write Korean replacement text in each JSON `translation` field.
The encoder uses `font_table/font_table-kor-jin.json` for two-byte
characters and ASCII bytes for format controls. It requires the matching
PC-98 font to be loaded when running the game.
For source-side Japanese edits, the original source is retained in
`source_original`, the revised Japanese goes in `original`, and `translation`
can remain empty. The encoder checks `source_original` against the source NSX.
For an image edit, copy its `.jpn.png` to `.kor.png` in the same member
directory, then edit the indexed PNG while keeping its dimensions and
palette indices 0 through 15. Editing RGB colors alone does not change the
game palette.

`encode_dialogue.py` writes `kor-pc98/GENM1.NSX`, `GENM2.NSX`, and `GENM.EXE`.
It includes available edited PNGs. `encode_images.py` writes both NSX files
with DAT and PNG edits. Both rebuild from `jpn-pc98` each time.
They validate original addresses and text before writing. DAT members can
change length; EXE strings must fit their original byte slot.

The image decoder exports previews for all 81 E16 members across both
archives. `MENU12` and `MENU82` contain trailing data after the image;
it is saved as `*.extra.jpn.bin` and preserved when re-encoding. Its
meaning is not yet known. Image palettes without a
matching RGB member are grayscale previews. Recompression of a changed image
is verified by decoding the compressed result again.
