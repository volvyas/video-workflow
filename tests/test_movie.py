"""`shorts movie`: 16:9 films of any genre, written as an outline and then scene by scene, filmed as long takes."""

import json

import pytest
from PIL import Image

from shorts import film, pipeline
from shorts.media import ffmpeg
from shorts.models import FilmScript
from shorts.stages.music import act_spans
from test_film import FILM, _legend
from test_pipeline_e2e import make_ctx

MOVIE = dict(FILM, motion_mock_speaks="true", film_voice_convert="false", movie_video_width=384,
             movie_video_height=216, movie_image_width=384, movie_image_height=216, movie_crossfade=0.5)


def test_movie_end_to_end(tmp_path):
    ctx = make_ctx(tmp_path, **MOVIE)
    run = film.create(ctx, "something in the river, 1966", "movie", minutes=0.5)
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    f = film.load(run)
    assert f.format == "movie" and f.aspect == "landscape" and f.style.startswith("1966")
    assert len(f.scenes) == 3 and len(f.shots) == 9 and len(f.acts) == 2
    # two takes a scene: the silent beat starts its own take, with its own keyframe
    assert [len(g) for g in film.take_groups(f)] == [2, 1] * 3
    assert all((run.path / "clips" / film.take_file(f, g)).exists() for g in film.take_groups(f))
    used = run.stage("motion").notes["providers"]
    assert all(v.endswith("+take") for v in used.values()), used
    with Image.open(run.scene_file("images", 0, "png")) as im:
        assert im.size == (384, 216)  # MOVIE_IMAGE_*, not the shorts' portrait size
    # silent beats: no words, their slot is their piece of the take
    timings = run.timings()
    silent = [i for i, s in enumerate(f.shots) if film.silent(s)]
    assert silent == [2, 5, 8]
    for i in silent:
        assert timings[i].slot == pytest.approx(ffmpeg.duration(run.scene_file("clips", i, "mp4")), abs=0.05)
    # one music cue per act, crossfaded
    assert [a for a, _ in act_spans(run)] == [1, 2]
    assert len(run.stage("music").notes["acts"]) == 2
    # landscape output, subtitles in an .srt and not burned in
    frame = tmp_path / "frame.png"
    ffmpeg.run(["-ss", "1", "-i", run.final_video, "-frames:v", "1", frame])
    with Image.open(frame) as im:
        assert im.size == (384, 216)
    srt = run.final_video.with_suffix(".srt").read_text()
    assert "Did you hear that, Mary?" in srt.replace("\n", " ") and "-->" in srt
    assert "Sub,," not in (run.path / "captions.ass").read_text()
    assert ",Title,," in (run.path / "captions.ass").read_text()  # the arched title card, letter by letter
    # the title card alone, transparent, to paste anywhere (the Screenshot button saves it too)
    from shorts import storyboard

    with Image.open(storyboard.title_png(run)) as im:
        assert im.mode == "RGBA" and im.getpixel((0, 0))[3] == 0 and im.getextrema()[3][1] == 255
    assert not (run.path / "title_only.ass").exists()


def test_movie_script_resumes_from_its_draft(tmp_path):
    ctx = make_ctx(tmp_path, **MOVIE)
    run = film.create(ctx, "a river town", "movie", minutes=0.5)
    pipeline.execute(ctx, [run], ["script"])
    draft = json.loads((run.path / film.MOVIE_DRAFT).read_text())
    assert set(draft["scenes"]) == {"1", "2", "3"}
    draft["scenes"]["2"]["shots"][0]["line"] = "Hand edited."
    (run.path / film.MOVIE_DRAFT).write_text(json.dumps(draft))
    run.invalidate("script")
    pipeline.execute(ctx, [run], ["script"])
    assert film.load(run).shots[3].line == "Hand edited."  # kept: only missing parts are written again


def test_a_movie_take_longer_than_the_limit_is_a_problem():
    d = _legend()
    d.update(format="movie", aspect="landscape")
    d["scenes"].append({"scene": 3, "setting": "a pier"})
    f = FilmScript.model_validate(d)
    for s in f.shots:
        s.seconds = 4
    assert not [p for p in film.problems(f, 12) if "take" in p]
    f.shots[1].seconds = 30
    assert any("new take" in p for p in film.problems(f, 12, whole=False))
    f.shots[1].new_take = True
    assert film.take_groups(f) == [[0], [1], [2]]


def test_a_movies_style_replaces_the_1950s_look():
    d = _legend()
    d.update(format="movie", aspect="landscape", style="1985 color film, suburban mystery")
    f = FilmScript.model_validate(d)
    prompt, _ = film.shot_prompt(f, 0)
    assert "1985 color film" in prompt and "1950s" not in prompt and "16:9" in prompt
    assert "modern clothes" not in film.negative(f)
    assert "1950s" in film.shot_prompt(FilmScript.model_validate(_legend()), 0)[0]  # shorts unchanged


def test_styled_motion_sets_and_restores_the_ltx_settings(tmp_path):
    from shorts.providers.motion.film_ltx import FilmLTXSettings

    ctx = make_ctx(tmp_path, **MOVIE)

    class P:
        settings = FilmLTXSettings()

    d = _legend()
    d.update(format="movie", aspect="landscape", style="1985 color film")
    p = P()
    with film.styled_motion(p, FilmScript.model_validate(d), ctx.app):
        assert (p.settings.width, p.settings.height) == (ctx.app.movie_ltx_width, ctx.app.movie_ltx_height)
        assert p.settings.style.startswith("1985") and "smartphone" not in p.settings.negative
    assert (p.settings.width, p.settings.height) == (576, 1024) and p.settings.style.startswith("1950s")


def test_hand_written_movie_script(tmp_path):
    ctx = make_ctx(tmp_path, **MOVIE)
    d = _legend()
    d.update(format="movie", aspect="landscape")
    run = film.create_from(ctx, FilmScript.model_validate(d))
    assert run.is_done("script") and film.load(run).format == "movie"
    assert film.load(run).shots[0].new_take  # the first shot always starts a take


def test_inserting_a_shot_moves_the_take_files_too(tmp_path):
    from shorts import storyboard

    ctx = make_ctx(tmp_path, **MOVIE)
    run = film.create(ctx, "a river town", "movie", minutes=0.5)
    clips = run.path / "clips"
    clips.mkdir(parents=True)
    for name in ("take_shot03.mp4", "scene_03.mp4", "take_shot01.mp4"):
        (clips / name).write_text(name)
    storyboard._shift_shot_files(run, 1)  # a shot inserted as the 2nd: the 3rd moves to the 4th
    assert (clips / "take_shot04.mp4").read_text() == "take_shot03.mp4"
    assert (clips / "scene_04.mp4").read_text() == "scene_03.mp4"
    assert (clips / "take_shot01.mp4").exists() and not (clips / "take_shot03.mp4").exists()


def test_regenerate_on_a_run_without_clips_makes_only_that_take(tmp_path):
    from shorts import storyboard

    ctx = make_ctx(tmp_path, **MOVIE)
    run = film.create(ctx, "a river town", "movie", minutes=0.5)
    pipeline.execute(ctx, [run], ["script", "review", "cast", "voice", "align", "music", "images"])
    f = film.load(run)
    storyboard.regenerate_clip(ctx, run, 3)  # shot 4: the second scene's first take
    made = sorted(p.name for p in (run.path / "clips").glob("*.mp4"))
    g = next(g for g in film.take_groups(f) if 3 in g)
    assert made == sorted([film.take_file(f, g)] + [f"scene_{i + 1:02d}.mp4" for i in g]), made


def test_segments_keep_the_picture_in_step_with_the_voices(tmp_path):
    """Each segment trimmed to its slot rounded down lost up to a frame: a 40-shot movie ended a second early."""
    from shorts.config import AppSettings
    from shorts.media.assemble import normalize_clip

    app = AppSettings(video_width=64, video_height=36, video_fps=30)
    src = tmp_path / "src.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc=size=64x36:rate=25:duration=3", "-pix_fmt", "yuv420p", src])
    slots, end, total = [1.01, 0.99, 1.02, 1.03, 0.98, 1.01], 0.0, 0
    for k, slot in enumerate(slots):
        frames = round((end + slot) * 30) - round(end * 30)
        end += slot
        seg = tmp_path / f"seg{k}.mp4"
        normalize_clip(app, src, slot, seg, frames=frames)
        total += round(ffmpeg.duration(seg) * 30)
    assert total == round(sum(slots) * 30)


def test_a_clip_a_hair_short_of_its_frames_is_padded(tmp_path):
    """The clip's length counts its sound, which can outlast the picture: a 1.64 s clip (1.60 s of picture) given
    50 frames at 30 fps was slowed for 1.64 s and came out 49 frames, and three such shots put the Mothman movie's
    picture 3 frames ahead of its voices."""
    from shorts.config import AppSettings
    from shorts.media.assemble import normalize_clip

    app = AppSettings(video_width=64, video_height=36, video_fps=30)
    src = tmp_path / "src.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc=size=64x36:rate=25:duration=1.6", "-f", "lavfi", "-i",
                "sine=duration=1.64", "-pix_fmt", "yuv420p", "-c:a", "aac", src])
    seg = tmp_path / "seg.mp4"
    normalize_clip(app, src, 1.64, seg, frames=50)
    assert round(ffmpeg.duration(seg) * 30) == 50
