"""Record original/patched CD speech headlessly in the installed DOSBox-X."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import wave

import numpy as np

from gspecific.raidy.cd.voice_audio import patch_voice_fifo
from gspecific.raidy.scripts import (DEFAULT_WORKSPACE, archive_members, decode_member,
                                     encode_member, pack_archive, write_json)


def cd_file(workspace, wanted):
    with (workspace / "cd/Ikazuchi no Senshi Raidy.img").open("rb") as stream:
        def read(lba, size):
            output = bytearray()
            for index in range((size + 2047) // 2048):
                stream.seek((lba + index) * 2352 + 16)
                output.extend(stream.read(2048))
            return bytes(output[:size])

        pvd = read(16, 2048)
        if pvd[1:6] != b"CD001":
            raise ValueError("Unrecognized raw Mode 1 CD image")
        rec = pvd[156:190]
        directory = read(int.from_bytes(rec[2:6], "little"), int.from_bytes(rec[10:14], "little"))
        pos = 0
        while pos < len(directory):
            size = directory[pos]
            if not size:
                pos = (pos // 2048 + 1) * 2048
                continue
            rec = directory[pos:pos + size]
            pos += size
            name = rec[33:33 + rec[32]].split(b";")[0]
            if name == wanted.encode("ascii"):
                return read(int.from_bytes(rec[2:6], "little"), int.from_bytes(rec[10:14], "little"))
    raise FileNotFoundError(wanted)


def measure_wave(path):
    with wave.open(str(path), "rb") as stream:
        if stream.getsampwidth() != 2:
            raise ValueError("Unexpected capture sample format")
        rate, channels = stream.getframerate(), stream.getnchannels()
        samples = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2").reshape(-1, channels)
    energy = np.max(np.abs(samples.astype(np.int32)), axis=1)
    active = np.flatnonzero(energy > 300)
    return dict(wav=str(path), sample_rate=rate, capture_seconds=len(samples) / rate,
                audible_seconds=float(active[-1] - active[0] + 1) / rate if len(active) else 0)


def verify(workspace, dosbox):
    root = workspace / ".tmp/raidy-voice-audio"
    runtime = root / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    for source in (workspace / "jpn-pc98-cd").iterdir():
        if source.is_file():
            shutil.copy2(source, runtime / source.name)
    raw = (workspace / "jpn-pc98-cd/ZSD").read_bytes()
    original_exe = (workspace / "jpn-pc98-cd/ZVA21.EXE").read_bytes()
    patched_exe, patch = patch_voice_fifo(original_exe)
    members = archive_members(raw)
    start = next(m for m in members if m["name"] == "START.ZSD")
    _, envelope = decode_member(raw[start["start"]:start["end"]])
    original_members = {m["name"]: raw[m["start"]:m["end"]] for m in members}
    voices = cd_file(workspace, "CDFILE.F01")
    header_offsets = {}
    for pos in range(2, int.from_bytes(voices[:2], "little") + 2, 16):
        record = voices[pos:pos + 16]
        header_offsets[record[:12].split(b"\0")[0].decode("ascii")] = int.from_bytes(record[12:16], "little")
    base_config = (workspace / "raidy-pc98-cd.conf").read_text(encoding="utf-8").rsplit("[autoexec]", 1)[0]
    base_config = re.sub(r"(?m)^output\s*=.*$", "output = surface", base_config)
    base_config = re.sub(r"(?m)^debuggerrun\s*=.*$", "debuggerrun = normal", base_config)
    environment = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
    cases = []
    for voice in ("A006", "A002", "A001"):
        offset = header_offsets[voice + ".SND"]
        payload_size = int.from_bytes(voices[offset + 12:offset + 16], "little")
        case = dict(voice=voice, source_samples=payload_size, expected_seconds=payload_size / 11025)
        decoded = b"\x00\x02\x97" + b"01\0\0\x66" + voice.encode("ascii") + b"\0\0\x67\xFF"
        data = dict(original_members, **{"START.ZSD": encode_member(decoded, envelope)})
        (runtime / "ZSD").write_bytes(pack_archive(raw, data))
        for variant, exe in (("original", original_exe), ("fixed", patched_exe)):
            (runtime / "ZVA21.EXE").write_bytes(exe)
            capture = root / voice / variant
            capture.mkdir(parents=True, exist_ok=True)
            config = re.sub(r"(?m)^captures\s*=.*$", lambda m: "captures = " + str(capture), base_config)
            config += (f'\n[autoexec]\n@echo off\nmount a "{runtime}"\n'
                       f'imgmount q "{workspace / "cd/Ikazuchi no Senshi Raidy.ccd"}" -t iso\n'
                       'a:\nZYX.COM\nDX-CAPTURE /A /-V /-D ZVA21 START\nexit\n')
            path = capture / "capture.conf"
            path.write_bytes(config.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"))
            before = set(capture.glob("*.wav"))
            process = subprocess.run([str(dosbox), "-nogui", "-noconsole", "-conf", str(path)],
                                     cwd=workspace, env=environment, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, timeout=30)
            (capture / "dosbox.log").write_bytes(process.stdout)
            waves = set(capture.glob("*.wav")) - before
            if process.returncode or len(waves) != 1:
                raise ValueError(f"Capture failed for {voice}/{variant}")
            case[variant] = measure_wave(waves.pop())
            print(f"{voice}/{variant}: {case[variant]['audible_seconds']:.3f}s audible", flush=True)
        if case["fixed"]["audible_seconds"] < case["expected_seconds"] - 0.2:
            raise ValueError(f"Patched speech remains truncated: {voice}")
        cases.append(case)
    report = dict(patch=patch, cases=cases, all_fixed_clips_full_length=True,
                  headless=True, system_volume_changed=False, source_files_unchanged=True)
    write_json(workspace / "reverse/raidy/cd/voice_audio_validation.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--dosbox", type=Path, default=Path("C:/DOSBox-X/dosbox-x.exe"))
    args = parser.parse_args()
    verify(args.workspace.resolve(), args.dosbox.resolve())


if __name__ == "__main__":
    main()
