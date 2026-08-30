"""Fake yt_dlp for testing run_pipeline.py's download step without network access."""
import shutil
from pathlib import Path

SAMPLE_VIDEO = Path(__file__).resolve().parent.parent.parent / "sample.mp4"


class YoutubeDL:
    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=True):
        if download:
            outtmpl = self.opts["outtmpl"]
            # Real yt-dlp resolves %(ext)s itself; mimic that by writing .mp4 directly.
            dest = outtmpl.replace("%(ext)s", "mp4")
            shutil.copy(SAMPLE_VIDEO, dest)
        return {
            "id": "fakeVID12345",
            "title": "A Fake Test Video: Does The Pipeline Work?",
            "channel": "Test Channel",
            "duration": 2,
            "webpage_url": url,
        }
