"""Parallax motion: layer split, caching, fallback without a clear subject, storyboard choice."""

from pathlib import Path

import pytest
from PIL import Image

from shorts import pipeline, storyboard
from shorts.media import ffmpeg
from test_pipeline_e2e import make_ctx, new_run

PX = dict(motion_secondary="parallax", motion_parallax_cutout="mock", motion_parallax_fill="blur",
          review_enabled="false", image_qa_enabled="false", llm_mock_scenes=2)
LAMA = Path(__file__).resolve().parents[1] / "models" / "lama.onnx"


def test_scenes_without_ai_motion_use_parallax(tmp_path):
    ctx = make_ctx(tmp_path, motion_scenes="first:1", **PX)
    run = new_run(ctx)
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    used = run.stage("motion").notes["providers"]
    assert used["1"].startswith("mock") and used["2"] == "parallax:mock+blur"
    clip = run.path / "clips" / "scene_02.mp4"
    assert ffmpeg.duration(clip) == pytest.approx(run.timings()[1].slot, abs=0.15)
    assert len(list((run.path / "layers").glob("*_bg.png"))) == 1  # only the parallax scene was split


def test_no_clear_subject_falls_back_to_ken_burns(tmp_path):
    ctx = make_ctx(tmp_path, motion_scenes="none", motion_parallax_max_subject=0.05, **PX)
    run = new_run(ctx)
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    notes = run.stage("motion").notes
    assert all(v.startswith("kenburns") for v in notes["providers"].values())
    assert "subject covers" in notes["errors"]["1"]


def test_storyboard_choice_and_layer_cache(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", **PX)  # MOTION_SCENES=all: AI motion by default
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    storyboard.set_motion(run, 0, "parallax")
    storyboard.approve(run)
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    used = run.stage("motion").notes["providers"]
    assert used["1"] == "parallax:mock+blur" and used["2"].startswith("mock")
    layer_files = sorted(p.name for p in (run.path / "layers").iterdir())
    px = ctx.motion(secondary=True)
    px.layers(run.path / "images" / "scene_01.png", run.path / "layers")  # second call: from the cache
    assert sorted(p.name for p in (run.path / "layers").iterdir()) == layer_files
    with pytest.raises(ValueError):
        storyboard.set_motion(run, 0, "warp")


@pytest.mark.skipif(not LAMA.exists(), reason="models/lama.onnx not downloaded")
def test_lama_fill_paints_over_the_subject(tmp_path):
    pytest.importorskip("onnxruntime")
    ctx = make_ctx(tmp_path, **(PX | {"motion_parallax_fill": "lama", "motion_parallax_lama_model": str(LAMA)}))
    img = Image.new("RGB", (216, 384), (30, 90, 160))
    img.paste((250, 220, 40), (70, 130, 146, 254))  # a yellow "subject" in the middle (inside the mock ellipse)
    path = tmp_path / "scene.png"
    img.save(path)
    bg, fg, share, _ = ctx.motion(secondary=True).layers(path, tmp_path / "layers")
    r, g, b = bg.getpixel((108, 192))
    assert b > 100 and r < 150  # the yellow block is painted over with the blue surroundings
    assert fg.mode == "RGBA" and 0.05 < share < 0.3


def test_accent_word_timing_and_fallback(tmp_path):
    from shorts.stages.visuals import pick_accent, scene_accents

    assert pick_accent("Your gut lining renews every 4 days.") == "4"
    assert pick_accent("You are technically dying right now.") == "dying"  # no -ly adverbs, no filler
    ctx = make_ctx(tmp_path, **PX)
    run = new_run(ctx)
    pipeline.execute(ctx, [run], ["script", "voice", "align"])
    sc, t = run.script().scenes[1], run.timings()[1]
    sc.accent = "interesting"
    (a,) = scene_accents(run, sc, t.start, t.duration)
    word = next(w for w in run.words() if w.start >= t.start - 0.05 and w.word.strip(".,").lower() == "interesting")
    assert a == pytest.approx(word.start - t.start, abs=0.01)
    sc.accent = "absent"
    assert scene_accents(run, sc, t.start, t.duration) == ()


def test_punch_and_particles_change_the_picture(tmp_path):
    import numpy as np

    ctx = make_ctx(tmp_path, **PX)
    img = Image.new("RGB", (216, 384), (20, 40, 80))
    img.paste((240, 200, 60), (70, 130, 146, 254))
    src = tmp_path / "images" / "scene.png"
    src.parent.mkdir()
    img.save(src)
    (tmp_path / "clips").mkdir()
    px = ctx.motion(secondary=True)

    def frame_at(name, sec, **kw):
        out = tmp_path / "clips" / f"{name}.mp4"
        px.animate(image=src, prompt="", camera="zoom_in", duration=2.0, seed=3, out_path=out, **kw)
        png = tmp_path / f"{name}.png"
        ffmpeg.run(["-ss", f"{sec}", "-i", out, "-frames:v", "1", png])
        return np.asarray(Image.open(png), np.float32)

    px.settings.particles = 0
    plain = frame_at("plain", 1.2)
    punched = frame_at("punch", 1.2, accents=(1.0,))
    assert np.abs(punched - plain).mean() > 1.0  # the subject is bigger right after the accent
    px.settings.particles = 40
    assert np.abs(frame_at("motes", 1.2) - plain).mean() > 0.2
