"""The "h3" style profile (2026-12-09): films rendered with MiniMax H3 through the same film motion provider.
The workflow must only use placeholders the provider fills, and the profile must switch the provider's settings
for that run while the default stays LTX."""
from pathlib import Path

from shorts.comfy import template
from shorts.config import Env
from shorts.context import Context

ROOT = Path(__file__).resolve().parents[1]
# what FilmLTX.animate fills for an action/speech shot (values it offers; a workflow may use any subset)
FILLED = {"image", "seed", "width", "height", "fps", "seconds", "negative", "filename_prefix", "enhance", "prompt",
          "preview_prefix"}


def test_h3_workflow_placeholders_are_filled_by_the_film_provider():
    wf = template.load(ROOT / "workflows/film_action_h3.json")
    need = template.placeholders(wf)
    assert need <= FILLED, need - FILLED
    assert {"image", "prompt", "seed", "seconds"} <= need
    kinds = {n["class_type"] for n in wf.values()}
    assert "MiniMaxH3ImageToVideo" in kinds and "ModelAttentionBackend" in kinds  # kitchen attention is on
    filled = template.fill(wf, {k: 1 for k in need})
    assert not template.placeholders(filled)


def test_h3_profile_switches_only_the_film_motion(tmp_path, monkeypatch):
    for k in list(__import__("os").environ):
        if k.startswith(("MOTION_FILM_", "STYLE_PROFILE", "COMFY_TIMEOUT", "STYLES_DIR", "FILM_TEXT_CHECK", "FILM_MIN_MOTION")):
            monkeypatch.delenv(k, raising=False)
    env = tmp_path / "test.env"
    env.write_text(f"STYLES_DIR={ROOT / 'styles'}\nSTYLE_PROFILE=comic\n")
    plain = Context(Env.load(env))
    h3 = Context(Env.load(env, "h3"))
    p0 = plain.provider("motion", plain.app.film_motion_provider).settings
    p1 = h3.provider("motion", h3.app.film_motion_provider).settings
    assert "ltx" in str(p0.action_workflow)
    assert p1.action_workflow == Path("workflows/film_action_h3.json")
    assert (p1.width, p1.height, p1.fps, p1.max_seconds, p1.lead_in) == (768, 1344, 24, 15, 0.0)
    assert not (ROOT / p1.lipsync_workflow).exists()  # H3 speaks the line itself, no lip-sync pass
    assert h3.app.comfy_timeout > plain.app.comfy_timeout
    assert plain.app.film_text_check and not h3.app.film_text_check  # H3 never wrote text; LTX does
    assert h3.app.film_min_motion < 0.79 < plain.app.film_min_motion  # GRAVITY's moving takes passed
    assert h3.app.caption_font == plain.app.caption_font  # everything else as the comic profile
