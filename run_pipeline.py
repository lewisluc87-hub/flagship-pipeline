#!/usr/bin/env python3
"""
run_pipeline.py -- the flagship orchestrator.

Takes one YouTube URL and chains together three separately-built tools into
one output folder:

  1. youtube-transcriber  -> transcript.txt + summary.md   (captions/whisper)
  2. video-to-prompt       -> prompts.md                    (scene breakdown)
  3. waveform-generator    -> waveform.webm                 (headless render)

Design notes:
- This script downloads the actual video file itself (yt-dlp), since
  youtube-transcriber only ever downloads audio (and only as a Whisper
  fallback for videos with no captions) -- it never keeps a video file,
  and video-to-prompt's CV analysis needs one.
- The same downloaded video file is handed to both video-to-prompt and the
  waveform renderer. ffmpeg demuxes audio from an mp4 automatically, so no
  separate audio-extraction step is needed for the waveform step.
- Each of the three steps is treated as a separately-failing unit: if one
  tool errors out, the pipeline still attempts the remaining steps and
  reports a clear summary at the end, rather than aborting everything.
- youtube-transcriber and video-to-prompt are assumed to be sibling repos
  (paths below are configurable via flags); video-to-prompt is assumed to
  already be `pip install -e .`'d so the `video2prompt` command is on PATH.

Usage:
  python run_pipeline.py "https://www.youtube.com/watch?v=VIDEO_ID"

Common flags:
  --output-dir DIR          base output directory (default: pipeline-output)
  --transcriber-path PATH   path to youtube-transcriber/transcribe.py
  --waveform-script PATH    path to waveform-generator/render-waveform.js
  --mode video_prompt|breakdown   video-to-prompt mode (default: breakdown)
  --no-llm                  pass through to video-to-prompt (skip API calls)
  --with-audio              pass through to the waveform renderer
  --keep-video              keep the downloaded source video (deleted by default)
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


# ---------------------------------------------------------------------------
# Slug logic copied to match youtube-transcriber's folder naming exactly,
# so both tools' outputs land in the same consolidated folder by construction.
# ---------------------------------------------------------------------------
def slugify(text: str, max_len: int = 60) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return slug[:max_len].rstrip("-") or "untitled"


@dataclass
class StepResult:
    name: str
    ok: bool
    detail: str = ""


def run_cmd(cmd: list[str], step_name: str) -> StepResult:
    """Run a subprocess, streaming its output live, and report pass/fail."""
    print(f"\n{'=' * 60}\n  {step_name}\n{'=' * 60}")
    print(f"$ {' '.join(cmd)}\n")
    try:
        result = subprocess.run(cmd, check=False)
    except FileNotFoundError as e:
        return StepResult(step_name, False, f"Command not found: {e}")
    if result.returncode != 0:
        return StepResult(step_name, False, f"Exited with code {result.returncode}")
    return StepResult(step_name, True)


def fetch_metadata_and_download_video(url: str, video_out_path: Path) -> dict:
    """Download the actual video file and return its yt-dlp metadata dict.

    Uses the yt-dlp Python API directly (not a subprocess) so we get the
    metadata dict back in the same call, rather than parsing CLI output.
    """
    import yt_dlp

    opts = {
        "quiet": True,
        "no_warnings": True,
        "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "outtmpl": str(video_out_path),
        "merge_output_format": "mp4",
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
    return info


def write_index(folder: Path, meta: dict, step_results: list[StepResult], video_kept: bool) -> None:
    lines = [
        f"# {meta.get('title', 'Untitled')}",
        "",
        f"- **Channel:** {meta.get('channel') or meta.get('uploader', 'unknown')}",
        f"- **URL:** {meta.get('webpage_url', '')}",
        f"- **Duration:** {int(meta.get('duration') or 0)}s",
        "",
        "## Pipeline results",
        "",
    ]
    for r in step_results:
        status = "✅" if r.ok else "❌"
        line = f"- {status} **{r.name}**"
        if not r.ok:
            line += f" — {r.detail}"
        lines.append(line)
    lines.append("")
    lines.append("## Files in this folder")
    lines.append("")
    lines.append("- `transcript.txt` / `transcript.srt` — full transcript (from youtube-transcriber)")
    lines.append("- `summary.md` — AI summary of the transcript, if an API key was configured")
    lines.append("- `prompts.md` — scene-by-scene breakdown (from video-to-prompt)")
    lines.append("- `waveform.webm` — reactive waveform video (from waveform-generator), drop into your editor with Screen/Lighten blend mode")
    if video_kept:
        lines.append("- `source.mp4` — the downloaded source video")
    (folder / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the full transcript + prompts + waveform pipeline on one YouTube video.")
    parser.add_argument("url", help="YouTube video URL")
    parser.add_argument("--output-dir", default="pipeline-output", help="Base output directory (default: pipeline-output)")
    parser.add_argument("--transcriber-path", default="../youtube-transcriber/transcribe.py", help="Path to youtube-transcriber's transcribe.py")
    parser.add_argument("--waveform-script", default="../waveform-generator/render-waveform.js", help="Path to waveform-generator's render-waveform.js")
    parser.add_argument("--mode", default="breakdown", choices=["breakdown", "video_prompt"], help="video-to-prompt mode (default: breakdown)")
    parser.add_argument("--no-llm", action="store_true", help="Pass --no-llm through to video-to-prompt (skip API calls)")
    parser.add_argument("--with-audio", action="store_true", help="Pass --with-audio through to the waveform renderer")
    parser.add_argument("--keep-video", action="store_true", help="Keep the downloaded source video (deleted by default)")
    args = parser.parse_args()

    transcriber_path = Path(args.transcriber_path).resolve()
    waveform_script = Path(args.waveform_script).resolve()
    base_output = Path(args.output_dir).resolve()
    base_output.mkdir(parents=True, exist_ok=True)

    # --- Step 0: download the video (needed by both video-to-prompt and waveform) ---
    print(f"\n{'=' * 60}\n  Downloading video\n{'=' * 60}")
    tmp_video_path = base_output / "_downloading.%(ext)s"
    try:
        meta = fetch_metadata_and_download_video(args.url, tmp_video_path)
    except Exception as e:  # noqa: BLE001 - yt-dlp can raise many different exception types; all should surface as one clear fatal message rather than crash
        print(f"Fatal: could not download video: {e}", file=sys.stderr)
        return 1

    video_id = meta.get("id", "unknown")
    title = meta.get("title", video_id)
    folder = base_output / f"{video_id}-{slugify(title)}"
    folder.mkdir(parents=True, exist_ok=True)

    # yt-dlp resolves the real extension after merging; find what it actually wrote.
    downloaded = list(base_output.glob("_downloading.*"))
    if not downloaded:
        print("Fatal: video download appears to have produced no file.", file=sys.stderr)
        return 1
    video_path = folder / "source.mp4"
    os.replace(downloaded[0], video_path)
    print(f"Downloaded: {meta.get('title')} ({meta.get('duration')}s) -> {video_path}")

    step_results: list[StepResult] = []

    # --- Step 1: transcript + summary ---
    step_results.append(run_cmd(
        [sys.executable, str(transcriber_path), args.url, "--output-dir", str(base_output)],
        "youtube-transcriber (transcript + summary)",
    ))
    # transcribe.py writes into base_output/<id>-<slug>/ using its own slugify,
    # which is byte-for-byte identical to ours, so its output lands in `folder`
    # automatically -- nothing to move.

    # --- Step 2: scene-by-scene prompts ---
    v2p_cmd = ["video2prompt", str(video_path), "--mode", args.mode, "--output", str(folder / "prompts.md")]
    if args.no_llm:
        v2p_cmd.append("--no-llm")
    step_results.append(run_cmd(v2p_cmd, "video-to-prompt (scene breakdown)"))

    # --- Step 3: waveform render ---
    wf_cmd = ["node", str(waveform_script), str(video_path), str(folder / "waveform.webm")]
    if args.with_audio:
        wf_cmd.append("--with-audio")
    step_results.append(run_cmd(wf_cmd, "waveform-generator (headless render)"))

    if not args.keep_video:
        video_path.unlink(missing_ok=True)

    write_index(folder, meta, step_results, video_kept=args.keep_video)

    print(f"\n{'=' * 60}")
    print(f"  Done: {folder}/")
    print(f"{'=' * 60}")
    for r in step_results:
        print(f"  {'✅' if r.ok else '❌'} {r.name}")

    return 0 if all(r.ok for r in step_results) else 1


if __name__ == "__main__":
    sys.exit(main())
