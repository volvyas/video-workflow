import zipfile
from pathlib import Path

from shorts import archive

FILES = {
    "manifest.json": "zip", "film.json": "zip", "layers/abc.json": "zip",
    "final.mp4": "keep", "The window.mp4": "keep",
    "images/scene_01.png": "zip", "images/scene_12.png": "zip",
    "cast/walter.png": "zip", "cast/walter_voice.wav": "zip", "cast/narrator_voice.wav": "zip",
    "audio/scene_01.wav": "delete", "audio/voice.wav": "delete", "music.mp3": "delete",
    "clips/scene_01.mp4": "delete", "clips/take_scene1.mp4": "delete", "segments/seg_01.mp4": "delete",
    "preview/preview.mp4": "delete",
    "images/candidates/scene_01_123.png": "delete", "images/try1_0.png": "delete",
    "cast/candidates/walter_1.png": "delete",
    "captions.ass": "zip", "render.log": "zip", "segments/list.txt": "zip", "layers/abc_mask.png": "zip",
    "visual_style.cinematic.txt": "zip",
}


def _run(tmp_path: Path) -> Path:
    d = tmp_path / "run"
    for rel in FILES:
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(rel)
    return d


def test_each_file_gets_the_right_action(tmp_path):
    d = _run(tmp_path)
    got = {str(f.relative_to(d)): k for k, fs in archive.plan(d).items() for f in fs}
    assert got == FILES


def test_cleanup_deletes_zips_and_keeps(tmp_path):
    d = _run(tmp_path)
    s = archive.cleanup(d)
    assert s["counts"] == {"keep": 2, "delete": 10, "zip": 13}
    assert sorted(s["videos"]) == ["The window.mp4", "final.mp4"]
    left = sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file())
    assert left == sorted([k for k, v in FILES.items() if v == "keep"] + ["archive.zip"])
    assert left == ["The window.mp4", "archive.zip", "final.mp4"]  # only the videos and the zip stay
    assert not any(p.is_dir() for p in d.iterdir())  # emptied folders are removed
    with zipfile.ZipFile(d / "archive.zip") as z:
        assert sorted(z.namelist()) == sorted(k for k, v in FILES.items() if v == "zip")
        assert z.read("captions.ass").decode() == "captions.ass"
        assert z.read("cast/walter_voice.wav").decode() == "cast/walter_voice.wav"


def test_second_cleanup_adds_to_the_archive(tmp_path):
    d = _run(tmp_path)
    archive.cleanup(d)
    (d / "render.log").write_text("again")  # e.g. unzipped, re-made, archived again
    archive.cleanup(d)
    with zipfile.ZipFile(d / "archive.zip") as z:
        logs = [n for n in z.namelist() if n.startswith("render.log")]
        assert len(logs) == 2 and archive.summary(d)["archived"]
    assert sorted(p.name for p in d.iterdir()) == ["The window.mp4", "archive.zip", "final.mp4"]


def test_screenshot_frames_are_kept():
    from pathlib import Path

    assert archive.kind(Path("The-Girl-on-Route-9-sample.png")) == "keep"
    assert archive.kind(Path("The-Girl-on-Route-9-sample-2.png")) == "keep"
    assert archive.kind(Path("images/scene_01-sample.png")) != "keep"
