# Raika PC-98 extraction

Run from the code folder with Conda base Python:

```text
python -m gspecific.raika.extract_assets --workspace C:\work_han\workspace6
```

- `script-pc98/*_lang.json`: 1,979 quoted strings from seven DEF/MES members, including blank placeholders. Edit `translation`; preserve `/3` and `name` controls.
- `image-pc98/png/`: all 67 E16 preview PNGs, named with archive and member to avoid collisions.
- `image-pc98/<archive>/<stem>/`: compressed, planar, indexed data and metadata. Metadata `png` paths are relative to `image-pc98`.
- `image-pc98/<archive>/<member>/`: raw EPT, EGG, MSK, ICN and WDT members; their image formats are not decoded yet.
- `image-pc98/inventory.json`: offsets and sizes of all 209 NSX members.

The extractor reuses the GENMU NSX reader and E16 decoder. Missing RGB palettes produce grayscale previews; metadata records this limitation. Existing dialogue translations are retained when the source matches. Images are regenerated on each run. RK.EXE contains 100 extracted Japanese UI/system strings in `script-pc98/RK.EXE_lang.json`; offsets are file offsets and sizes include the NUL terminator. Preserve printf format fields and control characters. To extract EXE text only, run `python -m gspecific.raika.extract_exe_text --workspace C:\work_han\workspace6`. Embedded EXE graphics are not extracted. 

## Encoding

```text
python -m gspecific.raika.encode_dialogue --workspace C:\work_han\workspace6
python -m gspecific.raika.encode_dialogue --workspace C:\work_han\workspace6 --check
python -m gspecific.raika.encode_images --workspace C:\work_han\workspace6
python -m unittest gspecific.raika.test_encoding
```

Both encoding commands build dialogue, EXE text and images together. They always read original binaries from `jpn-pc98`, write `RK1.NSX`, `RK2.NSX`, `RK3.NSX`, `RK.EXE` to `kor-pc98`, then copy and verify those four files in `kor-pc98-dosbox-x`. Other runtime files must already be present. `--check` validates without writing the output/runtime files.

- Empty `translation` fields preserve the original bytes. Quoted DEF/MES text can change length; NSX member offsets are rebuilt. Source offsets, sizes and entry inventory are validated.
- Preserve printf placeholders, `name`, `/3`-style controls, and existing control characters. Quotes and NUL are rejected in quoted translations. Existing line breaks are accepted only when their CRLF/LF/CR sequence matches the source.
- EXE UI translations must fit their original byte slot including the terminating NUL. Shorter strings are padded with NUL. Character names may exceed their slots: the encoder allocates them only inside unused padding after translated UI strings, then updates the verified five-entry far-pointer name table. Segment relocation entries and EXE file size stay unchanged. Insufficient padding or unexpected pointer values cause an error; other oversized UI text is rejected.
- Korean characters use `font_table/font_table-kor-jin.json`, as in GENMU. The matching runtime font is required; the encoder does not install or modify fonts.
- E16 PNG inputs: `binary_inputs-pc98/<archive>__<stem>_kor.png` or `<archive>__<stem>.kor.png`; having both names for one image is an error. If absent, `image-pc98/<archive>/<stem>/<stem>.kor.png` is used.
- Indexed PNGs supply palette indices 0..15 directly. Opaque RGB/RGBA inputs must match original palette colors exactly. Dimensions must match the original.
- Image headers and trailing bytes are retained. Every recompressed image is decompressed and compared with the intended planar bytes and pixel indices. All rebuilt archive members, including untouched members, are verified before output.
- BG files are not inserted automatically: regenerate the Korean PNG after editing its BG (for battle: `python -m gspecific.raika.localize_battle`).

## One-bit masks

`python -m gspecific.raika.decode_masks --workspace C:\work_han\workspace6` extracts all 12 MSK members to `image-pc98/png/<archive>__<member>.jpn.png`. The main extraction command also invokes this decoder. Five `*_MES.MSK` members contain the character introduction text beneath the portraits. MSK has a four-byte width/height header followed by uncompressed row-major, MSB-first bits. Preview index 0 is white background; index 1 is black ink. Runtime supplies the actual colors. Raw files and metadata remain under `image-pc98/<archive>/<member>/`. This decoding is byte-round-trip verified. The combined image encoder also reads `binary_inputs-pc98/<archive>__<member>.MSK_kor.png` (for example `RK1.NSX__RUK_MES.MSK_kor.png`). Opaque black/white PNGs with original dimensions are packed back to one-bit MSK, preserving the four-byte header. Black pixels become active bits, and white pixels become background bits. Indexed, RGB and RGBA previews are accepted if their rendered pixels are strictly opaque black/white. Every result is decoded and checked against the edited PNG.
