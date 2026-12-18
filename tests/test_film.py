"""`shorts film`: film script, cast, per-character voices, reference shots, motion per shot kind, film assembly."""

import json
from pathlib import Path

import pytest

from shorts import film, pipeline, storyboard
from shorts.comfy.klein import klein_edit_graph
from shorts.media import ffmpeg
from shorts.models import FilmScript
from shorts.run import Run
from test_pipeline_e2e import make_ctx

FILM = dict(film_target_seconds=10, film_image_provider="mock", film_motion_provider="mock", motion_mock_audio="true",
            motion_secondary="parallax", motion_parallax_cutout="mock", motion_parallax_fill="blur",
            llm_mock_scenes=4, film_min_shot_seconds=1.0)


def test_film_end_to_end(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a grey alien lands in a desert town", "trailer", "auto")
    import re
    assert re.match(r"\d{8}_[a-z]", run.id)  # films: the date only (yyyymmdd), no time
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    f = film.load(run)
    assert run.manifest.kind == "film" and f.format == "trailer" and len(f.shots) == 4
    # derived script: one scene per shot, title and tagline cards
    sc = run.script().scenes
    assert [s.narration for s in sc] == [s.line for s in f.shots]
    assert sc[0].on_screen_text == "THEY CAME FROM BEYOND!" and sc[-1].on_screen_text == "NO ONE WAS READY"
    # cast: portraits and voice samples (narrator type has none)
    assert film.portrait(run, "hero").exists() and film.portrait(run, "alien").exists()
    assert film.voice_sample(run, "hero").exists()
    # voices: the alien line got the alien effect (pitched down = a longer file than the plain voice would be)
    assert film.voice_for(run, 2) == (film.voice_sample(run, "alien"), "alien")
    assert film.voice_for(run, 0) == (film.voice_sample(run, "narrator"), "announcer")  # the deep trailer voice
    # motion: quiet -> parallax, others -> the film provider; action shots keep their sound
    used = run.stage("motion").notes["providers"]
    assert all(v.startswith("mock") for v in used.values())  # every film shot gets real motion
    assert run.stage("motion").notes["sound"] == {"1": True, "2": False, "3": False, "4": True}  # not lip-synced ones
    assert [c.name for c, _, _ in film.clip_sounds(run)] == ["scene_01.mp4", "scene_04.mp4"]
    assert run.final_video.exists() and ffmpeg.has_audio(run.final_video)
    assert run.stage("review").status == "done" and not (run.path / "review.json").exists()


def test_film_script_repairs_and_problems(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.shots[1].characters = ["hero", "ghost", "alien", "hero"]
    f.shots[2].speaker = "nobody"
    issues = film.problems(f, 10)
    assert any("ghost" in i for i in issues) and any("nobody" in i for i in issues)
    film._clean(f)
    assert f.shots[1].characters == ["hero", "alien"] and f.shots[2].speaker == "narrator"
    assert f.shots[2].kind == "action"  # a narrator line can't be a lip-synced dialogue shot


def test_shot_prompt_uses_reference_numbers(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.shots[0].characters = ["alien"]
    f.shots[0].image_prompt = "HERO and ALIEN in a desert at night"  # HERO named without a portrait
    prompt, refs = film.shot_prompt(f, 0)
    assert refs == ["alien"]
    assert "the character from image 1" in prompt and "Dr. Carter" in prompt and "HERO" not in prompt


def test_klein_graph_chains_every_reference():
    g = klein_edit_graph(refs=["a.png", "b.png"], prompt="p", width=768, height=1344, seed=1)
    assert g["guider"]["inputs"]["positive"] == ["rpos1", 0] and g["rpos1"]["inputs"]["conditioning"] == ["rpos0", 0]
    assert g["rneg1"]["inputs"]["conditioning"] == ["rneg0", 0]
    assert [g[f"load{i}"]["inputs"]["image"] for i in range(2)] == ["a.png", "b.png"]
    assert "load0" not in klein_edit_graph(refs=[], prompt="p", width=64, height=64, seed=1)


def test_revoicing_a_film_line_redoes_its_clip(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    storyboard.approve(run)
    pipeline.execute(ctx, [run])
    run.invalidate("voice")
    assert not (run.path / "clips").exists()  # lip-synced clips depend on the voice in films


@pytest.mark.parametrize("effect", ["alien", "robot", "radio", "announcer"])
def test_voice_effects_render(tmp_path, effect):
    wav = tmp_path / "v.wav"
    ffmpeg.run(["-f", "lavfi", "-i", "sine=frequency=200:duration=1", "-ac", "1", wav])
    assert film.apply_voice_effect(wav, effect) == pytest.approx(1.0, abs=0.15)


def test_grade_filters_are_valid(tmp_path):
    src = tmp_path / "in.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc=size=216x384:rate=10:duration=1", "-pix_fmt", "yuv420p", src])
    for look in ("technicolor", "black_and_white"):
        out = tmp_path / f"{look}.mp4"
        ffmpeg.run(["-i", src, "-vf", film.grade_filter(look) + ",scale=216:384", out])
        assert ffmpeg.duration(out) == pytest.approx(1.0, abs=0.15)
    assert json.loads(json.dumps(film.LOOKS))


def test_reroll_of_a_film_shot_uses_the_cast(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    seen = []
    gen = ctx.provider("image", "mock")
    orig = gen.generate
    gen.generate = lambda **kw: (seen.append(kw), orig(**kw))[1]
    storyboard.reroll(ctx, run, 2, prompt="ALIEN and HERO shake hands at the counter")
    assert film.load(run).shots[2].image_prompt == "ALIEN and HERO shake hands at the counter"
    assert run.script().scenes[2].image_prompt == "ALIEN and HERO shake hands at the counter"
    assert [p.name for p in seen[-1]["refs"]] == ["alien.png", "hero.png"]


def test_damage_overlay_is_cached_and_transparent(tmp_path):
    import subprocess

    import numpy as np

    p = film.damage_overlay(108, 192, 10, seconds=2, cache_dir=tmp_path)
    assert film.damage_overlay(108, 192, 10, seconds=2, cache_dir=tmp_path) == p  # cached
    raw = subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-i", str(p), "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, 192, 108, 4)
    assert len(a) == 20 and (a[..., 3] == 0).mean() > 0.95  # mostly clear: damage is sparse


def test_film_captions_title_and_subtitles(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    ass = (run.path / "captions.ass").read_text()
    assert "Style: Title,Ultra," in ass and "\\frz" in ass and "NO ONE WAS READY" in ass  # arched title, tagline
    assert ",Sub,,0,0,0,,{\\i1}" in ass  # narrator lines in italics
    assert "\\c&H" not in ass.split("[Events]")[1].split("Title")[0]  # no karaoke word highlighting


def test_hook_caption_over_the_first_second(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    assert ",Hook,," not in (run.path / "captions.ass").read_text()  # the mock script has no hook
    assert storyboard.edit_hook(run, "  caveman   barber ") == "caveman barber"
    assert storyboard.summary(run)["hook"] == "caveman barber"
    pipeline.execute(ctx, [run], ["assemble"], force={"assemble"})
    events = (run.path / "captions.ass").read_text().split("[Events]")[1]
    hook = next(x for x in events.splitlines() if ",Hook,," in x)
    assert hook.startswith("Dialogue: 4,0:00:00.00,") and "CAVEMAN" in hook and "BARBER" in hook
    title_start = next(x for x in events.splitlines() if ",Title,," in x).split(",")[1]
    assert hook.split(",")[2] <= title_start  # gone before the title card
    off = make_ctx(tmp_path, film_hook="false", **FILM)
    pipeline.execute(off, [run], ["assemble"], force={"assemble"})
    assert ",Hook,," not in (run.path / "captions.ass").read_text()


def test_reset_after_approval_keeps_clip_records(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    storyboard.approve(run)
    pipeline.execute(ctx, [run])
    before = dict(run.stage("motion").notes)
    storyboard.set_motion(run, 1, "still")  # drops clip 2 only and needs a new approval
    notes = run.stage("motion").notes
    assert notes["providers"] == before["providers"] and notes["sound"] == before["sound"]
    storyboard.approve(run)
    pipeline.execute(ctx, [run])
    notes = run.stage("motion").notes
    assert notes["sound"]["1"] is True and notes["providers"]["1"].startswith("mock")  # kept clip keeps its record


def test_motion_prompt_has_no_names_or_text_actions(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.shots[0].action = "HERO waves at ALIEN"
    p = film.motion_prompt(f, 0)
    assert "Dr. Carter" not in p and "HERO" not in p and "the man waves at the alien" in p.lower()
    f.shots[3].action = "Text fades in, holds, fades out."  # a quiet shot
    assert "Text fades" not in film.motion_prompt(f, 3) and "subtle natural movement" in film.motion_prompt(f, 3)


def test_arch_title_layout():
    from shorts.media.captions import arch_title

    pcs = arch_title("THEY CRASHED!", 90, 1080, 700)  # no font file here: rough letter widths
    letters = [p for p in pcs if len(p[0]) == 1]
    assert len(letters) == len("THEYCRASHED!") and len(pcs) == len(letters)  # one arched line
    assert letters[0][3] > 0 > letters[-1][3]  # left letters tilt left, right letters tilt right
    mid = letters[len(letters) // 2]
    assert mid[2] < letters[0][2] and mid[2] < letters[-1][2]  # the middle is highest: an arch
    two = arch_title("IT CAME FROM BENEATH THE SAND", 132, 1080, 700)
    assert len(two[-1][0]) > 1 and two[-1][3] == 0.0  # second line straight under the arch


def test_dialogue_shots_always_ask_for_talking(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.shots[1].action = "HERO adjusts his hat brim"  # shot 2 is a dialogue shot in the mock
    p = film.motion_prompt(f, 1)
    assert "hat" not in p and "lips clearly moving" in p


def test_dialogue_shots_speak_their_line(tmp_path):
    ctx = make_ctx(tmp_path, motion_mock_speaks="true", film_voice_convert="false", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    f = film.load(run)
    dialogue = [i for i, s in enumerate(f.shots) if s.kind == "dialogue"]
    notes = run.stage("motion").notes
    assert sorted(int(k) - 1 for k in notes["spoken"]) == dialogue
    for i in dialogue:  # the line audio now comes from the clip (the mock's tone), long enough for the words
        assert ffmpeg.duration(run.scene_file("audio", i, "wav")) >= len(f.shots[i].line.split()) / 2.4 + 1.5
        assert run.timings()[i].duration == pytest.approx(ffmpeg.duration(run.scene_file("audio", i, "wav")), abs=0.05)
    assert not any(notes["sound"][str(i + 1)] for i in dialogue)  # not mixed twice
    p = film.talk_prompt(f, dialogue[0])
    assert f'says in a deep, calm voice: "{f.shots[dialogue[0]].line}"' in p and "HERO" not in p


def test_film_subtitle_chunks_never_overlap():
    from shorts.config import AppSettings
    from shorts.media.captions import build_film_ass
    from shorts.models import SceneTiming, WordTiming

    words = [WordTiming(word=w, start=k * 0.3, end=k * 0.3 + 0.25) for k, w in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen".split())]
    ass = build_film_ass(AppSettings(), words, [SceneTiming(index=0, start=0, duration=4.0, slot=4.5)],
                         [(" ".join(w.word for w in words), True)], "", "", "technicolor")
    subs = [line.split(",") for line in ass.splitlines() if ",Sub," in line]
    assert len(subs) == 2
    assert subs[0][2] <= subs[1][1]  # the first chunk ends before the second starts


def test_every_film_ends_with_the_promo(tmp_path):
    import datetime

    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    assert film.is_promo(f.shots[-1])
    f.shots[-1].line = "The desert keeps its secrets."
    assert not film.is_promo(f.shots[-1]) and any("promo" in p for p in film.problems(f, 10))
    n = len(f.shots)
    film.add_promo(f)
    assert len(f.shots) == n + 1 and film.is_promo(f.shots[-1]) and f.shots[-1].kind == "quiet"
    film.add_promo(f)
    assert len(f.shots) == n + 1  # only once
    assert film.promo_line(datetime.date(2026, 11, 20)) == "This winter... at a theater near you."
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run], ["script"])
    assert film.is_promo(film.load(run).shots[-1])


def test_scene_settings_reach_every_shot(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    assert film.scene_groups(f) == [[0, 1], [2, 3]]
    prompt, _ = film.shot_prompt(f, 2)
    assert "Setting: a roadside diner at night, warm neon light." in prompt
    assert "roadside diner" in film.talk_prompt(f, 2)
    f.scenes = []
    assert any("2-3 scenes" in p for p in film.problems(f, 10))


def test_scene_prompt_is_one_paragraph_with_cuts(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    p = film.scene_prompt(f, [2, 3])
    assert p.startswith("Use the provided start image as the first frame. a roadside diner")
    assert p.count("A hard cut transitions to") == 1 and f'"{f.shots[2].line}"' in p and "HERO" not in p
    assert "subtitles" not in p  # naming them made LTX draw them


def test_multishot_scenes_are_split_into_shots(tmp_path):
    ctx = make_ctx(tmp_path, motion_mock_multishot="true", motion_mock_speaks="true", film_voice_convert="false",
                   **FILM)
    run = film.create(ctx, "a robot visits a diner")
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    used = run.stage("motion").notes["providers"]
    assert all(v.endswith("+multishot") for v in used.values()), used
    for i in range(4):  # every shot got its own piece, cut at the scene's hard cuts
        assert ffmpeg.duration(run.scene_file("clips", i, "mp4")) > 0.5
    assert not list((run.path / "clips").glob("*multishot*"))
    assert run.final_video.exists()


def test_unclear_cuts_fall_back_to_shot_by_shot(tmp_path):
    clip = tmp_path / "flat.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "color=c=gray:s=216x384:r=25:d=6", "-pix_fmt", "yuv420p", clip])
    assert film.find_cuts(clip, 3) is None
    cut = tmp_path / "cut.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "color=c=black:s=216x384:r=25:d=3", "-f", "lavfi", "-i",
                "color=c=white:s=216x384:r=25:d=3", "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]",
                "-pix_fmt", "yuv420p", cut])
    assert film.find_cuts(cut, 2) == pytest.approx([3.0], abs=0.08)


def test_stings_hit_the_first_frame_of_scary_shots(tmp_path):
    import numpy as np
    import soundfile as sf

    from shorts.media.assemble import sfx_plan

    hits = tmp_path / "hits"
    hits.mkdir()
    sr = 24000
    for k in range(2):  # a 3 s swell peaking at 2.5 s
        t = np.arange(3 * sr) / sr
        sf.write(hits / f"hit{k}.wav", 0.8 * np.sin(2 * np.pi * 60 * t) * np.exp(-((t - 2.5) ** 2) / 0.1), sr)
    ctx = make_ctx(tmp_path, **FILM, film_sting_dir=str(hits))
    run = film.create(ctx, "a grey alien lands in a desert town", "trailer", "auto")
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    f, timings = film.load(run), run.timings()
    assert [i for i, s in enumerate(f.shots) if s.sting] == [2]
    got = film.stings(ctx.app, run, timings)
    assert [t for _, t in got] == [timings[2].start]
    # the peak lands on the cut, with at most FILM_STING_LEAD of build-up before it
    p = sfx_plan(ctx.app, [got[0][0]], [10.0], level_db=-6, volume=1.0, max_lead=1.5)[0]
    assert abs(p["delay_ms"] - 8500) <= 30 and abs(p["skip"] - (p["peak_at"] - 1.5)) < 0.01
    f.shots[0].sting = True  # never on the first shot (the title)
    run.write_json("film.json", f)
    assert len(film.stings(ctx.app, run, timings)) == 1
    f.format = "quick"  # gags: no fear sounds (the user, 2026-12-09)
    run.write_json("film.json", f)
    assert film.stings(ctx.app, run, timings) == []


def test_burned_in_subtitles_are_detected(tmp_path):
    import numpy as np

    from shorts.media.textcheck import text_frames

    rng = np.random.default_rng(0)
    frames = []
    for k in range(40):
        f = (60 + 40 * rng.random((512, 288))).astype(np.uint8)  # a dim, noisy picture
        if 10 <= k < 30:  # a "subtitle": a row of small white letter blobs low in the frame
            for x in range(40, 250, 7):
                f[400:405, x:x + 3] = 250
                f[412:417, x + 2:x + 5] = 250
        frames.append(f)
    raw = tmp_path / "f.raw"
    raw.write_bytes(np.stack(frames).tobytes())
    clip = tmp_path / "c.mp4"
    ffmpeg.run(["-f", "rawvideo", "-pix_fmt", "gray", "-s", "288x512", "-r", "25", "-i", raw, "-c:v", "libx264",
                "-crf", "10", "-pix_fmt", "yuv420p", clip])
    assert 15 <= text_frames(clip) <= 20  # half the clip has text
    clean = tmp_path / "clean.mp4"
    ffmpeg.run(["-i", clip, "-t", "0.36", "-c:v", "libx264", "-crf", "10", clean])
    assert text_frames(clean) == 0


def test_fade_to_black_is_detected(tmp_path):
    from shorts.media.textcheck import fades_out

    clip, fade = tmp_path / "c.mp4", tmp_path / "f.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "color=c=gray:s=288x512:d=3:r=25", "-c:v", "libx264", "-pix_fmt", "yuv420p", clip])
    ffmpeg.run(["-i", clip, "-vf", "fade=t=out:st=2:d=0.8", "-c:v", "libx264", "-pix_fmt", "yuv420p", fade])
    assert not fades_out(clip) and fades_out(fade)


def test_motion_prompt_never_asks_for_a_fade(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.shots[1].kind = "action"
    f.shots[1].action = "Slow fade to black as the ALIEN disappears into the horizon."
    p = film.motion_prompt(f, 1)
    assert "fade" not in p.lower() and p.startswith("The alien disappears into the horizon")
    f.shots[1].action = "The town fades out."
    assert film.motion_prompt(f, 1).startswith("The town recedes into the distance")


def test_film_lines_are_leveled(tmp_path):
    from shorts.stages.voice import _leveled

    loud, quiet = tmp_path / "loud.wav", tmp_path / "quiet.wav"
    for p, vol in ((loud, 0.5), (quiet, 0.12)):  # about -40 LUFS, like the quiet TTS narrator
        ffmpeg.run(["-f", "lavfi", "-i", "sine=frequency=220:duration=3", "-af", f"volume={vol}", p])
    a, b = ffmpeg.loudness(_leveled(loud, -18)), ffmpeg.loudness(_leveled(quiet, -18))
    assert abs(a - -18) < 1.5 and abs(b - -18) < 1.5


def test_background_keeps_moving(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.shots[1].image_prompt = "A smoky street, fires burning in the houses, no people"
    f.shots[1].kind = "action"
    p = film.motion_prompt(f, 1)
    assert "the smoke billows" in p and "the flames flicker" in p and "people" not in p
    f.shots[1].image_prompt = "A quiet dune at noon, no fire, no smoke"
    assert "In the background" not in film.motion_prompt(f, 1)


def test_motion_amount_tells_still_from_moving(tmp_path):
    from shorts.media.textcheck import motion_amount

    still, moving = tmp_path / "s.mp4", tmp_path / "m.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "color=c=gray:s=288x512:d=2:r=25", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                still])
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=288x512:d=2:r=25", "-c:v", "libx264", "-pix_fmt", "yuv420p", moving])
    assert motion_amount(still) < 0.2 < 1.0 < motion_amount(moving)


def test_promo_line_gets_flying_title_cards():
    from types import SimpleNamespace

    from shorts.media.captions import build_film_ass
    from shorts.models import SceneTiming, WordTiming

    app = SimpleNamespace(video_width=1080, video_height=1920, film_title_size=132, film_promo_y=0.76, film_sub_font="Serif", film_hook=True, film_hook_font="Serif", film_hook_color="#FFD400",
                          film_hook_seconds=2.0, film_hook_y=0.14,
                          film_title_font="Ultra", film_sub_margin=300, film_title_seconds=2.8,
                          caption_fonts_dir=None)
    t = [SceneTiming(index=0, start=0, duration=2, slot=3), SceneTiming(index=1, start=3, duration=3.5, slot=4.5)]
    w = [WordTiming(word="Hello", start=0.1, end=0.5), WordTiming(word="This", start=3.1, end=3.3),
         WordTiming(word="winter...", start=3.3, end=3.9), WordTiming(word="at", start=4.9, end=5.0),
         WordTiming(word="a", start=5.0, end=5.1), WordTiming(word="theater", start=5.1, end=5.5),
         WordTiming(word="near", start=5.5, end=5.8), WordTiming(word="you.", start=5.8, end=6.2)]
    ass = build_film_ass(app, w, t, [("Hello", True), ("This winter... at a theater near you.", True)], "", "", "b",
                         promo_index=1)
    cards = [ln for ln in ass.splitlines() if ",Promo," in ln]
    assert len(cards) == 2 and cards[0].endswith("THIS WINTER") and "THEATER" in cards[1]
    assert r"\fscx20" in cards[0] and r"\t(0,300,\fscx112" in cards[0]  # flies out at the viewer
    assert not [ln for ln in ass.splitlines() if ",Sub," in ln and "winter" in ln.lower()]  # no small subtitles


def test_promo_voice_pause_and_echo(tmp_path):
    import numpy as np
    import soundfile as sf

    sr = 24000
    tone = 0.3 * np.sin(2 * np.pi * 200 * np.arange(int(0.8 * sr)) / sr)
    x = np.concatenate([tone, np.zeros(int(0.25 * sr)), tone])  # "This winter" / short gap / "at a theater"
    p = tmp_path / "promo.wav"
    sf.write(p, x, sr)
    d = film.promo_voice(p, 1.0, echo=False)
    assert abs(d - (0.8 + 1.0 + 0.8)) < 0.08
    d2 = film.promo_voice(p, 1.0, echo=True)  # the gap is long enough now; the echo adds a tail
    assert d2 > d + 1.0


def test_talking_shots_never_hold_a_scream(tmp_path):
    """LTX falls back to the first frame's face after the line: the keyframe has the mouth closed, and the
    shot's action comes after the line."""
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    i = next(k for k, s in enumerate(f.shots) if s.kind == "dialogue")
    f.shots[i].image_prompt = "Close-up of HERO's face, eyes wide with terror, mouth open in a scream. Dark street."
    f.shots[i].action = "HERO's head jerks back, he turns away"
    key, _ = film.shot_prompt(f, i)
    talk = film.talk_prompt(f, i)
    for p in (key, talk):
        assert "scream" not in p and "mouth open" not in p and "eyes wide with terror" in p
    assert "mouth is closed" in key
    assert "Right after the line:" in talk and "head jerks back, he turns away" in talk and "HERO" not in talk


def test_a_tree_trunk_comparison_is_not_a_tree(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.shots[0].image_prompt = "A giant insect leg, as thick as a tree trunk, stands in the dirt."
    assert "leaves" not in film.ambient_motion(f, 0)
    f.shots[0].image_prompt = "A dirt road lined with trees."
    assert "leaves" in film.ambient_motion(f, 0)


def test_storyboard_edits_a_shots_motion(tmp_path):
    from shorts import storyboard

    ctx = make_ctx(tmp_path, storyboard_approval="true", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    storyboard.edit_motion_prompt(run, 0, "The robot slowly turns its head toward the door.")
    assert run.script().scenes[0].motion_prompt == "The robot slowly turns its head toward the door."
    assert film.load(run).shots[0].action == "The robot slowly turns its head toward the door."
    assert not run.is_done("approve")  # needs a new approval


def test_two_people_in_a_talking_shot_only_one_speaks(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    i = next(k for k, s in enumerate(f.shots) if s.kind == "dialogue")
    other = next(c for c in f.cast if c.id != f.shots[i].speaker and film._who(f, c.id) != film._who(f, f.shots[i].speaker))
    f.shots[i].characters = [f.shots[i].speaker, other.id]
    p = film.talk_prompt(f, i)
    assert f"{film._who(f, other.id).capitalize()} only listens, mouth closed" in p
    assert f"looks at {film._who(f, other.id)} and says" in p
    assert "Every mouth is closed" in film.shot_prompt(f, i)[0]
    f.shots[i].characters = [f.shots[i].speaker]
    assert "only listens" not in film.talk_prompt(f, i)


def test_women_keep_ltxs_own_voice(tmp_path, monkeypatch):
    """The voice conversion made women sound robotic: their lines keep the voice LTX spoke them with."""
    import shorts.comfy.client as client

    ctx = make_ctx(tmp_path, motion_mock_speaks="true", film_voice_convert="false", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    f = film.load(run)
    i = next(k for k, s in enumerate(f.shots) if s.kind == "dialogue")
    member = next(c for c in f.cast if c.id == f.shots[i].speaker)
    film.voice_sample(run, member.id).write_bytes(film.voice_sample(run, "narrator").read_bytes()
                                                  if film.voice_sample(run, "narrator").exists() else b"x")
    monkeypatch.setattr(client.ComfyClient, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("converted")))
    monkeypatch.setattr(client.ComfyClient, "upload_image", lambda self, p: "x.wav")
    ctx.app.film_voice_convert = True
    clip = run.scene_file("clips", i, "mp4")
    member.voice = "woman"
    run.write_json("film.json", f)
    assert film.speech_from_clip(ctx, run, i, clip) > 0  # no conversion
    member.voice = "man_deep"
    run.write_json("film.json", f)
    with pytest.raises(AssertionError, match="converted"):
        film.speech_from_clip(ctx, run, i, clip)  # men are still converted
    # a real person's own voice is converted even when the format or the voice type keeps LTX's
    member.voice, member.own_voice = "woman", True
    run.write_json("film.json", f)
    ctx.app.film_voice_convert = False
    with pytest.raises(AssertionError, match="converted"):
        film.speech_from_clip(ctx, run, i, clip)
    assert "own_voice" not in json.dumps(film.FilmScript.model_json_schema())  # the script LLM never sees it


def test_delivery_marks_are_heard_not_seen(tmp_path):
    from shorts.media.speech import plain

    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run], ["script", "review", "cast"])
    script = run.script()
    i = next(k for k, s in enumerate(film.load(run).shots) if s.speaker == "narrator")
    script.scenes[i].narration = "It came at night... [pause 1.5] [loud] Fools! Nobody listened."
    run.write_json("script.json", script)
    from shorts.stages import align, voice

    voice.synthesize(ctx, run)
    one = ffmpeg.duration(run.scene_file("audio", i, "wav"))
    script.scenes[i].narration = plain(script.scenes[i].narration)
    run.write_json("script.json", script)
    voice.synthesize(ctx, run, only={i})
    # both are said sentence by sentence; the mark makes the pause after "..." 1.5 s instead of 0.8 s
    assert one - ffmpeg.duration(run.scene_file("audio", i, "wav")) == pytest.approx(0.7, abs=0.1)
    script.scenes[i].narration = "It came at night... [pause 1.5] [loud] Fools! Nobody listened."
    run.write_json("script.json", script)
    voice.synthesize(ctx, run, only={i})
    words = [w.word for w in align.align(ctx, run)]
    assert not any("[" in w or "pause" in w.lower() for w in words)


def test_script_delivery_marks_only_where_the_narrator_performs_them(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    n = next(k for k, s in enumerate(f.shots) if s.speaker == "narrator")
    d = next(k for k, s in enumerate(f.shots) if s.kind == "dialogue")
    f.shots[n].line = "No one believed it... [pause 1.2] [loud] Fools! [emotion 1.2] Too late."
    f.shots[d].line = "[loud] Run! [pause] Now!"
    film._clean(f)
    assert f.shots[n].line == "No one believed it... [pause 1.2] [loud] Fools! Too late."
    assert f.shots[d].line == "[loud] Run! [pause] Now!"  # LTX acts it out, the pause as a silent beat


def test_storyboard_cast_edit_pick_and_add(tmp_path):
    from shorts import storyboard

    ctx = make_ctx(tmp_path, storyboard_approval="true", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    cid = film.load(run).cast[0].id
    old = film.portrait(run, cid).read_bytes()
    cast = storyboard.summary(run)["cast"]
    assert cast[0]["id"] == cid and cast[0]["portrait"] and "woman" in cast[0]["voices"]

    storyboard.edit_cast(ctx, run, cid, name="Major Kane", look="A tall man in a grey suit with one silver pin.", seed=7)
    c = film.load(run).cast[0]
    assert c.name == "Major Kane" and c.look.startswith("A tall man")
    (cand,) = storyboard.cast_candidates(run, cid)
    assert cand.read_bytes() == old and film.portrait(run, cid).read_bytes() != old
    storyboard.pick_portrait(run, cid, cand.name)
    assert film.portrait(run, cid).read_bytes() == old

    storyboard.approve(run)
    storyboard.edit_cast(ctx, run, cid, name="Major Kane")  # nothing changed: no new portrait, still approved
    assert len(storyboard.cast_candidates(run, cid)) == 1 and run.is_done("approve")

    new = storyboard.add_cast(ctx, run, name="Eddie Cole", look="A young ranch hand, red bandana.", voice="man_young")
    assert new == "eddie_cole" and film.portrait(run, new).exists()
    assert storyboard.add_cast(ctx, run, name="Eddie Cole", look="x", voice="man_young") == "eddie_cole2"
    assert not run.is_done("approve")


def test_garbled_lines_are_recorded_again(tmp_path, monkeypatch):
    from shorts.stages import voice

    assert voice.match("No one believed it... [pause 1.2] [loud] Fools!", "No one believed it. Fools.") == 1.0
    assert voice.match("Then it arrived. At night, when the town fell asleep.",
                       "when the town fell asleep, a strange noise by the street") < 0.85
    assert voice.match("No one believed the legend... [pause 1.2] until it returned.",
                       "No one believed the legend until it returned, until it returned.") < 0.85

    ctx = make_ctx(tmp_path, **FILM)
    heard = iter(["when the town fell asleep by the street", "Then it", "Then it arrived. At night."])
    calls = []

    class Ear:
        def transcribe(self, audio):
            calls.append(audio)
            return next(heard)

    monkeypatch.setattr(ctx, "aligner", lambda: Ear())
    out = tmp_path / "line.wav"
    voice._spoken(ctx, ctx.tts(), "Then it arrived. At night.", out, None)
    assert len(calls) == 3 and out.exists()  # two bad takes, the third is right
    calls.clear()
    heard = iter(["nonsense"] * 3)
    voice._spoken(ctx, ctx.tts(), "Then it arrived. At night.", out, None)
    assert len(calls) == 1 + ctx.app.film_line_retries and out.exists()  # gives up, keeps the best take


def test_trailers_need_a_two_shot(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    assert not any("two-shot" in p for p in film.problems(f, 10))
    for s in f.shots:
        s.characters = s.characters[:1]
    assert any("two-shot" in p for p in film.problems(f, 10))


def test_a_custom_promo_line(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    with pytest.raises(ValueError):
        film.create(ctx, "a moth man", promo="The Mothman is coming.")  # no theater
    run = film.create(ctx, "a moth man", promo="The Mothman... Check your theater today!")
    pipeline.execute(ctx, [run], ["script"])
    last = film.load(run).shots[-1]
    assert last.line == "The Mothman... Check your theater today!" and film.is_promo(last)


def test_storyboard_narration_edit_reaches_the_film(tmp_path):
    from shorts import storyboard

    ctx = make_ctx(tmp_path, storyboard_approval="true", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    storyboard.edit_narration(ctx, run, 0, "It came from the sky... [pause 1] and it stayed.")
    assert film.load(run).shots[0].line == "It came from the sky... [pause 1] and it stayed."
    assert run.script().scenes[0].narration == film.load(run).shots[0].line
    storyboard.edit_narration(ctx, run, 0, "I`m here. Don`t go.")  # a backtick typed for an apostrophe
    assert film.load(run).shots[0].line == "I'm here. Don't go."


def test_marks_in_character_lines_become_acting_directions(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    i = next(k for k, s in enumerate(f.shots) if s.kind == "dialogue")
    f.shots[i].line = "No, I've seen it. [fear] It was big."
    p = film.talk_prompt(f, i)
    assert ': "No, I\'ve seen it." then softly, in a trembling, frightened voice: "It was big."' in p
    assert "[fear]" not in p and "calm" not in p
    f.shots[i].line = "[joy] We found it! [pause] [emotion 1.2] Look!"
    film._clean(f)
    assert f.shots[i].line == "[joy] We found it! [pause] Look!"  # LTX acts joy and the pause; emotion is dropped
    f.shots[i].line = "No, I've seen it. It was big. [pause 1.5] Bigger than the biggest bird."
    p = film.talk_prompt(f, i)
    assert (': "No, I\'ve seen it. It was big." then, after a long silent pause with the mouth closed, says: '
            '"Bigger than the biggest bird."') in p and "[pause" not in p


def test_storyboard_insert_shot_moves_the_later_shots(tmp_path):
    from shorts import storyboard

    ctx = make_ctx(tmp_path, storyboard_approval="true", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    f = film.load(run)
    n = len(f.shots)
    who = f.cast[0].id
    second = run.scene_file("images", 1, "png").read_bytes()
    lines = [s.line for s in f.shots]
    i = storyboard.insert_shot(ctx, run, 0, {"scene": f.shots[0].scene, "speaker": who, "line": "Miss, go home.",
                                             "characters": [], "kind": "action",
                                             "image_prompt": "Close-up of a woman listening", "action": "she turns",
                                             "sound": "wind", "camera": "zoom_in", "accent": ""})
    f = film.load(run)
    assert i == 1 and len(f.shots) == n + 1 and len(run.script().scenes) == n + 1
    assert [s.line for s in f.shots] == [lines[0], "Miss, go home.", *lines[1:]]
    assert run.scene_file("images", 2, "png").read_bytes() == second  # the old shot 2 is now shot 3
    assert run.scene_file("images", 1, "png").exists() and run.scene_file("audio", n, "wav").exists()
    assert len(run.timings()) == n + 1 and run.script().scenes[1].narration == "Miss, go home."


def test_storyboard_remove_shot_moves_the_later_shots_down(tmp_path):
    from shorts import storyboard

    ctx = make_ctx(tmp_path, storyboard_approval="true", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    f = film.load(run)
    n = len(f.shots)
    lines = [s.line for s in f.shots]
    third = run.scene_file("images", 2, "png").read_bytes()
    run.stage("approve").notes["motion"] = {"2": "still", "3": "parallax"}
    run.save()
    storyboard.remove_shot(ctx, run, 1)
    f = film.load(run)
    assert len(f.shots) == n - 1 and len(run.script().scenes) == n - 1 and len(run.timings()) == n - 1
    assert [s.line for s in f.shots] == [lines[0], *lines[2:]]
    assert run.scene_file("images", 1, "png").read_bytes() == third  # the old shot 3 is now shot 2
    assert not run.scene_file("images", n - 1, "png").exists()  # nothing left at the old last number
    assert list((run.path / "removed").glob("shot_02_*/images/scene_02.png"))  # kept, not deleted
    assert run.stage("approve").notes["motion"] == {"2": "parallax"}


def test_lines_copied_from_the_prompt_examples_are_a_problem(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.shots[0].line = "No one believed them... [pause 1.2] until it came."
    assert any("example from the instructions" in p for p in film.problems(f, 30))
    f.shots[0].line = "Nobody listened to the old men."
    assert not any("example from the instructions" in p for p in film.problems(f, 30))


def test_two_men_in_a_talking_shot_are_told_apart_by_side(tmp_path):
    """The lake's sheriff and fisherman are both 'the man': LTX is told which side speaks and which listens."""
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    i = next(k for k, s in enumerate(f.shots) if s.kind == "dialogue")
    s = f.shots[i]
    other = next(c for c in f.cast if c.id != s.speaker)
    for c in f.cast:
        if c.id in (s.speaker, other.id):
            c.voice = "man_deep"
    s.characters = [s.speaker, other.id]
    s.image_prompt = f"{s.speaker.upper()} on the left and {other.id.upper()} on the right on the shore"
    p = film.talk_prompt(f, i)
    assert "The man on the left looks at the man on the right and says" in p
    assert "The man on the right only listens, mouth closed" in p
    assert "on the left on the left" not in p
    for c in f.cast:  # with their look set, they are named by it (the first dog: Grog mouthed Ugg's line)
        c.who = {s.speaker: "the small red-haired man", other.id: "the big black-haired man"}.get(c.id, "")
    p = film.talk_prompt(f, i)
    assert "The small red-haired man looks at the big black-haired man and says" in p
    assert "The big black-haired man only listens, mouth closed" in p and "man on the left looks" not in p


def test_a_motionless_speaker_gets_no_gestures(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    i = next(k for k, s in enumerate(f.shots) if s.kind == "dialogue")
    assert "small gestures" in film.talk_prompt(f, i)
    f.shots[i].action = "He stands motionless like a statue, water drips from his chin"
    p = film.talk_prompt(f, i)
    assert "small gestures" not in p and "keeps reacting" not in p and "unnaturally still" in p


def test_the_lead_in_cut_stops_before_the_voice():
    import numpy as np

    from shorts.providers.motion.film_ltx import onset

    rate = 16000
    t = np.arange(int(rate * 2.0)) / rate
    hum = 0.01 * np.sin(2 * np.pi * 120 * t)  # quiet ambience from the first frame
    voice = np.where((t >= 0.18) & (t < 1.5), 0.3 * np.sin(2 * np.pi * 440 * t), 0.0)
    assert abs(onset((hum + voice).astype(np.float32), rate) - 0.18) < 0.03
    assert onset(np.zeros(rate, np.float32), rate) is None


def test_a_continuing_shot_starts_from_the_previous_clips_last_frame(tmp_path):
    import os

    from PIL import Image

    from shorts.media import ffmpeg

    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a robot visits a diner")
    key = run.scene_file("images", 1, "png")
    key.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 160), "black").save(key)
    os.utime(key, (1, 1))
    prev = run.scene_file("clips", 0, "mp4")
    prev.parent.mkdir(parents=True, exist_ok=True)
    # black slowly fading up to white (no cut): the last frame is white
    ffmpeg.run(["-f", "lavfi", "-i", "color=c=white:s=192x320:d=2,fade=in:st=0:d=2", "-pix_fmt", "yuv420p", prev])
    assert film._continue_from(run, 1)
    with Image.open(key) as im:
        assert im.size == (96, 160) and im.convert("L").getpixel((48, 80)) > 200
    assert len(list((run.path / "images" / "candidates").glob("scene_02_*.png"))) == 1  # the old one is kept
    assert not film._continue_from(run, 1)  # up to date: nothing to do
    # a clip that cuts to another picture (red, then a hard cut to white): continue from before the cut
    prev.unlink()
    ffmpeg.run(["-f", "lavfi", "-i", "color=c=red:s=192x320:d=2", "-f", "lavfi", "-i", "color=c=white:s=192x320:d=0.6",
                "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", "-pix_fmt", "yuv420p", prev])
    assert film._continue_from(run, 1)
    with Image.open(key) as im:
        r, g, b = im.convert("RGB").getpixel((48, 80))
        assert r > 200 and g < 80


def test_continues_needs_a_previous_shot_in_the_same_scene(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.shots[0].continues = True
    f.shots[1].continues = True
    f.shots[1].scene = f.shots[0].scene + 1
    film._clean(f)
    assert not f.shots[0].continues and not f.shots[1].continues


def test_an_unblinking_speaker_is_told_to_keep_the_eyes_open(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    i = next(k for k, s in enumerate(f.shots) if s.kind == "dialogue")
    assert "not a single blink" not in film.talk_prompt(f, i)
    f.shots[i].action = "He tilts his head, his smile stays fixed, he never blinks"
    p = film.talk_prompt(f, i)
    assert "not a single blink" in p and "Natural facial expressions" not in p and "keeps reacting" not in p


def test_blinks_are_short_dips_in_the_eye_opening():
    import numpy as np
    from shorts.media.blinks import find_blinks

    op = np.full(120, 0.30)
    op[20:23] = [0.28, 0.25, 0.28]  # a half blink
    op[50:55] = [0.27, 0.15, 0.10, 0.18, 0.28]  # a full blink
    op[80:] = 0.45  # eyes going wide: an expression, not a blink
    op[100:118] = 0.24  # a held squint: not a blink either
    op[60] = np.nan  # no face found
    assert find_blinks(op) == [(20, 22), (50, 54)]


def test_who_must_not_blink(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    i = next(k for k, s in enumerate(f.shots) if len(s.characters) >= 1)
    s = f.shots[i]
    assert film.unblinking(f, i) is False
    s.action = "They all stare, wide eyes unblinking"
    assert film.unblinking(f, i) is None
    s.action = "He smiles"
    other = next(c for c in f.cast if c.id != s.characters[0])
    s.characters = [other.id, s.characters[0]]
    next(c for c in f.cast if c.id == s.characters[1]).look += " His eyes never blink."
    other.look = other.look.replace("never blink", "")
    assert film.unblinking(f, i) == [1]


def test_blink_faces_are_picked_by_position_when_some_are_missing(tmp_path, monkeypatch):
    import numpy as np
    from shorts.media import blinks

    frames = np.zeros((40, 100, 200, 3), np.uint8)
    monkeypatch.setattr(blinks, "_frames", lambda clip: (frames, "25"))

    def face(x):
        p = np.zeros((478, 2))
        p[1] = (x, 50)
        return p

    one_right = [[face(150)] for _ in frames]  # only the person on the right was found
    monkeypatch.setattr(blinks, "landmarks", lambda f, m: one_right)
    seen = []
    monkeypatch.setattr(blinks, "opening", lambda p: seen.append(1) or 0.3)
    assert blinks.remove_blinks(tmp_path / "c.mp4", tmp_path / "m", faces=[0], people=2) == 0
    assert not seen  # the left person wasn't found: the right one is left alone
    assert blinks.remove_blinks(tmp_path / "c.mp4", tmp_path / "m", faces=[1], people=2) == 0
    assert seen  # the right one is checked


def test_a_sound_tag_plays_from_its_word_to_the_end_of_the_shot(tmp_path):
    tags = tmp_path / "tags"
    tags.mkdir()
    ffmpeg.run(["-f", "lavfi", "-i", "sine=frequency=500:duration=30", tags / "statics-1.wav"])  # longer than the film
    ctx = make_ctx(tmp_path, **FILM, film_tag_sound_dir=str(tags))
    run = film.create(ctx, "a grey alien lands in a desert town", "trailer", "auto")
    pipeline.execute(ctx, [run], ["script"])
    f = film.load(run)
    words = f.shots[1].line.split()
    f.shots[1].line = " ".join(words[:1] + ["[statics-1 0.25]"] + words[1:])
    f.shots[2].line = "[nothing-here] " + f.shots[2].line  # no such file: ignored
    run.write_json("film.json", f)
    run.write_json("script.json", film.to_script(f))
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    t = run.timings()[1]
    second = [w for w in run.words() if t.start - 0.05 <= w.start < t.start + t.duration + 0.05][1]
    [(path, start, dur, volume)] = film.tag_sounds(ctx.app, run, run.timings())
    assert path.name == "statics-1.wav" and volume == 0.25 and abs(start - (second.start - 0.05)) < 0.01
    assert abs(start + dur - (t.start + t.slot)) < 0.01  # cut off where the shot ends
    assert "[" not in " ".join(w.word for w in run.words())  # never spoken or captioned
    assert run.final_video.exists()


def test_speaker_tags_change_who_speaks_and_split_a_shot(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", **FILM)
    run = film.create(ctx, "a robot visits a diner")
    pipeline.execute(ctx, [run])
    f = film.load(run)
    n, who = len(f.shots), f.cast[0].id
    k = next(j for j, s in enumerate(f.shots) if s.speaker == who and s.kind == "dialogue")
    assert film.speaker_parts(f, f"Go home. [pause 1] [NARRATOR] [beep] He never did.") == \
        [(None, "Go home. [pause 1]"), ("narrator", "[beep] He never did.")]  # other tags stay in the text
    storyboard.edit_narration(ctx, run, k, "We have to send help! [narrator] But they needed help themselves.")
    f = film.load(run)
    assert len(f.shots) == n + 1 and len(run.script().scenes) == n + 1 and len(run.timings()) == n + 1
    a, b = f.shots[k], f.shots[k + 1]
    assert (a.speaker, a.kind, a.line) == (who, "dialogue", "We have to send help!")
    assert (b.speaker, b.kind, b.line) == ("narrator", "action", "But they needed help themselves.")
    assert b.continues and b.characters == a.characters and b.image_prompt == a.image_prompt
    assert run.script().scenes[k + 1].narration == "But they needed help themselves."
    storyboard.edit_narration(ctx, run, k, f"[narrator] We have to send help!")  # the whole line to the narrator
    f = film.load(run)
    assert len(f.shots) == n + 1 and f.shots[k].speaker == "narrator" and f.shots[k].kind == "action"
    assert f.shots[k].line == "We have to send help!"
    assert storyboard.summary(run)["scenes"][k]["speaker"] == "narrator"


def test_regenerate_clip_remakes_the_whole_take_with_a_new_seed(tmp_path, monkeypatch):
    ctx = make_ctx(tmp_path, motion_mock_speaks="true", film_voice_convert="false", **FILM)
    run = film.create(ctx, "a blue streetcar that stops at midnight", "legend")
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    f = film.load(run)
    group = next(g for g in film.scene_groups(f) if len(g) > 1)
    shot = group[-1]
    scenes = storyboard.summary(run)["scenes"]
    assert scenes[shot]["film"] and scenes[shot]["clip"] and scenes[shot]["take"] == [k + 1 for k in group]
    seen = []
    real = film.generate_motion

    def spy(c, r, only=None, strict=False):
        seen.append((r.manifest.seed, only))
        return real(c, r, only=only, strict=strict)

    monkeypatch.setattr(film, "generate_motion", spy)
    seed = run.manifest.seed
    before = {k: run.scene_file("clips", k, "mp4").stat().st_mtime_ns for k in group}
    assert storyboard.regenerate_clip(ctx, run, shot) == group
    assert seen and seen[0][0] != seed and seen[0][1] == {shot}  # another seed for this generation only
    assert Run.open(run.path).manifest.seed == seed
    assert all(run.scene_file("clips", k, "mp4").stat().st_mtime_ns > before[k] for k in group)
    assert not Run.open(run.path).is_done("assemble")  # the final no longer matches the clips


def test_legend_scenes_are_one_take_each_with_no_promo(tmp_path):
    ctx = make_ctx(tmp_path, motion_mock_speaks="true", film_voice_convert="false", **FILM)
    run = film.create(ctx, "a blue streetcar that stops at midnight", "legend")
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    f = film.load(run)
    assert f.format == "legend" and f.tagline == "" and not any(film.is_promo(s) for s in f.shots)
    used = run.stage("motion").notes["providers"]
    assert all(v.endswith("+take") for v in used.values()), used
    timings = run.timings()
    for g in film.scene_groups(f):  # each shot is its own piece of the take, at the piece's own length
        for i in g:
            piece = ffmpeg.duration(run.scene_file("clips", i, "mp4"))
            assert piece > 0.5
            assert timings[i].slot == pytest.approx(max(timings[i].duration, piece), abs=0.01)
    assert run.final_video.exists()


def test_take_cuts_keep_each_line_whole():
    # planned 4 + 6 + 5 s over a 15 s take; the line of shot 2 is heard at 3.1-7.9 s
    cuts = film.take_cuts([4, 6, 5], 15.0, {1: (3.1, 7.9)})
    assert cuts == pytest.approx([2.9, 10.0])
    # a line running to the end pushes the cut, but every shot keeps 1 s
    assert film.take_cuts([4, 6, 5], 15.0, {1: (3.1, 14.5)}) == pytest.approx([2.9, 14.0])
    assert film.take_cuts([5, 5], 20.0, {}) == pytest.approx([10.0])


def test_a_line_starts_its_shot_a_short_beat_before_the_first_word():
    # LTX spoke late (11.0 s, planned cut 10.0 s): with a lead the cut moves to 0.7 s before the line
    assert film.take_cuts([4, 6, 5], 15.0, {2: (11.0, 13.0)}, lead=0.7) == pytest.approx([4.0, 10.3])
    # two lines back to back: the cut never goes into the line before
    assert film.take_cuts([5, 5], 10.0, {0: (1.0, 4.8), 1: (5.2, 7.0)}, lead=0.7) == pytest.approx([5.0])
    # a take opening on a line: its silent head (LTX waits ~2 s) is left out, and the cuts move with it
    f = FilmScript.model_validate(json.loads(json.dumps(_legend())))
    f.shots += [f.shots[0].model_copy()]
    f.shots[0].kind, f.shots[0].speaker = "dialogue", "tom"
    start, cuts = film._cut_plan(f, [0, 1], [3, 5], 10.0, {0: (2.2, 3.5)}, 0.7)
    assert start == pytest.approx(1.5) and cuts == pytest.approx([1.5 + 8.5 * 3 / 8])
    assert film._cut_plan(f, [0, 1], [3, 5], 10.0, {0: (2.2, 3.5)}, 0.0)[0] == 0.0
    f.shots[0].continues = True  # a seamless join keeps its first frames
    assert film._cut_plan(f, [0, 1], [3, 5], 10.0, {0: (2.2, 3.5)}, 0.7)[0] == 0.0


def test_legend_script_rules():
    f = FilmScript.model_validate(json.loads(json.dumps(_legend())))
    assert not [p for p in film.problems(f, 40) if "promo" in p or "take" in p]
    p = film.take_prompt(f, [0, 1])
    assert "no cuts" in p and p.index("At first: The man") < p.index("Then:") and "\"Never board it" in p
    f.shots[1].line = " ".join(["word"] * 45)  # 19 s of talk in one scene: longer than one take
    assert any("continuous take" in p for p in film.problems(f, 40))


def _legend() -> dict:
    shot = {"scene": 1, "speaker": "narrator", "line": "At midnight a blue streetcar stops here.", "characters": ["tom"],
            "kind": "action", "image_prompt": "TOM waits at the stop", "action": "TOM looks up the street",
            "sound": "rain", "camera": "zoom_in", "accent": "", "continues": False, "sting": False}
    return {"title": "t", "description": "d", "tags": [], "format": "legend", "look": "technicolor",
            "film_title": "URBAN LEGENDS: THE BLUE STREETCAR", "tagline": "",
            "cast": [{"id": "tom", "name": "Tom", "look": "a young man", "voice": "man_young", "voice_effect": "none"}],
            "scenes": [{"scene": 1, "setting": "a street corner at night"},
                       {"scene": 2, "setting": "inside the streetcar"}],
            "shots": [shot, {**shot, "speaker": "tom", "kind": "dialogue", "line": "Never board it, they say."},
                      {**shot, "scene": 2, "line": "He boarded it anyway."}],
            "music": {"tags": "horror", "bpm": 60, "key": "C minor"}}


def _with_car() -> FilmScript:
    d = _legend()
    d["props"] = [{"id": "car_rear", "name": "car", "look": "a red 1957 sedan seen straight from behind"}]
    d["shots"][0] = {**d["shots"][0], "characters": [], "props": ["car_rear"],
                     "image_prompt": "Wide shot of the drive-in: CAR_REAR in the last row facing the screen",
                     "action": "the fog drifts past CAR_REAR"}
    return FilmScript.model_validate(d)


def test_props_are_reference_pictures_in_the_keyframe_prompt():
    f = _with_car()
    prompt, refs = film.shot_prompt(f, 0)
    assert refs == ["car_rear"]
    assert "the car from image 1 in the last row" in prompt and "CAR_REAR" not in prompt
    assert "Keep the car exactly as in its reference image" in prompt
    assert "Keep each character's face" not in prompt  # no characters in this shot


def test_prop_ids_become_plain_words_for_ltx():
    f = _with_car()
    assert "CAR_REAR" not in film.motion_prompt(f, 0) and "the car" in film.motion_prompt(f, 0)
    assert "CAR_REAR" not in film.take_prompt(f, film.scene_groups(f)[0])


def test_a_keyframe_takes_at_most_two_references():
    f = _with_car()
    f.cast.append(f.cast[0].model_copy(update={"id": "judy", "name": "Judy"}))
    f.shots[0].characters = ["tom", "judy"]
    assert any("at most 2" in p for p in film.problems(f, 40))
    film._clean(f)
    assert f.shots[0].characters == ["tom", "judy"] and f.shots[0].props == []  # characters win
    f.shots[1].props = ["boat"]
    assert any("unknown props" in p for p in film.problems(f, 40))


def test_make_cast_makes_the_prop_pictures(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a drive-in legend", "legend")
    run.write_json("film.json", _with_car())
    film.make_cast(ctx, run)
    assert film.portrait(run, "car_rear").exists() and film.portrait(run, "tom").exists()
    assert not film.voice_sample(run, "car_rear").exists()
    assert storyboard.cast_shots(run, "car_rear") == [0]
    cards = {c["id"]: c for c in storyboard._cast_summary(run)}
    assert cards["car_rear"]["prop"] and cards["car_rear"]["shots"] == [1] and cards["car_rear"]["portrait"]


def test_a_prop_gets_a_new_picture_from_the_cast_panel(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a drive-in legend", "legend")
    run.write_json("film.json", _with_car())
    film.make_cast(ctx, run)
    storyboard.edit_cast(ctx, run, "car_rear", look="a white 1957 sedan seen straight from behind", voice="woman")
    assert film.load(run).props[0].look.startswith("a white")
    assert len(storyboard.cast_candidates(run, "car_rear")) == 1  # the old picture is kept as a candidate
    pid = storyboard.add_prop(ctx, run, name="car", look="the same sedan seen from the front")
    assert pid == "car" and film.portrait(run, "car").exists()


def test_an_empty_take_never_mentions_people():
    f = _with_car()
    f.shots[0].line = "The lot was empty."
    f.shots[2].characters, f.shots[2].props = [], ["car_rear"]  # scene 2: no characters
    empty = film.take_prompt(f, film.scene_groups(f)[1])
    assert "people" not in empty and "empty as in the first frame" in empty
    assert "the people in the picture stay" in film.take_prompt(f, [1])  # tom is in shot 2


def test_short_films_open_cold_on_a_face(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    hero = f.cast[0].id
    f.shots[0].speaker, f.shots[0].kind, f.shots[0].characters = hero, "dialogue", [hero]
    f.shots[0].line = "It's an owl, I tell you."
    assert not any("open cold" in p for p in film.problems(f, 10, cold_open=True))
    f.shots[0].speaker = "narrator"
    assert any("open cold" in p for p in film.problems(f, 10, cold_open=True))
    assert not any("open cold" in p for p in film.problems(f, 10))  # FILM_COLD_OPEN off


def test_title_lands_after_the_opening_line():
    from shorts.config import AppSettings
    from shorts.media.captions import build_film_ass
    from shorts.models import SceneTiming, WordTiming

    t = [SceneTiming(index=0, start=0, duration=4, slot=4.5), SceneTiming(index=1, start=4.5, duration=4, slot=4.5)]
    w = [WordTiming(word="It's", start=0.1, end=0.4), WordTiming(word="an", start=0.4, end=0.6),
         WordTiming(word="owl.", start=0.6, end=1.2), WordTiming(word="Run.", start=5.0, end=5.5)]
    lines = [("It's an owl.", False), ("Run.", True)]
    titles = [ln for ln in build_film_ass(AppSettings(), w, t, lines, "The Moth", "", "b").splitlines()
              if ",Title," in ln]
    assert titles and all(ln.split(",")[1] == "0:00:01.50" for ln in titles)  # after "owl.", not over the face
    titles = [ln for ln in build_film_ass(AppSettings(film_title_at="start"), w, t, lines, "The Moth", "", "b")
              .splitlines() if ",Title," in ln]
    assert all(ln.split(",")[1] == "0:00:00.00" for ln in titles)


def test_people_talking_look_at_each_other_not_the_camera(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    two = next(i for i, s in enumerate(f.shots) if s.kind == "dialogue" and len(s.characters) == 2)
    s = f.shots[two]
    other = film._who(f, next(c for c in s.characters if c != s.speaker), s)
    p = film.take_prompt(f, [two])
    assert f"to {other}, turned toward {other}, eyes on {other}'s face" in p and "camera" not in p.split("Sound:")[0]
    assert f"looking at {film._who(f, s.speaker, s)}" in p  # the listener looks at the speaker
    assert "faces the camera" not in film.scene_prompt(f, [two])


def test_legends_count_words_per_scene(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.format = "legend"
    words = lambda: [p for p in film.problems(f, 40) if "words" in p]  # noqa: E731
    for s in f.shots:
        s.line = "One two three four five six seven eight nine ten eleven twelve thirteen."
    f.shots[0].line = "Tommy? Tommy!"  # a short beat is fine
    assert not [p for p in words() if "per scene" in p and "at most" in p]
    first = [i for i, s in enumerate(f.shots) if s.scene == f.shots[0].scene]
    f.shots[first[-1]].line = " ".join(["word"] * 30)
    assert any("at most 26 per scene" in p for p in words())
    assert "words per scene" in film.words_text("legend", 55)


def test_nag_goes_between_model_and_guiders():
    import json as _json

    from shorts.providers.motion.film_ltx import add_nag

    wf = _json.loads(Path("workflows/film_action_ltx25.json").read_text())
    models = {tuple(n["inputs"]["model"]) for n in wf.values() if n.get("class_type") == "CFGGuider"}
    assert add_nag(wf, 5.0, 0.5, 1.5) == 2
    nags = [k for k, n in wf.items() if n["class_type"] == "NAGuidance"]
    assert len(nags) == len(models) and {tuple(wf[k]["inputs"]["model"]) for k in nags} == models
    assert all(n["inputs"]["model"][0] in nags for n in wf.values() if n.get("class_type") == "CFGGuider")


def test_narrator_speaks_only_at_the_end(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.format = "legend"
    first = f.shots[0]
    first.speaker, first.kind, first.line = "narrator", "action", "They say the truck comes back."
    flagged = [p for p in film.problems(f, 25, narrator_end=True) if "the narrator speaks in shots" in p]
    assert flagged and "in the last scene" in flagged[0]
    assert not [p for p in film.problems(f, 25) if "the narrator speaks in shots" in p]  # off: as before
    rules = film.narrator_rules(True)
    assert "NO narrator before the end" in rules["trailer_narrator"] and "CHARACTERS tell it" in rules["legend_telling"]


def test_quick_action_films(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    f.format = "quick"
    issues = film.problems(f, 25, cold_open=True)
    assert any("has no narrator" in p for p in issues) and not any("open cold" in p for p in issues)
    cast = f.cast[0].id
    for s in f.shots:
        s.speaker, s.characters, s.kind, s.line, s.seconds, s.scene = cast, [cast], "action", "", 4.0, 1
        s.image_prompt = f"{cast.upper()} in a desert at night"
    f.shots[1].kind, f.shots[1].line = "dialogue", "Ha!"
    assert film.problems(f, 25, cold_open=True) == []
    p = film.take_prompt(f, list(range(len(f.shots))))
    assert "grunt and gasp" in p and "laugh" not in p and "nobody speaks" not in p
    assert film.one_take(f) and "at most 12 words" in film.words_text("quick", 25)


def test_prompt_rules_are_checked(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    f = ctx.llm("script").generate_json(system="", prompt="", schema=FilmScript)
    assert film.prompt_problems(f) == []
    two = next(i for i, s in enumerate(f.shots) if len(s.characters) == 2)
    s = f.shots[two]
    s.image_prompt += " A projector beam lights the screen."
    s.action += "; both look into the camera"
    s.sound += ", subtitles"
    found = " | ".join(film.prompt_problems(f))
    assert "projector beam" in found and "into the camera" in found and "subtitles" in found
    empty = f.shots[next(i for i, x in enumerate(f.shots) if i != two)]
    empty.characters, empty.image_prompt = [], f"An empty street, nobody there, {f.cast[0].id.upper()} far away."
    found = " | ".join(film.prompt_problems(f))
    assert "'nobody'" in found and "needs their portrait" in found


def test_retake_scene_backs_up_rerecords_lines_and_uses_fresh_seeds(tmp_path, monkeypatch):
    ctx = make_ctx(tmp_path, motion_mock_speaks="true", film_voice_convert="false", **FILM)
    run = film.create(ctx, "a blue streetcar that stops at midnight", "legend")
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    f = film.load(run)
    group = next(g for g in film.scene_groups(f) if len(g) > 1)
    scene = f.shots[group[0]].scene
    seen = []
    real = film.generate_motion

    def spy(c, r, only=None, strict=False):
        seen.append((r.manifest.seed, only, strict))
        return real(c, r, only=only, strict=strict)

    monkeypatch.setattr(film.takes, "generate_motion", spy)  # retake_scene calls it inside its submodule
    recorded = []
    from shorts.stages import voice as voice_stage
    real_voice = voice_stage.synthesize
    monkeypatch.setattr(voice_stage, "synthesize", lambda c, r, only=None: recorded.append(only) or real_voice(c, r, only=only))
    seed = run.manifest.seed
    assert film.retake_scene(ctx, run, scene, backup_root=tmp_path / "bk") == group
    assert seen == [(seed + film.RETAKE_SEED_STEP, set(group), True)] and run.manifest.seed == seed
    spoken = {i for i in group if f.shots[i].kind == "dialogue"}
    assert (recorded[0] == spoken) if spoken else None not in recorded[:1]  # the old take's lines first; later
    # calls (only=None) just rebuild the timings after the new take
    backup = tmp_path / "bk" / run.id / f"scene{scene}_retake1"
    assert (backup / "final.mp4").exists() and (backup / film.take_file(f, group)).exists()
    assert all(run.scene_file("clips", i, "mp4").exists() for i in group)
    assert Run.open(run.path).stage("motion").notes["retakes"] == {str(scene): 1}
    film.retake_scene(ctx, run, scene, backup_root=tmp_path / "bk")  # the next retake: other seeds again
    assert seen[-1][0] == seed + 2 * film.RETAKE_SEED_STEP


def test_take_prompt_does_not_count_a_monster_among_the_people():
    f = FilmScript.model_validate({
        "title": "t", "description": "d", "tags": [], "format": "quick", "look": "black_and_white",
        "film_title": "", "tagline": "",
        "cast": [{"id": "sheriff", "name": "S", "look": "a sheriff", "voice": "man_deep", "voice_effect": "none"},
                 {"id": "ant", "name": "A", "look": "a giant ant", "voice": "creature", "voice_effect": "none"}],
        "scenes": [{"scene": 1, "setting": "a desert"}],
        "shots": [{"scene": 1, "speaker": "sheriff", "line": "Big fella.", "characters": ["sheriff"],
                   "kind": "dialogue", "image_prompt": "SHERIFF crouches", "action": "he shakes his head",
                   "sound": "wind", "camera": "zoom_in", "accent": ""},
                  {"scene": 1, "speaker": "sheriff", "line": "", "characters": ["sheriff", "ant"], "kind": "action",
                   "image_prompt": "same", "action": "the ANT lowers its head over SHERIFF", "sound": "clicking",
                   "camera": "zoom_in", "seconds": 4, "accent": ""}],
        "music": {"tags": "fear", "bpm": 70, "key": "C minor"}})
    p = film.take_prompt(f, [0, 1])
    assert "shows only this one person and the creature." in p and "two people" not in p


def test_take_prompt_lets_a_beat_send_someone_out_of_the_frame():
    cast = [{"id": "grog", "name": "G", "look": "a big caveman", "voice": "man_deep", "voice_effect": "none"},
            {"id": "ugg", "name": "U", "look": "a small caveman", "voice": "man_young", "voice_effect": "none"}]

    def make(action):
        return FilmScript.model_validate({
            "title": "t", "description": "d", "tags": [], "format": "quick", "look": "technicolor",
            "film_title": "", "tagline": "", "cast": cast, "scenes": [{"scene": 1, "setting": "a clearing"}],
            "shots": [{"scene": 1, "speaker": "ugg", "line": "Wait!", "characters": ["grog", "ugg"],
                       "kind": "dialogue", "image_prompt": "GROG and UGG", "action": action, "sound": "wind",
                       "camera": "zoom_in", "accent": ""}],
            "music": {"tags": "comic", "bpm": 96, "key": "F major"}})
    out = film.take_prompt(make("UGG turns and runs out of the frame to the right"), [0])
    assert "unless a beat below sends one out" in out and "stay in the frame until the end" not in out
    assert "stay in the frame until the end" in film.take_prompt(make("UGG grins"), [0])


def test_film_subtitles_have_no_zero_length_events():
    """The next shot's first word fell into a shot's window and became a 0 s subtitle; ffmpeg then dropped the
    subtitle before it (MORE TEA?, 2026-12-05)."""
    from shorts.media.captions import _sub_chunks, build_srt
    from shorts.models import SceneTiming, WordTiming

    words = [WordTiming(word="More", start=4.78, end=5.38), WordTiming(word="tea?", start=5.38, end=5.6),
             WordTiming(word="Lovely.", start=5.96, end=7.62)]
    shot2 = SceneTiming(index=1, start=3.56, duration=2.4, slot=2.4)
    shot3 = SceneTiming(index=2, start=5.96, duration=4.92, slot=4.92)
    (start, end, text), = _sub_chunks(words, shot2, "More tea?")
    assert text == "More tea?" and start == 4.78 and end == pytest.approx(5.95)
    assert [c[2] for c in _sub_chunks(words, shot3, "Lovely.")] == ["Lovely."]
    assert build_srt(words, [shot2, shot3], [("More tea?", False), ("Lovely.", False)]).count("Lovely.") == 1


def test_one_take_shots_say_they_share_the_first_keyframe(tmp_path):
    """Quick gags and legends: a take's later shots show its first keyframe until the take is rendered; their
    storyboard cards say so (the user took the identical pictures for a bug, 2026-12-09)."""
    import json

    from shorts import storyboard

    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a grey alien lands in a desert town", "trailer", "auto")
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    for i in range(4):  # back to before the render: no clips
        run.scene_file("clips", i, "mp4").unlink(missing_ok=True)
    d = json.loads((run.path / "film.json").read_text())
    d["format"] = "quick"
    for s in d["shots"]:
        s["scene"] = 1
    (run.path / "film.json").write_text(json.dumps(d))
    assert film.take_groups(film.load(run)) == [[0, 1, 2, 3]]
    where = [s["where"] for s in storyboard.summary(run)["scenes"]]
    assert where[0] == "" and all("same take as shot 1" in w for w in where[1:])
    clip = run.scene_file("clips", 1, "mp4")
    clip.parent.mkdir(parents=True, exist_ok=True)
    clip.write_bytes(b"x")  # rendered: shot 2 has its own picture now
    assert storyboard.summary(run)["scenes"][1]["where"] == ""


def test_take_preview_shows_on_the_first_card_until_the_take_exists(tmp_path):
    """H3 saves an early preview of a take while it renders (2026-12-09): the take's first card shows it until a
    newer clip exists."""
    import json
    import os
    import time

    from shorts import storyboard

    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a grey alien lands in a desert town", "trailer", "auto")
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    d = json.loads((run.path / "film.json").read_text())
    d["format"] = "quick"
    for s in d["shots"]:
        s["scene"] = 1
    (run.path / "film.json").write_text(json.dumps(d))
    prev = run.path / "clips" / "take_scene1_preview.mp4"
    prev.write_bytes(b"x")
    later = time.time() + 5
    os.utime(prev, (later, later))
    got = [s["preview"] for s in storyboard.summary(run)["scenes"]]
    assert got[0] == "clips/take_scene1_preview.mp4" and got[1:] == [None] * 3
    # the page's main player shows it too (2026-12-18), unless a final newer than the preview exists
    assert storyboard.summary(run)["take_preview"]["file"] == "clips/take_scene1_preview.mp4"
    assert storyboard.summary(run)["take_preview"]["shot"] == 1
    run.final_video.write_bytes(b"x")
    os.utime(run.final_video, (later + 1, later + 1))
    assert storyboard.summary(run)["take_preview"] is None
    os.utime(run.final_video, (later - 100, later - 100))
    clip = run.scene_file("clips", 0, "mp4")
    os.utime(clip, (later + 5, later + 5))  # the take is done: its clip is newer than the preview
    assert storyboard.summary(run)["scenes"][0]["preview"] is None
    assert storyboard.summary(run)["take_preview"] is None


def test_a_saved_preview_is_never_the_result(tmp_path, monkeypatch):
    from shorts.comfy.client import ComfyClient

    c = ComfyClient("http://box")
    monkeypatch.setattr(c, "queue", lambda w: "p1")
    monkeypatch.setattr(c, "wait", lambda pid, tick=None: {"outputs": {"15": {"images": [
        {"filename": "film_00001_.mp4"}]}, "35": {"images": [{"filename": "preview_ab_00001_.mp4"}]}}})
    monkeypatch.setattr(c, "download", lambda f, dest: dest.with_name(f["filename"]))
    assert c.run({}, tmp_path / "x.mp4", kind="video").name == "film_00001_.mp4"


def test_a_preview_still_being_written_is_not_taken(tmp_path, monkeypatch):
    import httpx

    from shorts.comfy.client import ComfyClient

    c = ComfyClient("http://box")
    body = [b"\x00\x00\x00\x18ftypisom" + b"\x00" * 36]  # the 48-byte start ComfyUI served mid-write
    monkeypatch.setattr(c._http, "get", lambda *a, **k: httpx.Response(200, content=body[0]))
    assert not c.fetch("preview_x_00001_.mp4", "shorts", tmp_path / "p.mp4") and not (tmp_path / "p.mp4").exists()
    body[0] += b"\x00\x00\x00\x08moov"
    assert c.fetch("preview_x_00001_.mp4", "shorts", tmp_path / "p.mp4")


def _two_speakers() -> FilmScript:
    return FilmScript.model_validate({
        "title": "t", "description": "d", "tags": [], "format": "quick", "look": "black_and_white",
        "film_title": "", "tagline": "",
        "cast": [{"id": "doctor", "name": "D", "look": "a scientist", "voice": "man_deep", "voice_effect": "none"},
                 {"id": "betty", "name": "B", "look": "an assistant", "voice": "woman", "voice_effect": "none"}],
        "scenes": [{"scene": 1, "setting": "a lab"}],
        "shots": [{"scene": 1, "speaker": "betty", "line": "Careful!", "characters": ["doctor", "betty"],
                   "kind": "dialogue", "image_prompt": "DOCTOR and BETTY", "action": "she points", "sound": "hum",
                   "camera": "zoom_in", "accent": ""},
                  {"scene": 1, "speaker": "doctor", "line": "Fascinating.", "characters": ["doctor", "betty"],
                   "kind": "dialogue", "image_prompt": "same", "action": "he nods", "sound": "hum",
                   "camera": "zoom_in", "accent": ""}],
        "music": {"tags": "fun", "bpm": 90, "key": "C major"}})


def test_speakers_with_a_film_voice_are_told_by_their_reference_tag():
    f = _two_speakers()
    plain = film.take_prompt(f, [0, 1])
    assert "in a deep, calm voice" in plain and "<Audio" not in plain
    p = film.take_prompt(f, [0, 1], refs=["doctor"])
    assert "says in the voice of <Audio 1>" in p and "in a deep, calm voice" not in p
    assert "in a clear woman's voice" in p  # betty has no film voice: described as before
    both = film.take_prompt(f, [0, 1], refs=["betty", "doctor"])
    assert both.index("<Audio 1>") < both.index("<Audio 2>")
    assert "in the voice of <Audio 2>" in film.talk_prompt(f, 1, refs=["betty", "doctor"])


def test_voice_refs_need_a_film_voice_and_a_provider_that_takes_them(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a grey alien lands in a desert town", "quick", "auto")
    run.write_json("film.json", _two_speakers().model_dump())
    f = film.load(run)

    class H3:
        voice_refs = True

    assert film.voice_refs(run, f, [0, 1], H3()) == []  # no film voices yet
    film.cast_dir(run).mkdir(exist_ok=True)
    src = tmp_path / "line.wav"  # half a second of quiet, a second of tone, quiet again
    ffmpeg.run(["-f", "lavfi", "-i", "sine=f=220:d=1", "-af", "adelay=500,apad=pad_dur=0.5", "-ar", "24000", src])
    out, dur = film.make_film_voice(run, "doctor", [src, src])
    assert out == film.film_voice(run, "doctor") and 2.2 < dur < 2.8  # trimmed to the sound, 0.35 s apart
    assert film.voice_refs(run, f, [0, 1], H3()) == [("doctor", out)]
    assert film.voice_refs(run, f, [0, 1], object()) == []  # LTX: no references
    with pytest.raises(ValueError):
        film.make_film_voice(run, "nobody", [src])
    with pytest.raises(ValueError):  # not rendered yet: its lines are TTS, not the film voice
        film.make_film_voice(run, "doctor")
