"""Auto-marking of LTX image-to-video jobs pulled from ComfyUI (for the LTX-2.5 switch)."""

import json
from pathlib import Path

import pytest

from shorts.comfy import template
from shorts.comfy.ltx_mark import MarkError, mark_ltx

RAW = {"image": "queen.png", "audio": "voice.mp3", "prompt": "A woman walks.", "seconds": 5, "width": 1280,
       "height": 720, "fps": 25, "seed": 42, "negative": "pc game, console game, video game, cartoon, childish, ugly",
       "enhance": False, "filename_prefix": "video/LTX"}


def _raw(path: str) -> dict:
    """Our marked LTX-2.3 workflows with the placeholders put back to template-like values (as pulled)."""
    wf = template.load(Path(path))
    raw = RAW | {"seconds": 9.0} if "lipsync" in path else RAW
    return template.fill(wf, {k: raw[k] for k in template.placeholders(wf)})


@pytest.mark.parametrize("path", ["workflows/film_action_ltx23.json", "workflows/film_lipsync_ltx23.json"])
def test_mark_finds_every_input_again(path):
    want = template.placeholders(template.load(Path(path)))
    wf = _raw(path)
    mark_ltx(wf)
    assert template.placeholders(wf) == want


def test_mark_refuses_a_non_ltx_job():
    with pytest.raises(MarkError):
        mark_ltx(json.loads('{"1": {"class_type": "SaveImage", "inputs": {"filename_prefix": "x", "images": ["2", 0]}}}'))
