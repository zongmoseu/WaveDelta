"""Generate a single offline file without string interpolation into JavaScript."""

import json
from pathlib import Path


def render(report):
    root = Path(__file__).parent / "assets"

    def read(name):
        return (root / name).read_text(encoding="utf8")

    payload = json.dumps(
        report, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).replace("<", r"\u003c")
    return (
        read("template.html")
        .replace("/*@license*/", read("MIT.txt").strip())
        .replace("/*@css*/", read("style.css"))
        .replace("/*@js*/", read("viewer.js"))
        .replace("/*@data*/", payload)
    )
