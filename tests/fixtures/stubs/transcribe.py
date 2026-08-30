#!/usr/bin/env python3
"""Stub standing in for youtube-transcriber/transcribe.py -- same CLI contract,
same slugify/folder-naming logic, writes plausible dummy outputs."""
import argparse
import re
from pathlib import Path


def slugify(text, max_len=60):
    slug = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return slug[:max_len].rstrip("-") or "untitled"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--output-dir", default="output")
    parser.add_argument("--srt", action="store_true")
    parser.add_argument("--no-summary", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--whisper-model", default="base")
    parser.add_argument("--force-whisper", action="store_true")
    args = parser.parse_args()

    # Same video_id/title our fake yt_dlp returns, hardcoded here since this
    # stub doesn't do its own metadata lookup.
    folder = Path(args.output_dir) / f"fakeVID12345-{slugify('A Fake Test Video: Does The Pipeline Work?')}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "transcript.txt").write_text("[00:00:00] This is a fake transcript for testing.\n", encoding="utf-8")
    (folder / "summary.md").write_text("# Fake Summary\n\nThis is a stubbed summary.\n", encoding="utf-8")
    print(f"Done. Output written to: {folder}/")


if __name__ == "__main__":
    main()
