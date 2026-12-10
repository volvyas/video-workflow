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
    assert p1.voice_workflow == Path("workflows/film_action_h3_voice.json")
    assert h3.provider("motion", h3.app.film_motion_provider).voice_refs is ((ROOT / p1.voice_workflow).exists())
    assert not plain.provider("motion", plain.app.film_motion_provider).voice_refs  # LTX has no voice references
    assert h3.app.caption_font == plain.app.caption_font  # everything else as the comic profile


def test_h3_voice_workflow_takes_up_to_three_voices_and_pins_the_keyframe():
    from shorts.providers.motion.film_ltx import add_voices

    wf = template.load(ROOT / "workflows/film_action_h3_voice.json")
    need = template.placeholders(wf)
    assert need <= FILLED | {"voice_1"}, need - FILLED
    assert {"image", "prompt", "seed", "voice_1", "preview_prefix"} <= need
    kinds = {n["class_type"] for n in wf.values()}
    assert {"MiniMaxH3ReferenceToVideo", "MiniMaxH3AddGuide", "ModelAttentionBackend"} <= kinds
    filled = template.fill(wf, {k: 1 for k in need})
    add_voices(filled, ["b.wav", "c.wav"])
    ref = next(n for n in filled.values() if n["class_type"] == "MiniMaxH3ReferenceToVideo")["inputs"]
    loads = [ref[f"ref_audios.ref_audio_{k}"][0] for k in (1, 2, 3)]
    assert [filled[n]["inputs"]["audio"] for n in loads] == [1, "b.wav", "c.wav"]
    guide = next(n for n in filled.values() if n["class_type"] == "MiniMaxH3AddGuide")["inputs"]
    assert guide["frame_idx"] == 0 and filled["10"]["inputs"]["conditioning"][0] in filled


def test_a_speaking_take_with_voices_uses_the_voice_workflow(tmp_path, monkeypatch):
    for k in list(__import__("os").environ):
        if k.startswith(("MOTION_FILM_", "STYLE_PROFILE", "STYLES_DIR")):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(ROOT)  # the profile's workflow paths are relative to the repo
    env = tmp_path / "test.env"
    env.write_text(f"STYLES_DIR={ROOT / 'styles'}\nSTYLE_PROFILE=comic\n")
    h3 = Context(Env.load(env, "h3"))
    p = h3.provider("motion", h3.app.film_motion_provider)
    sent = []

    class Fake:
        def upload_image(self, path, name=None):
            return Path(path).name

        def run(self, wf, dest, kind="image", tick=None):
            sent.append(wf)
            dest.write_bytes(b"x")
            return dest

    p._client = Fake()
    key = tmp_path / "key.png"
    key.write_bytes(b"x")
    voices = [tmp_path / f"{n}_filmvoice.wav" for n in ("doctor", "betty")]
    kw = dict(image=key, prompt='The man says in the voice of <Audio 1>: "Hi."', camera="zoom_in", duration=3,
              seed=1, speech=True)
    p.animate(out_path=tmp_path / "a.mp4", voices=voices, **kw)
    p.animate(out_path=tmp_path / "b.mp4", **kw)  # no voices: the plain H3 workflow
    kinds = [{n["class_type"] for n in wf.values()} for wf in sent]
    assert "MiniMaxH3ReferenceToVideo" in kinds[0] and "MiniMaxH3ReferenceToVideo" not in kinds[1]
    audios = sorted(n["inputs"]["audio"] for n in sent[0].values() if n["class_type"] == "LoadAudio")
    assert audios == ["betty_filmvoice.wav", "doctor_filmvoice.wav"]
    ref = next(n for n in sent[0].values() if n["class_type"] == "MiniMaxH3ReferenceToVideo")["inputs"]
    assert "<Audio 1>" in ref["prompt"] and sent[0][ref["ref_audios.ref_audio_1"][0]]["inputs"]["audio"] == \
        "doctor_filmvoice.wav"
