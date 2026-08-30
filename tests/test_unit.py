"""Unit tests for the pure, side-effect-free functions in run_pipeline.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from run_pipeline import StepResult, slugify, write_index

# ---------- slugify ----------

def test_slugify_basic_title():
    assert slugify("Descript Doesn't Have Its Own AI... Here's Proof") == "descript-doesn-t-have-its-own-ai-here-s-proof"


def test_slugify_matches_youtube_transcriber_exactly():
    """This must stay byte-for-byte identical to youtube-transcriber's own
    slugify, since the pipeline relies on both tools computing the same
    folder name independently, without either passing it to the other."""
    assert slugify("Hello, World! 123") == "hello-world-123"


def test_slugify_truncates_to_max_len():
    long_title = "a" * 100
    result = slugify(long_title, max_len=60)
    assert len(result) <= 60


def test_slugify_empty_string_falls_back():
    assert slugify("") == "untitled"


def test_slugify_only_punctuation_falls_back():
    assert slugify("???...!!!") == "untitled"


# ---------- write_index ----------

def test_write_index_all_steps_succeeded(tmp_path):
    meta = {
        "title": "Test Video",
        "channel": "Test Channel",
        "webpage_url": "https://youtube.com/watch?v=abc123",
        "duration": 32,
    }
    results = [
        StepResult("youtube-transcriber (transcript + summary)", True),
        StepResult("video-to-prompt (scene breakdown)", True),
        StepResult("waveform-generator (headless render)", True),
    ]
    write_index(tmp_path, meta, results, video_kept=False)

    content = (tmp_path / "index.md").read_text(encoding="utf-8")
    assert "# Test Video" in content
    assert "Test Channel" in content
    assert "32s" in content
    assert content.count("✅") == 3
    assert "❌" not in content
    assert "source.mp4" not in content  # video_kept=False -> shouldn't be listed


def test_write_index_reports_failure_with_reason(tmp_path):
    meta = {"title": "T", "channel": "C", "webpage_url": "u", "duration": 10}
    results = [
        StepResult("youtube-transcriber (transcript + summary)", True),
        StepResult("video-to-prompt (scene breakdown)", False, "Exited with code 1"),
        StepResult("waveform-generator (headless render)", True),
    ]
    write_index(tmp_path, meta, results, video_kept=False)

    content = (tmp_path / "index.md").read_text(encoding="utf-8")
    assert content.count("✅") == 2
    assert content.count("❌") == 1
    assert "Exited with code 1" in content


def test_write_index_lists_source_video_when_kept(tmp_path):
    meta = {"title": "T", "channel": "C", "webpage_url": "u", "duration": 10}
    write_index(tmp_path, meta, [], video_kept=True)
    content = (tmp_path / "index.md").read_text(encoding="utf-8")
    assert "source.mp4" in content


def test_write_index_handles_missing_channel_field(tmp_path):
    """meta.get('channel') can be None for some videos; falls back to uploader."""
    meta = {"title": "T", "uploader": "Fallback Uploader", "webpage_url": "u", "duration": 10}
    write_index(tmp_path, meta, [], video_kept=False)
    content = (tmp_path / "index.md").read_text(encoding="utf-8")
    assert "Fallback Uploader" in content
