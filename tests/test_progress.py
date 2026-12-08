"""Rough render progress (src/shorts/progress.py): percent and time left from the units still to render."""
import time

from shorts import progress
from shorts.run import StageRecord
from test_pipeline_e2e import make_ctx, new_run


def test_estimate_learns_speed_and_caps_a_slow_unit(tmp_path, monkeypatch):
    ctx = make_ctx(tmp_path, review_enabled="false", image_qa_enabled="false", llm_mock_scenes=2)
    run = new_run(ctx)
    assert progress.estimate(run) is None  # nothing rendering
    now = [1000.0]
    monkeypatch.setattr(progress.time, "time", lambda: now[0])
    run.manifest.stages["motion"] = StageRecord(status="running", started_at=now[0])
    progress.start(run, [10.0, 10.0])
    assert progress.rate(run.path.parent) == progress.DEFAULT_RATE
    assert progress.estimate(run, now[0])["percent"] == 0
    progress.begin(run)
    now[0] += 200  # half of 10 s x 40 s/s
    e = progress.estimate(run, now[0])
    assert e["percent"] == round(progress.MOTION_SHARE * 25) and e["eta_s"] == 200 + 400 + 30
    now[0] += 10_000  # far too long: waits at 95 % of its share instead of passing it
    assert progress.estimate(run, now[0])["percent"] == round(progress.MOTION_SHARE * 100 * 0.95 / 2)
    progress.finish(run)  # 10_200 s for 10 s of film: learned
    assert progress.rate(run.path.parent) == 1020.0
    assert progress.estimate(run, now[0])["percent"] == round(progress.MOTION_SHARE * 50)
    run.manifest.stages["assemble"] = StageRecord(status="running")
    assert progress.estimate(run)["percent"] == round(progress.MOTION_SHARE * 100 + 3)


def test_estimate_ignores_a_file_from_an_earlier_render(tmp_path):
    ctx = make_ctx(tmp_path, review_enabled="false", image_qa_enabled="false", llm_mock_scenes=2)
    run = new_run(ctx)
    progress.start(run, [5.0])
    run.manifest.stages["motion"] = StageRecord(status="running", started_at=time.time() + 60)
    assert progress.estimate(run) is None


def test_a_retake_adds_a_unit_instead_of_waiting_at_the_cap(tmp_path, monkeypatch):
    ctx = make_ctx(tmp_path, review_enabled="false", image_qa_enabled="false", llm_mock_scenes=2)
    run = new_run(ctx)
    now = [1000.0]
    monkeypatch.setattr(progress.time, "time", lambda: now[0])
    run.manifest.stages["motion"] = StageRecord(status="running", started_at=now[0])
    progress.start(run, [5.0, 10.0])
    progress.begin(run)
    now[0] += 200
    progress.finish(run)
    progress.begin(run)
    now[0] += 10_000  # the second take ran long, and gets rendered again
    stuck = progress.estimate(run, now[0])
    progress.retry(run)
    e = progress.estimate(run, now[0])
    assert e["retries"] == 1 and "retries" not in stuck
    assert e["percent"] < stuck["percent"] and e["eta_s"] > stuck["eta_s"]
    progress.retry(run)
    assert progress.estimate(run, now[0])["retries"] == 2
