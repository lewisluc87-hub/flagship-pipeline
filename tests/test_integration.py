"""Integration test: runs the REAL run_pipeline.py, unmodified, as a real
subprocess against stub tools that match the real CLIs' exact contracts,
plus a fake `yt_dlp` module standing in for the real download (no network
access needed/available in CI).

This is the same verification approach used to manually confirm the script
works, before it was ever run against real tools -- now permanent and
re-run on every push.
"""
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def run_pipeline_against_stubs(tmp_path, extra_args=None):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(FIXTURES / "fake_yt_dlp") + os.pathsep + env.get("PYTHONPATH", "")
    env["PATH"] = str(FIXTURES / "fake_bin") + os.pathsep + env.get("PATH", "")

    cmd = [
        sys.executable, str(REPO_ROOT / "run_pipeline.py"),
        "https://www.youtube.com/watch?v=fakeVID12345",
        "--output-dir", str(tmp_path),
        "--transcriber-path", str(FIXTURES / "stubs" / "transcribe.py"),
        "--waveform-script", str(FIXTURES / "stubs" / "render-waveform.js"),
    ]
    if extra_args:
        cmd.extend(extra_args)

    result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60, check=False)
    return result


def find_output_folder(tmp_path):
    matches = list(tmp_path.glob("fakeVID12345-*"))
    assert len(matches) == 1, f"Expected exactly one output folder, found: {matches}"
    return matches[0]


def test_full_pipeline_succeeds_with_all_stubs_working(tmp_path):
    result = run_pipeline_against_stubs(tmp_path, extra_args=["--keep-video"])
    assert result.returncode == 0, result.stdout + result.stderr

    folder = find_output_folder(tmp_path)
    assert (folder / "transcript.txt").exists()
    assert (folder / "summary.md").exists()
    assert (folder / "prompts.md").exists()
    assert (folder / "waveform.webm").exists()
    assert (folder / "source.mp4").exists()
    assert (folder / "index.md").exists()

    index_content = (folder / "index.md").read_text(encoding="utf-8")
    assert index_content.count("✅") == 3
    assert "❌" not in index_content


def test_video_is_deleted_by_default_without_keep_video_flag(tmp_path):
    result = run_pipeline_against_stubs(tmp_path)  # no --keep-video
    assert result.returncode == 0, result.stdout + result.stderr

    folder = find_output_folder(tmp_path)
    assert not (folder / "source.mp4").exists()

    index_content = (folder / "index.md").read_text(encoding="utf-8")
    assert "source.mp4" not in index_content


def test_pipeline_survives_a_failing_step_and_reports_it(tmp_path, monkeypatch):
    """A crashing video-to-prompt shouldn't take down the whole run -- the
    other two steps should still complete, and the failure should be
    clearly recorded."""
    failing_bin = tmp_path / "failing_bin"
    failing_bin.mkdir()
    failing_video2prompt = failing_bin / "video2prompt"
    failing_video2prompt.write_text(
        "#!/usr/bin/env python3\nimport sys\nprint('simulated crash', file=sys.stderr)\nsys.exit(1)\n",
        encoding="utf-8",
    )
    failing_video2prompt.chmod(0o755)

    env = os.environ.copy()
    env["PYTHONPATH"] = str(FIXTURES / "fake_yt_dlp") + os.pathsep + env.get("PYTHONPATH", "")
    # Put the failing stub FIRST on PATH so it shadows anything else named video2prompt.
    env["PATH"] = str(failing_bin) + os.pathsep + str(FIXTURES / "fake_bin") + os.pathsep + env.get("PATH", "")

    output_dir = tmp_path / "out"
    cmd = [
        sys.executable, str(REPO_ROOT / "run_pipeline.py"),
        "https://www.youtube.com/watch?v=fakeVID12345",
        "--output-dir", str(output_dir),
        "--transcriber-path", str(FIXTURES / "stubs" / "transcribe.py"),
        "--waveform-script", str(FIXTURES / "stubs" / "render-waveform.js"),
    ]
    result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60, check=False)

    # The overall run should report failure (non-zero exit)...
    assert result.returncode != 0
    # ...but the other two steps should have still completed.
    folder = find_output_folder(output_dir)
    assert (folder / "transcript.txt").exists()
    assert (folder / "waveform.webm").exists()
    assert not (folder / "prompts.md").exists()

    index_content = (folder / "index.md").read_text(encoding="utf-8")
    assert index_content.count("✅") == 2
    assert index_content.count("❌") == 1


def test_running_twice_in_a_row_does_not_crash_on_overwrite(tmp_path):
    """Regression test for a real bug: Path.rename() on Windows throws
    FileExistsError when the destination already exists (unlike POSIX,
    where rename() overwrites silently). This bit us on a real run after
    running the pipeline twice against the same video with --keep-video."""
    result1 = run_pipeline_against_stubs(tmp_path, extra_args=["--keep-video"])
    assert result1.returncode == 0, result1.stdout + result1.stderr

    result2 = run_pipeline_against_stubs(tmp_path, extra_args=["--keep-video"])
    assert result2.returncode == 0, result2.stdout + result2.stderr
    assert "FileExistsError" not in result2.stderr
