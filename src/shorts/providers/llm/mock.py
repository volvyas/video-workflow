"""Deterministic offline LLM for tests and dry runs."""

from __future__ import annotations

import re

from pathlib import Path

from shorts.models import CastMember, FilmScene, FilmScript, FilmShot, MusicSpec, Idea, IdeaBatch, ImageVerdict, Scene, SceneFix, SceneFixes, Script, ScriptReview
from shorts.providers.base import LLMProvider, ProviderError, ProviderSettings, T

_CAMERAS = ["zoom_in", "pan_right", "zoom_out", "pan_left", "pan_up", "pan_down"]


class MockSettings(ProviderSettings):
    scenes: int = 5
    review_score: int = 8  # score returned by script reviews
    image_score: int = 8  # score returned by image checks (set low to exercise re-rolls)
    web_search: bool = True
    similarity_score: int = 2  # 0-10 returned for every candidate by the llm similarity check
    premise_verdict: str = "true"  # verdict of idea premise checks


class MockLLM(LLMProvider):
    name = "mock"
    env_prefix = "LLM_MOCK_"
    Settings = MockSettings
    settings: MockSettings
    supports_vision = True

    @property
    def supports_web_search(self) -> bool:
        return self.settings.web_search

    def research(self, *, system: str, prompt: str) -> str:
        return "Mock research: all claims look correct. Source: https://example.com"

    def generate_json(self, *, system: str, prompt: str, schema: type[T], images: list[Path] | None = None) -> T:
        if schema.__name__ == "PremiseCheck":
            v = self.settings.premise_verdict
            return schema(premise="mock premise", verdict=v, explanation=f"mock says {v}",
                          corrected_premise="" if v == "true" else "a corrected mock premise", source="")
        if schema.__name__ == "SimilarityJudgement":
            n = len(re.findall(r"^\d+\. ", prompt.split("EARLIER:")[-1], re.M))
            return schema.model_validate({"items": [{"index": i + 1, "score": self.settings.similarity_score,
                                                     "reason": "mock"} for i in range(n)]})
        if schema.__name__ == "SearchQueries":
            return schema(queries=["mock claim one", "mock claim two"])
        if schema is ScriptReview:
            return ScriptReview(claims=[], score=self.settings.review_score, hook_score=self.settings.review_score,
                                problems=[] if self.settings.review_score >= 7 else ["weak hook"])
        if schema is FilmScript:
            kinds = [("narrator", [], "action"), ("hero", ["hero"], "dialogue"), ("alien", ["alien", "hero"], "dialogue"),
                     ("narrator", ["hero"], "quiet")]
            shots = []
            for i in range(self.settings.scenes):
                spk, chars, kind = kinds[i % len(kinds)]
                last = i == self.settings.scenes - 1
                spk = "narrator" if last else spk
                shots.append(FilmShot(scene=1 if i < (self.settings.scenes + 1) // 2 else 2, speaker=spk, line="This winter... at a theater near you." if last else
                                      f"Shot {i + 1} line, they came from beyond the stars.",
                                      characters=chars, kind=kind,
                                      image_prompt=(f"{' and '.join(c.upper() for c in chars)} in a desert at night, "
                                                    f"shot {i + 1}" if chars else f"A desert at night, shot {i + 1}"),
                                      action="slow push-in", sound="theremin hum", camera=_CAMERAS[i % len(_CAMERAS)],
                                      accent="beyond", sting=i == 2))
            return FilmScript(title="Mock film", description="A mock film. #shorts", tags=["film"], format="trailer",
                              look="black_and_white", film_title="THEY CAME FROM BEYOND!", tagline="NO ONE WAS READY",
                              cast=[CastMember(id="hero", name="Dr. Carter", look="a scientist in a lab coat",
                                               voice="man_deep", voice_effect="none"),
                                    CastMember(id="alien", name="The Visitor", look="a grey alien in silver",
                                               voice="creature", voice_effect="alien")],
                              scenes=[FilmScene(scene=1, setting="a desert road at night, moonlight"),
                                      FilmScene(scene=2, setting="a roadside diner at night, warm neon light")],
                              shots=shots, music=MusicSpec(tags="orchestral, theremin", bpm=90, key="D minor"))
        if schema.__name__ == "MovieOutline":  # `shorts movie` step 1: 2 acts, 3 scenes of 10 s
            m = re.search(r"about (\d+) seconds", system)
            each = max(10, int(m.group(1)) // 3) if m else 10
            cast = [CastMember(id="hero", name="Dr. Carter", look="a scientist in a lab coat", voice="man_deep",
                               voice_effect="none"),
                    CastMember(id="wife", name="Mary", look="a woman in a blue dress", voice="woman",
                               voice_effect="none")]
            return schema.model_validate({
                "title": "Mock movie", "description": "A mock movie.", "tags": ["movie"],
                "film_title": "THE MOCK", "tagline": "THE END", "look": "technicolor",
                "style": "1966 color film, small-town thriller, 35mm", "aged": True,
                "cast": [c.model_dump() for c in cast], "props": [],
                "acts": [{"act": 1, "summary": "It begins.", "music": {"tags": "calm unease, strings", "bpm": 60,
                                                                       "key": "A minor"}},
                         {"act": 2, "summary": "It ends.", "music": {"tags": "dread, low brass", "bpm": 64,
                                                                     "key": "D minor"}}],
                "scenes": [{"scene": n, "act": 1 if n < 3 else 2, "setting": f"a river town street {n}, dusk",
                            "summary": f"Scene {n} happens.", "seconds": each, "characters": ["hero", "wife"]}
                           for n in (1, 2, 3)]})
        if schema.__name__ == "MovieSceneShots":  # step 2: two takes, the second a silent beat
            base = dict(characters=["hero", "wife"], image_prompt="HERO and WIFE on the porch", action="slow push-in",
                        sound="crickets", camera="zoom_in", accent="")
            return schema(shots=[
                FilmShot(speaker="hero", line="Did you hear that, Mary?", kind="dialogue", seconds=4.0, new_take=True,
                         **base),
                FilmShot(speaker="wife", line="It came from the river.", kind="dialogue", seconds=3.0, **base),
                FilmShot(speaker="narrator", line="", kind="quiet", seconds=3.0, new_take=True,
                         **{**base, "characters": []}, sting=True)])
        if schema is SceneFixes:
            return SceneFixes(scenes=[SceneFix(scene=int(n), narration=f"Scene {n} now says something accurate instead.")
                                      for n in re.findall(r"^SCENE (\d+) TO FIX", prompt, re.M)])
        if schema is ImageVerdict:
            ok = self.settings.image_score >= 6
            return ImageVerdict(matches_prompt=ok, has_text_or_watermark=False, has_artifacts=not ok,
                                score=self.settings.image_score, problems=[] if ok else ["mock artifact"])
        if schema is IdeaBatch:
            m = re.search(r"Generate (\d+)", prompt)
            n = int(m.group(1)) if m else 5
            topic = (re.search(r"Topic: (.+)", prompt) or [None, "things"])[1].strip()
            return IdeaBatch(ideas=[
                Idea(title=f"Mock idea {i + 1} about {topic}", hook=f"You won't believe fact number {i + 1}.",
                     angle="A quick surprising fact.", why_it_works="Curiosity gap.")
                for i in range(n)
            ])
        if schema is Script:
            return Script(
                title="Mock short", description="A mock video. #shorts", tags=["mock", "test"],
                visual_style="flat pastel illustration",
                scenes=[
                    Scene(narration=f"This is scene number {i + 1}, and it says something interesting.",
                          image_prompt=f"mock scene {i + 1}", motion_prompt="slow camera push",
                          camera=_CAMERAS[i % len(_CAMERAS)], on_screen_text="")
                    for i in range(self.settings.scenes)
                ],
            )
        raise ProviderError(f"mock LLM has no canned output for {schema.__name__}")
