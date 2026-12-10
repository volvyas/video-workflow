"""Run folders renamed to the film's title (shorts.rename): after the script, by hand, old paths still open."""

import json

from shorts import film, history, pipeline, rename
from shorts.run import Run
from test_film import FILM
from test_pipeline_e2e import make_ctx


def test_film_folder_takes_the_title_after_the_script(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a grey alien lands in a desert town", "trailer", "auto")
    old = run.path
    assert old.name.endswith("_a-grey-alien-lands-in-a-desert-town")
    pipeline.execute(ctx, [run], ["script"])
    date = old.name.split("_")[0]
    assert run.id == f"{date}_they-came-from-beyond" and run.path.exists() and not old.exists()
    assert run.manifest.run_id == run.id and Run.open(run.path).stage("script").status == "done"
    assert Run.open(old).path == run.path  # an old path in a script still opens the run


def test_rename_by_hand_follows_history_and_old_names(tmp_path):
    ctx = make_ctx(tmp_path, **FILM, film_rename_to_title="false")
    run = film.create(ctx, "two cavemen and a wolf", "trailer", "auto")
    first = run.id
    pipeline.execute(ctx, [run], ["script"])
    assert run.id == first  # the setting is off
    h = history.load(ctx.app)
    h.entries.append(history.HistoryEntry(id=first, topic="film", title="x"))
    history.save(ctx.app, h)
    f = json.loads((run.path / "film.json").read_text())
    f["film_title"], f["title"] = "", "The Cavemen: the first dog | Cavemen"
    (run.path / "film.json").write_text(json.dumps(f))
    assert rename.title_of(run) == "The Cavemen: the first dog"
    rename.rename(ctx.app, run)
    assert run.id.endswith("_the-cavemen-the-first-dog") and history.load(ctx.app).get(run.id)
    second = run.id
    rename.rename(ctx.app, run, "The First Dog")
    m = json.loads((run.path.parent / ".renamed.json").read_text())
    assert m == {first: run.id, second: run.id}  # the oldest name leads to the newest
    other = film.create(ctx, "the first dog", "trailer", "auto")
    rename.rename(ctx.app, other, "The First Dog")
    assert other.id == run.id + "-2"  # a taken name gets a number
