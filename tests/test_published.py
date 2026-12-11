"""Deployed to YouTube / TikTok checkboxes (shorts.published), shown next to the run's status on the storyboard."""

import pytest

from shorts import film, published
from test_film import FILM
from test_pipeline_e2e import make_ctx


def test_published_checkboxes(tmp_path):
    ctx = make_ctx(tmp_path, **FILM)
    run = film.create(ctx, "a robot visits a diner")
    assert published.get(run) == {"youtube": False, "tiktok": False}
    assert published.labels(published.get(run)) == ["Not deployed"]
    published.set_(run, "youtube", True)
    published.set_(run, "tiktok", True)
    assert published.labels(published.get(run)) == ["Deployed to YT", "Deployed to TT"]
    published.set_(run, "youtube", False)
    assert published.labels(published.get(run)) == ["Deployed to TT"]
    with pytest.raises(ValueError):
        published.set_(run, "vimeo", True)
    run.save()  # a render rewriting the manifest keeps them
    assert published.get(run)["tiktok"] is True
