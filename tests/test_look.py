"""`shorts look` and `shorts compare` (2026-12-09): the hand checks of every finished film, as commands."""
from pathlib import Path

from shorts.media import ffmpeg, look


def _clip(out: Path, src: str, seconds: float, sound: bool = False) -> Path:
    args = ["-y", "-f", "lavfi", "-i", f"{src}=size=128x224:rate=25:duration={seconds}"]
    if sound:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac"]
    ffmpeg.run(args + ["-c:v", "libx264", "-pix_fmt", "yuv420p", out])
    return out


def test_lines_said_twice_missing_or_ad_libbed():
    lines = ["More tea?", "Lovely.", "Sugar?"]
    assert look.heard_problems("More tea. Lovely. Sugar.", lines) == []
    p = look.heard_problems("more tea more tea lovely", lines)  # H3's More Tea? take 1
    assert any("heard 2 times" in x and "More tea" in x for x in p) and any("Sugar" in x for x in p)
    p = look.heard_problems("It's done. Let's fix that leakage.", ["Let's fix that leakage."])  # the welder
    assert p == ["words in no line (ad-libs or garbled): it's done"]
    assert look.heard_problems("[pause 1.2] Fools!", ["[pause 1.2] [loud] Fools!"]) == []  # marks aren't words
    assert look.heard_problems("I'm all right.", ["I'm alright!"]) == []  # one word, two spellings


def test_hard_cuts_found_motion_ignored(tmp_path):
    a = _clip(tmp_path / "a.mp4", "testsrc2", 2)  # a moving test card: motion, no cut
    b = _clip(tmp_path / "b.mp4", "smptebars", 2)
    assert look.cut_times(a) == []
    joined = tmp_path / "ab.mp4"
    ffmpeg.run(["-y", "-i", a, "-i", b, "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", joined])
    (t,) = look.cut_times(joined)
    assert abs(t - 2.0) < 0.1


def test_compare_side_by_side(tmp_path):
    a = _clip(tmp_path / "a.mp4", "testsrc2", 2, sound=True)
    b = _clip(tmp_path / "b.mp4", "smptebars", 3)
    out = look.compare([a, b], tmp_path / "cmp.mp4", ["LTX: old", "H3"], height=224)
    assert abs(ffmpeg.duration(out) - 3.0) < 0.15 and ffmpeg.has_audio(out)  # the short one holds its last frame
    import subprocess

    info = subprocess.run([ffmpeg.ffmpeg_bin(), "-i", str(out)], capture_output=True, text=True).stderr
    assert "256x224" in info


def test_contact_sheet(tmp_path):
    sheet = look.contact_sheet(_clip(tmp_path / "a.mp4", "testsrc2", 3), tmp_path / "s.png")
    from PIL import Image

    with Image.open(sheet) as im:
        assert im.width == 200 * 3 and im.height > 300


def test_take_cut_check_needs_most_of_the_picture_to_change(tmp_path):
    """The take check (FILM_TEXT_RETRIES) uses the same cut finder: a moving picture is no cut (Betty's dash in
    GRAVITY was taken for one twice, 2026-12-09), a change of picture mid-take is."""
    from shorts.film.takes import hard_cut

    a = _clip(tmp_path / "a.mp4", "testsrc2", 2)
    b = _clip(tmp_path / "b.mp4", "smptebars", 2)
    assert hard_cut(a) is None
    joined = tmp_path / "ab.mp4"
    ffmpeg.run(["-y", "-i", a, "-i", b, "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", joined])
    (t,) = hard_cut(joined)
    assert isinstance(t, float) and abs(t - 2.0) < 0.1
