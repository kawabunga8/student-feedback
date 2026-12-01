#!/usr/bin/env python3
"""Transcribe every video under <src>/<student>/... locally (faster-whisper + ffmpeg). Nothing leaves this Mac.

Writes <out>/<student>/<relative path>.txt: first line duration_s=..., then timed segments. Re-runnable (skips existing).
Also writes <out>/summary.tsv: student, file, duration_s, spoken_words.

  /Users/shingokawamura/Repos-folder/cle10-elevator-pitch/tools/venv/bin/python tools/transcribe_scales.py <src> <out>
"""
import os, subprocess, sys
from pathlib import Path
import numpy as np
from faster_whisper import WhisperModel

VIDEO = {".mov", ".mp4", ".webm", ".m4v"}
src, out = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser()
model = WhisperModel("small", device="cpu", compute_type="int8")


def load(f):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


rows = []
files = sorted(p for p in src.rglob("*") if p.suffix.lower() in VIDEO and not p.name.startswith("."))
for i, f in enumerate(files, 1):
    rel = f.relative_to(src)
    dest = out / rel.parent / (rel.name + ".txt")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        if dest.exists():
            head = dest.read_text().splitlines()
            dur = head[0].split("=")[1]
            words = sum(len(l.split("] ", 1)[-1].split()) for l in head[1:])
        else:
            audio = load(f)
            segs, _ = model.transcribe(audio, language="en", vad_filter=True)
            lines = [f"[{s.start:6.1f}-{s.end:6.1f}] {s.text.strip()}" for s in segs]
            dur = f"{len(audio) / 16000:.1f}"
            dest.write_text(f"duration_s={dur}\n" + "\n".join(lines) + "\n")
            words = sum(len(l.split("] ", 1)[-1].split()) for l in lines)
        rows.append((rel.parts[0], str(Path(*rel.parts[1:])), dur, str(words)))
        print(f"[{i}/{len(files)}] {rel} {dur}s {words} words", flush=True)
    except Exception as e:  # keep going; report at the end
        rows.append((rel.parts[0], str(Path(*rel.parts[1:])), "ERROR", str(e)[:80]))
        print(f"[{i}/{len(files)}] FAILED {rel}: {str(e)[:100]}", flush=True)
out.mkdir(parents=True, exist_ok=True)
(out / "summary.tsv").write_text("student\tfile\tduration_s\tspoken_words\n" + "\n".join("\t".join(r) for r in rows) + "\n")
print("done", len(rows), "files; summary at", out / "summary.tsv")
