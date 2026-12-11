"""Data models shared by stages and providers.

Models used as LLM structured output (IdeaBatch, Script) deliberately avoid defaults and
validation constraints: strict JSON-schema modes in Claude / Ollama / OpenAI-compatible servers
require every property to be present and support only a subset of JSON Schema.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema

Camera = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down"]


# ---------------------------------------------------------------- LLM outputs
class Idea(BaseModel):
    title: str = Field(description="Working title, max ~60 characters")
    hook: str = Field(description="The first spoken sentence; must create curiosity within 2 seconds")
    angle: str = Field(description="What the video is about and the payoff the viewer gets")
    why_it_works: str = Field(description="Why this would be watched to the end and shared")


class IdeaBatch(BaseModel):
    ideas: list[Idea]


class Scene(BaseModel):
    narration: str = Field(description="Exactly what the voice says during this scene")
    image_prompt: str = Field(description="Detailed visual description for a text-to-image model, no text in image")
    motion_prompt: str = Field(description="Short description of motion for an image-to-video model")
    camera: Camera = Field(description="Camera move used if the scene is animated as a still")
    on_screen_text: str = Field(description="Optional short overlay text; empty string if none")
    accent: str = Field(default="", description="The ONE word of this scene's narration to stress visually (a "
                        "number or the key noun), copied exactly from the narration; empty string if none")


Key = Literal[
    "C major", "C# major", "D major", "Eb major", "E major", "F major", "F# major", "G major", "Ab major", "A major",
    "Bb major", "B major", "C minor", "C# minor", "D minor", "Eb minor", "E minor", "F minor", "F# minor", "G minor",
    "Ab minor", "A minor", "Bb minor", "B minor",
]


class MusicSpec(BaseModel):
    tags: str = Field(default="", description="Instrumental background score for this video as comma-separated "
                      "music tags: genre, mood, 2-4 instruments, production style; always ends with 'instrumental'")
    bpm: int = Field(default=90, description="Tempo, 60-140")
    key: Key = Field(default="A minor", description="Musical key")


# ---------------------------------------------------------------- films (shorts film)
FilmFormat = Literal["trailer", "story", "dialogue", "legend", "movie", "quick"]
FilmLook = Literal["technicolor", "black_and_white"]
ShotKind = Literal["dialogue", "action", "quiet"]
VoiceType = Literal["man_deep", "man_young", "man_british", "woman", "woman_british", "child", "creature"]
VoiceEffect = Literal["none", "alien", "robot", "radio"]


class CastMember(BaseModel):
    id: str = Field(description="Short lowercase id used in shots, e.g. 'hero', 'alien', 'reporter'")
    name: str = Field(description="Character name as said in the film, or a role like 'The Visitor'")
    look: str = Field(description="Photorealistic appearance for a portrait: species/age/sex, face, hair, build, "
                      "exact clothing and colors, in the 1950s-60s style. Badges, emblems and insignia with their count "
                      "and place ('a single silver star badge over the left pocket'). No real or famous people")
    voice: VoiceType = Field(description="Voice type; 'creature' for monsters and aliens that speak")
    voice_effect: VoiceEffect = Field(description="Effect on this character's voice ('alien' for otherworldly "
                                      "beings, 'robot' for machines, 'radio' for a voice over a radio)")
    # A real person playing themself (a friend's cameo, 2026-12-08): their own recorded voice is in
    # cast/<id>_voice.wav and LTX's voice is always converted to it, whatever the format keeps otherwise.
    # Set by hand in film.json; hidden from the script LLM's schema.
    own_voice: SkipJsonSchema[bool] = False
    # two people of the same kind in a shot were "the man on the left/right": H3 then moved the listener's lips with
    # the speaker's line (the first dog, 2026-12-11; LTX swapped lines the same way). Their most visible feature
    # tells them apart.
    who: str = Field(default="", description="How the video names this character when another of the same kind "
                     "(two men, two women) is in the shot: 'the' + the most visible difference + man/woman, e.g. "
                     "'the small red-haired man', 'the big black-bearded man'")


class Prop(BaseModel):
    """An object that must look the same in every shot (a car, a ship): a reference picture is made from its look,
    like a character's portrait, and the shots that list it are drawn from that picture (2026-11-25: the cars at
    the drive-in kept changing and facing the wrong way)."""
    id: str = Field(description="Short lowercase id used in shots, e.g. 'car_rear'")
    name: str = Field(description="What it is in plain words, used in the prompts, e.g. 'car'")
    look: str = Field(description="What the reference picture shows, including the side it is seen from, e.g. "
                      "'a 1957 two-tone red and white Chevrolet sedan seen straight from behind'")


class FilmScene(BaseModel):
    scene: int = Field(description="Scene number, 1-based")
    setting: str = Field(description="Where and when: the place, time of day and lighting, identical for every shot "
                         "of the scene, e.g. 'the dusty main street of a 1950s desert town at noon, harsh sunlight'")
    # movies (`shorts movie`): the outline's plan for the scene, kept for writing its shots and for the storyboard
    act: int = Field(default=0, description="Number of the act this scene belongs to")
    summary: str = Field(default="", description="What happens in the scene, 2-3 sentences")
    seconds: float = Field(default=0.0, description="Planned length of the scene in seconds")
    characters: list[str] = Field(default_factory=list, description="Ids of cast members in the scene")


class FilmShot(BaseModel):
    scene: int = Field(default=0, description="Number of the scene this shot belongs to")
    speaker: str = Field(description="'narrator' or the id of the cast member who speaks the line")
    line: str = Field(description="The spoken words of this shot (narrator or character), max 16 words; narrator "
                      "lines may hold delivery marks [pause N] and [loud]")
    characters: list[str] = Field(description="Ids of cast members visible in the shot, at most 2 (can be empty)")
    kind: ShotKind = Field(description="'dialogue' = the speaker talks on camera (close or medium shot, lip sync); "
                           "'action' = something happens (movement, effects); 'quiet' = an atmospheric moment")
    image_prompt: str = Field(description="The first frame: setting, composition, lighting, what each visible "
                              "character does. Refer to characters only by their id in CAPITALS (e.g. HERO), "
                              "never describe their faces or clothes. No signs, posters or written words")
    action: str = Field(description="What moves during the shot, ONE simple continuous action; characters stay in "
                        "frame; the camera move")
    sound: str = Field(description="Sound effects and ambience of the shot (no speech), e.g. 'theremin hum, wind'")
    camera: Camera
    accent: str = Field(description="The one word of the line to stress visually, copied exactly; '' if none")
    continues: bool = Field(default=False, description="True only when this shot goes on from the previous one "
                            "without a cut (same place and moment, e.g. the listener's reply): its first frame is "
                            "the previous shot's last frame")
    props: list[str] = Field(default_factory=list, description="Ids of props whose reference picture this shot is "
                             "drawn from; characters + props at most 2")
    seconds: float = Field(default=0.0, description="Movies: how long the shot lasts in seconds (silent shots "
                           "have no line: this is their whole length); 0 = as long as the line")
    new_take: bool = Field(default=False, description="Movies: True when this shot starts a new continuous camera "
                           "take within its scene (a cut to a new angle, with a new first frame)")
    sting: bool = Field(default=False, description="True when this shot starts a scary moment (the threat appears, a shock, an attack): a low orchestral hit plays on its first frame. 2-4 shots per film, never the first or the promo shot")


class FilmScript(BaseModel):
    title: str = Field(description="YouTube title, max 70 characters")
    description: str = Field(description="YouTube description, 1-3 sentences plus hashtags")
    tags: list[str]
    format: FilmFormat
    look: FilmLook
    film_title: str = Field(description="The fictional film's title for the title card, in the era's style, e.g. "
                            "'THEY CAME FROM BEYOND!'")
    tagline: str = Field(description="Teaser line on the closing card, e.g. 'IT CRAWLS FROM THE DEEP' (max 8 words); "
                         "never about theaters, seasons or 'coming soon' (the narrator's promo says that)")
    hook: str = Field(default="", description="3-5 word hook shown big over the first second, e.g. 'CAVEMAN "
                      "BARBER' or 'NEVER TAKE THIS ELEVATOR': makes the viewer stay; never gives away the payoff")
    cast: list[CastMember]
    scenes: list[FilmScene] = Field(default_factory=list, description="2-3 scenes, each in one place and time")
    props: list[Prop] = Field(default_factory=list, description="Reference objects (hand-written scripts; may stay "
                              "empty)")
    shots: list[FilmShot]
    music: MusicSpec
    # movies (`shorts movie`, 2026-11-29): any genre and era, 16:9, several acts with their own music
    aspect: Literal["portrait", "landscape"] = "portrait"
    style: str = Field(default="", description="The film's look for every picture and video prompt: era, genre, "
                       "film stock, lighting, e.g. '1966 color film, small-town thriller, 35mm, natural light'; "
                       "'' = the 1950s sci-fi look")
    aged: bool = Field(default=True, description="Aged print look: grade, grain, scratches and dust")
    acts: list["MovieAct"] = Field(default_factory=list)


class MovieAct(BaseModel):
    act: int = Field(description="Act number, 1-based")
    summary: str = Field(description="What the act does in the story, 1-2 sentences")
    music: MusicSpec = Field(description="The act's score (its mood); the acts' cues are joined with crossfades")


class MovieOutline(BaseModel):
    """Step 1 of a movie script: the story as acts and scenes, without shots (the local LLM can't write 40-70 shots
    in one answer)."""
    title: str = Field(description="YouTube title, max 70 characters")
    description: str = Field(description="YouTube description, 2-4 sentences plus hashtags")
    tags: list[str]
    film_title: str = Field(description="The film's title for the title card")
    tagline: str = Field(description="The closing card, e.g. 'THE END'")
    look: FilmLook = Field(description="technicolor (color) or black_and_white")
    style: str = Field(description="The film's look in one line: era, genre, film stock, lighting")
    aged: bool = Field(description="True for an old film print look (grain, scratches); False for a clean picture")
    cast: list[CastMember]
    props: list[Prop]
    acts: list[MovieAct]
    scenes: list[FilmScene]


class MovieSceneShots(BaseModel):
    """Step 2 of a movie script: one scene's shots."""
    shots: list[FilmShot]


FilmScript.model_rebuild()


class Script(BaseModel):
    title: str = Field(description="YouTube title, max 70 characters, no clickbait lies")
    description: str = Field(description="YouTube description, 1-3 sentences plus hashtags")
    tags: list[str]
    visual_style: str = Field(
        default="",  # default only for scripts saved before this field existed; LLM schema still requires it
        description="One consistent look for every scene of this video (medium, palette, lighting, lens), "
                    "appended to every image prompt, in English"
    )
    scenes: list[Scene]
    music: MusicSpec = Field(default_factory=MusicSpec,  # default only for scripts saved before this field existed
                             description="Background music that fits this video's topic, mood and pace")

    @property
    def narration(self) -> str:
        from shorts.media.speech import plain

        return " ".join(plain(s.narration) for s in self.scenes)


Verdict = Literal["correct", "incorrect", "unverifiable", "opinion"]


class ClaimCheck(BaseModel):
    claim: str = Field(description="A factual statement made in the narration")
    verdict: Verdict
    correction: str = Field(description="Accurate replacement wording if not correct; empty string otherwise")
    source: str = Field(description="URL or reference supporting the verdict; empty string if none")


class ScriptReview(BaseModel):
    claims: list[ClaimCheck]
    score: int = Field(description="Overall quality of the reviewed script, 1-10 (hook, pacing, payoff, accuracy)")
    hook_score: int = Field(description="Strength of the first sentence as a scroll-stopper, 1-10")
    problems: list[str] = Field(description="Concrete weaknesses of the reviewed script, each with a fix suggestion")


class SceneFix(BaseModel):
    scene: int = Field(description="Scene number as given in the request (1-based)")
    narration: str = Field(description="The corrected narration for that scene")


class SceneFixes(BaseModel):
    scenes: list[SceneFix]


class ImageVerdict(BaseModel):
    inventory: str = Field(default="", description="FIRST look carefully: list every person, creature and object "
                           "you see, where it is (top/middle/bottom, left/right), and how each one connects to the "
                           "others. Count each person's or creature's arms, legs, hands and heads.")
    fused_objects: bool = Field(default=False, description="Two separate things merged into one: a person or "
                                "animal grown into a machine, building or another body, limbs or body parts coming "
                                "out of objects, objects passing through each other, body parts with no owner")
    matches_prompt: bool = Field(description="The main subject and setting of the prompt are clearly shown")
    has_text_or_watermark: bool = Field(description="Any letters, words, logos, signatures or watermarks visible")
    has_artifacts: bool = Field(description="Deformed anatomy, extra/missing limbs or fingers, melted objects, "
                                            "garbled faces, obvious AI glitches")
    score: int = Field(description="Overall usability as a Shorts frame, 1-10")
    problems: list[str]

    def acceptable(self, min_score: int) -> bool:
        return self.matches_prompt and not self.has_text_or_watermark and not self.has_artifacts \
            and not self.fused_objects and self.score >= min_score


class PremiseCheck(BaseModel):
    premise: str = Field(description="The central factual claim the idea depends on, in one sentence")
    verdict: Literal["true", "misleading", "false", "unverifiable"] = Field(
        description="true: accurate; misleading: partly true or exaggerated, fixable; false: a myth or wrong; "
                    "unverifiable: no reliable evidence either way")
    explanation: str = Field(description="What the evidence says, 1-3 sentences")
    corrected_premise: str = Field(description="An accurate version of the premise that keeps the surprise, "
                                   "or empty string if the premise is true")
    source: str = Field(description="URL of the best supporting source, or empty string")


# ---------------------------------------------------------------- internal
class StoredIdea(Idea):
    id: str
    topic: str
    used_by: str | None = None  # run id that consumed this idea
    premise: PremiseCheck | None = None  # fact-check of the idea's central claim (IDEAS_FACT_CHECK)
    similar_to: list[str] = Field(default_factory=list)  # earlier history entries it resembles (not auto-picked)


class IdeaPool(BaseModel):
    topic: str
    ideas: list[StoredIdea] = Field(default_factory=list)


class WordTiming(BaseModel):
    word: str
    start: float
    end: float


class SceneTiming(BaseModel):
    index: int
    start: float
    duration: float  # audio duration of the scene (without trailing gap)
    slot: float  # time this scene occupies on the timeline (audio + gap)


class VideoMeta(BaseModel):
    title: str
    description: str
    tags: list[str] = Field(default_factory=list)
    privacy: Literal["private", "unlisted", "public"] = "private"
    publish_at: str | None = None  # RFC3339; requires privacy=private
    made_for_kids: bool = False
    synthetic_media: bool = True
