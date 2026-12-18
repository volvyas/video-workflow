"""Configuration: .env loading, global AppSettings, and per-provider settings extraction.

Precedence (highest first): real environment variables > style profile (STYLE_PROFILE=name loads
styles/<name>.env) > the .env file > defaults in code. Empty values (`KEY=`) are treated as "not set".
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class ConfigError(RuntimeError):
    pass


class AppSettings(BaseModel):
    """Global settings. Every field maps to the upper-cased env var of the same name."""

    model_config = ConfigDict(extra="ignore")

    # --- provider selection -------------------------------------------------
    llm_provider: str = "mock"
    ideas_llm_provider: str | None = None
    script_llm_provider: str | None = None
    review_llm_provider: str | None = None
    image_qa_llm_provider: str | None = None  # must be vision-capable
    similarity_llm_provider: str | None = None  # only for SIMILARITY_PROVIDER=llm
    tts_provider: str = "mock"
    align_provider: str = "proportional"
    image_provider: str = "mock"
    motion_provider: str = "kenburns"
    motion_fallback: str | None = "kenburns"
    motion_secondary: str | None = None  # e.g. parallax: scenes that don't get the primary, before the fallback
    motion_scenes: str = "all"  # all | none | first:N | every:N
    uploader: str = "none"
    music_provider: str = "folder"  # comfyui (generated per video, e.g. ACE-Step) | folder (MUSIC_DIR) | none
    search_provider: str = "none"  # web search for local-LLM fact-checking: ddgs | searxng | none
    similarity_provider: str = "lexical"  # history repeat check: lexical | embeddings | llm | none

    # --- content ------------------------------------------------------------
    content_language: str = "English"
    channel_brief: str = "A faceless YouTube Shorts channel with surprising, accurate, fast-paced facts."
    video_target_seconds: int = 40
    style_profile: str | None = None  # name of a styles/<name>.env file (see Env.load)
    style_prompt: str = "cinematic, highly detailed, dramatic lighting, vertical composition"
    style_guide: str = ""  # extra visual instructions for the script writer, set by style profiles
    negative_prompt: str = "text, watermark, logo, blurry, lowres, deformed, extra fingers"

    # --- films (shorts film) ----------------------------------------------------
    # 25 s (was 55): retention fell through every 35-45 s film; short is easier to watch to the end (2026-12-04)
    film_target_seconds: int = 25
    # the characters tell trailers and legends, the narrator speaks only at the very end: viewers swiped away at every
    # narrator line in the retention graphs (2026-12-04). False = the narrator frames it as before
    film_narrator_end: bool = True
    film_image_provider: str = "klein"  # shots built from the cast portraits (reference images)
    film_motion_provider: str = "film_ltx"  # LTX with sound / lip sync; quiet shots use MOTION_SECONDARY
    film_portrait_width: int = 832
    film_portrait_height: int = 1216
    # props (reference pictures of objects, e.g. the car): landscape, a car or ship is wide (2026-11-25)
    film_prop_width: int = 1216
    film_prop_height: int = 832
    film_min_shot_seconds: float = 5.0  # short lines are followed by silence up to this shot length
    film_clip_audio_db: float = -10.0  # LTX sound of action shots, relative to the voices (dB)
    film_grade: bool = True  # era look: B&W or Technicolor grade, grain, gate weave
    film_voice_convert: bool = True  # dialogue: convert LTX's voice to the character's cast voice (Chatterbox VC)
    film_vc_workflow: Path = Path("workflows/vc_chatterbox.json")
    # narrator [joy] and [fear]: the Chatterbox recording is edited by Step Audio EditX (TTS Audio Suite on ComfyUI):
    # [joy] = a chuckle before the sentence, [fear] = whispered. The user picked these by ear from 9 variants
    # (scratch/film/voices/editx/, 2026-12-03); the old pitch/vibrato effects only sounded "softened".
    # "none" = the old effects, no ComfyUI step
    film_emotion_edit: str = "editx"
    film_editx_workflow: Path = Path("workflows/edit_stepaudio_editx.json")
    # the 2026-01-23 weights failed to load on the AI box (tokenizer); not retried since the protobuf fix
    film_editx_model: str = "Step-Audio-EditX-2025-11-28"
    # narrator lines: each sentence recorded on its own, joined with these pauses (seconds); [pause N] overrides
    film_sentence_pause: float = 0.35
    # each recorded line is transcribed and compared with its text; below this share of matching words it's recorded
    # again with another seed, up to FILM_LINE_RETRIES times, keeping the best (shot 6 once came back garbled)
    film_line_check: float = 0.85
    film_line_retries: int = 2
    film_ellipsis_pause: float = 0.8  # after "..." (a trailer beat)
    # voice types that keep LTX's own voice (the conversion made women sound robotic, whatever the sample; 2026-11-22)
    film_keep_ltx_voice: str = "woman,woman_british"
    # legends (one take per scene): every character keeps LTX's own voice; the user found the converted man's
    # voice sounded generated next to LTX's (Blue Streetcar A/B, 2026-11-24)
    film_take_ltx_voice: bool = True
    film_narrator_voice: str = "am_onyx"  # Kokoro preset for the narrator's sample (deep); "" = the default TTS voice
    film_narrator_effect: str = "announcer"  # deeper, warm, period bandwidth (none | announcer | radio)
    film_title_font: str = "Ultra"  # period title card (assets/fonts/Ultra-Regular.ttf)
    film_title_size: int = 132
    film_title_seconds: float = 2.8  # how long the title card stays over the opening shot
    # when the title card appears: "after_line" = once the opening shot's line is said, so the face and the first words
    # come first, uncovered; "start" = over the opening shot from its first frame. The Mothman trailer, whose face
    # and line were visible at once, kept 64 % of viewers; Dead Frequency, title over the face, 50 % (2026-12-02)
    film_title_at: str = "after_line"
    # short films open cold: shot 1 is a character on camera saying a short, tense line (the Mothman trailer's
    # "It's an owl, for sure." kept 64 % of viewers past the first second; Row Thirteen's still wide shot 50 %)
    film_cold_open: bool = True
    # a film run's folder is renamed to its title once the script is written (the premise name said nothing about
    # which film it is, the user 2026-12-10): 20261209_the-cavemen-the-first-haircut (shorts.rename)
    film_rename_to_title: bool = True
    film_sub_font: str = "Libre Baskerville"  # period subtitles; narrator in italics
    # hook caption: the script's 3-5 word hook (film.json `hook`) big and colourful over the first second, the way
    # other Shorts open; viewers swipe in the first 1-2 s (More Tea?, The First Wheel: 96 % from the feed, which
    # shows no thumbnail) and the first frame is also the cover (the user, 2026-12-11)
    film_hook: bool = True
    film_hook_seconds: float = 2.0  # how long it stays (it ends before the title card)
    film_hook_font: str = "Luckiest Guy"  # assets/fonts/LuckiestGuy-Regular.ttf (Apache-2.0)
    film_hook_color: str = "#FFD400"  # bright yellow with a thick black outline
    film_hook_y: float = 0.14  # its centre, share of the height: above the heads (0.2 covered Ugg's, the haircut)
    film_sub_margin: int = 300
    film_line_lufs: float | None = -18.0  # every line (narrator, characters) at the same loudness; off = as made
    film_promo_pause: float = 1.0  # silence after 'This winter...' in the promo line (seconds)
    film_promo_y: float = 0.76  # promo title cards' centre, share of the height: the lower third, so the last
    # shot's picture stays visible (they covered the Mothman's red eyes in the middle, 2026-11-22)
    film_promo_echo: bool = False  # the trailer echo (the user disliked it) on the promo line ('...near you ... you')
    film_sting_dir: Path | None = Path("assets/sfx/bwong")  # hits on the first frame of scary shots (shot.sting)
    # the film formats that get stings: they are fear sounds, for trailers, legends and movies; a gag's fall or
    # punchline with a "bwong" felt wrong (the user, 2026-12-09: "for gags we dont need these scary sounds")
    film_sting_formats: str = "trailer,legend,movie,story,dialogue"
    # films: how hard the effects (stings, the shots' own thuds and screeches) duck under the voices; the music ducks
    # at 8:1. 1 = no ducking. Ducking them as hard as the music buried them under long narration (2026-11-22)
    film_fx_duck_ratio: float = 2.5
    # films: the shots' own sounds keep their natural loudness differences (one gain for all, so a stomp stays louder
    # than wind) instead of each levelled to the same loudness; FILM_CLIP_AUDIO_DB sets their average under the voice,
    # FILM_CLIP_AUDIO_MAX_DB caps the loudest relative to the voice
    film_clip_audio_natural: bool = True
    # films: the final loudness set with one fixed gain + a peak limiter (the single-pass loudnorm rode the volume
    # and flattened every stomp, scream and sting back to the average, 2026-11-22)
    film_static_loudness: bool = True
    film_clip_audio_max_db: float = -2.0
    film_tag_sound_dir: Path | None = Path("assets/sfx/tags")  # sounds a line's [name] tag plays, e.g.
    # "[statics-1] Ten... nine..." plays statics-1.mp3 from that word to the end of the shot (radio static under the
    # Dead Frequency countdown, 2026-11-23). Not in SFX_DIR: those are picked at random for fact-video cuts
    film_tag_sound_db: float = -14.0  # loudness of a tag sound's loudest moment (like FILM_STING_DB)
    film_sting_db: float = -12.0  # loudness of each hit's loudest moment (before the final loudness normalisation)
    film_sting_lead: float = 1.5  # at most this much of a hit's build-up plays before the shot starts
    film_sting_attack_db: float = 3.0  # a hit lands on its shot's cut by its attack (first moment within this many
    # dB of its loudest), not by its loudest moment: bwong-1 stays loud ~4 s, its peak is mid-way, so it started at
    # full volume 1.5 s before its shot (a "second scary sound" in the Mothman's shot 5, 2026-11-22). 0 = the peak
    film_text_retries: int = 2  # re-render a shot with burned-in subtitles this often (-1 = don't check)
    # look for burned-in text in each take: LTX prints lines as subtitles; MiniMax H3 never did in our tests, and the
    # check took GRAVITY's white tape measure for letters and threw away two good 25-minute takes (2026-12-09).
    # Off in styles/h3.env; the fade, cut and stillness checks stay
    film_text_check: bool = True
    # legends: render a scene's continuous take again (another seed) when a character speaks so early that the
    # narrator's piece of the take is shorter than its line (it would be slowed down to fit, 2026-11-24)
    film_take_retries: int = 2
    film_line_lead: float = 0.7  # a shot cut from a take starts this long before its character's first word: LTX
    # waits ~2 s before the first line of a take, and inside a take the cut stayed at the planned point when LTX
    # spoke late (3 s of silence before "Did you hear that?", Mothman movie, 2026-11-30). 0 = cut as planned
    film_deblink: bool = True  # a character who never blinks (look or action says so) has the blinks removed from
    # the clip: LTX blinks whatever the prompt says (Mr. Grant, THEY NEVER BLINK, 2026-11-23)
    film_face_model: str = "models/face_landmarker.task"  # MediaPipe face landmarks (downloaded on first use)
    film_min_motion: float = 0.9  # action shots that move less than this (frame change) are re-rendered
    film_damage: float = 1.0  # print damage overlay: white scratches, gray dust (0 = off, 2 = twice as much)
    # --- movies (`shorts movie`): 3-5 minute 16:9 films, any genre (the user, 2026-11-29). Same pipeline as the
    # shorts, with these sizes instead of the portrait ones above
    movie_minutes: float = 4.0  # default length when the premise doesn't say (the script's scenes then set it)
    movie_video_width: int = 1920  # final.mp4 (YouTube Full HD)
    movie_video_height: int = 1080
    movie_image_width: int = 1344  # klein keyframes (16:9-ish, multiples of 64)
    movie_image_height: int = 768
    # LTX: the same pixel count as the shorts' 576x1024, so takes render as fast and fit in 16 GB; 1280x720 to test
    movie_ltx_width: int = 1024
    movie_ltx_height: int = 576
    movie_crossfade: float = 3.0  # seconds of crossfade between the acts' music cues
    # voice type -> Kokoro preset used to make that character's voice sample (Chatterbox then clones it)
    film_voices: str = ("man_deep=am_onyx,man_young=am_puck,man_british=bm_george,woman=af_bella,"
                        "woman_british=bf_emma,child=af_sky,creature=am_fenrir")
    film_voice_sample: str = ("Good evening. I have travelled a very long way to bring you this message, and I "
                              "am afraid there is very little time left. Listen to me carefully.")

    # --- quality gates --------------------------------------------------------
    review_enabled: bool = True
    review_web_search: bool = True  # fact-check with web search when the LLM provider supports it
    review_min_score: int = 7
    review_max_rounds: int = 2
    review_on_low_score: str = "fail"  # fail (stop this run for human review) | continue
    review_fix_min_score: int = 6  # auto mode: from this score up, fix only the flagged scenes; below it, rewrite
    review_fix_mode: str = "auto"  # auto (fix only the scenes with wrong claims when the score is good enough, else
    # rewrite the whole script) | targeted (always fix only those scenes) | rewrite (always rewrite everything)
    review_search_queries: int = 6  # local research: max search queries per round
    review_search_results: int = 4  # results per query
    review_fetch_pages: int = 3  # also read the full text of this many top pages (0 = snippets only)
    search_cache_days: int = 30  # reuse search results this long (0 = off); search engines rate-limit
    search_cache_file: Path | None = Path("history/search_cache.json")
    ideas_fact_check: bool = False  # check each idea's central claim (web search + LLM) before scripting
    ideas_false_premise: str = "correct"  # correct (script from the corrected premise) | skip (never script it)
    storyboard_approval: bool = False  # stop before motion until approved on the storyboard page
    # the storyboard's YouTube title/description, checked by docs/YOUTUBE_RULES.md (2026-12-09): titles over this are
    # cut on phones; the note is an AI line the drafted description carries (empty: no line, no check). Empty since
    # 2026-12-18: the user marks uploads as AI content with YouTube's own flag instead
    youtube_title_max_chars: int = 50
    youtube_ai_note: str = ""
    # MiniMax H3 films may be shown outside its licence territory (US/EU/UK/KR) only marked as AI content and as
    # powered by MiniMax H3 (the user's exemption, 2026-12-11): H3 runs' drafts carry this line and are checked for it
    youtube_h3_note: str = "Video powered by MiniMax H3."
    # The office page (/office) asks ComfyUI and llama-swap what they are doing, every 5 s at most; off when the
    # box should not be polled (it only reads /queue, /system_stats and /running).
    office_box_probe: bool = True
    # `shorts office record` / `office video` (a FullHD video of the office, 2026-12-08): how often the recorder
    # polls the office, the browser that draws the frames (headless, over Marionette) and the video's frame rate.
    office_record_every: float = 3.0
    office_firefox: str = "firefox"
    office_video_fps: int = 30
    # The office video's room sounds (2026-12-09): typewriter, pencil, projector, scissors while a desk works, muffled
    # talk under every speech bubble, the voice booth's lines on fast-forward. Off: only the composer's score.
    office_video_sounds: bool = True
    image_candidates: int = 1  # images per scene in the first round (pick on the storyboard; QA keeps the best)
    image_qa_enabled: bool = True
    image_qa_min_score: int = 6
    image_qa_max_retries: int = 2

    # --- history (repeat check) ------------------------------------------------
    history_enabled: bool = True
    history_file: Path = Path("history/scripts.json")
    history_on_similar: str = "warn"  # warn (note it and continue) | fail (stop the run before/after the script)
    history_prompt_limit: int = 40  # max history entries per section shown to the ideas LLM

    # --- retention ------------------------------------------------------------
    sfx_dir: Path | None = Path("assets/sfx")  # whooshes/hits played on scene cuts
    sfx_volume: float = 0.35
    sfx_lead: float = 0.12  # SFX_ALIGN=start: start the sound this long before the cut
    sfx_align: str = "peak"  # peak (the effect's loudest moment lands on the cut) | start (start SFX_LEAD before it)
    sfx_level_db: float | None = -12.0  # loudness of each effect's loudest moment before SFX_VOLUME; off = as recorded

    # --- output format ------------------------------------------------------
    video_width: int = 1080
    video_height: int = 1920
    video_fps: int = 30
    image_width: int = 768
    image_height: int = 1344
    motion_width: int = 480
    motion_height: int = 832
    motion_fps: int = 16
    max_slowdown: float = 1.25  # clip shorter than scene: slow down up to this factor, then freeze

    # --- audio --------------------------------------------------------------
    scene_gap_ms: int = 120
    music_dir: Path | None = Path("assets/music")
    music_volume: float = 0.12  # fixed gain, used when MUSIC_LEVEL_DB=off or loudness can't be measured
    music_level_db: float | None = -16.0  # music loudness vs the voice (before ducking); 'off' = MUSIC_VOLUME

    # --- captions -----------------------------------------------------------
    captions_enabled: bool = True
    caption_font: str = "Montserrat ExtraBold"
    caption_fonts_dir: Path | None = Path("assets/fonts")
    caption_font_size: int = 92
    caption_color: str = "#FFFFFF"
    caption_highlight_color: str = "#FFE500"
    caption_outline_color: str = "#000000"
    caption_outline: int = 6
    caption_margin_bottom: int = 560
    caption_words_per_group: int = 3
    caption_uppercase: bool = True
    caption_bold: bool = False  # synthetic bold; leave off for fonts that are already heavy (all bundled ones)

    # --- ComfyUI (shared by comfy image / i2v providers) ---------------------
    comfy_url: str = "http://127.0.0.1:8188"
    comfy_timeout: int = 1800  # seconds per job
    comfy_poll_interval: float = 1.0
    # Shutting the AI box down from the laptop (`shorts box off`, the user asked 2026-12-12): the secret shared with
    # the shorts_power ComfyUI node (its token.txt on the box); empty = the command refuses. The delay leaves time
    # to cancel (`shorts box cancel`, or `shutdown /a` on the box).
    box_power_token: str = ""
    box_shutdown_delay: int = 60
    # Waking it (`shorts box on`): Wake-on-LAN works on the box (tested 2026-12-12); its MAC lives only in .env.
    # ComfyUI doesn't start on boot (a gaming PC, the user): start it by hand after waking
    box_mac: str = ""
    box_wol_broadcast: str = "255.255.255.255"

    # --- paths & behaviour --------------------------------------------------
    runs_dir: Path = Path("runs")
    ideas_dir: Path = Path("ideas")
    styles_dir: Path = Path("styles")
    prompts_dir: Path | None = None  # override built-in prompt templates
    ffmpeg_path: str | None = None
    ffprobe_path: str | None = None
    unload_between_stages: bool = True
    seed: int | None = None  # fixed base seed; random per run when unset
    auto_upload: bool = False

    extra: dict[str, Any] = Field(default_factory=dict, exclude=True)

    @field_validator("music_level_db", "sfx_level_db", "film_line_lufs", mode="before")
    @classmethod
    def _off_means_none(cls, v):
        return None if isinstance(v, str) and v.strip().lower() in ("off", "none", "fixed") else v

    def llm_for(self, stage: str) -> str:
        override = getattr(self, f"{stage}_llm_provider", None)
        return override or self.llm_provider


_EXPORTED: dict[str, str] = {}  # keys Env.load put into os.environ (not set by the user)


def list_styles(styles_dir: Path) -> list[str]:
    return sorted(p.stem for p in Path(styles_dir).glob("*.env"))


def load_style(styles_dir: Path, name: str) -> dict[str, str]:
    p = Path(styles_dir) / f"{name}.env"
    if not p.exists():
        known = ", ".join(list_styles(styles_dir)) or "none"
        raise ConfigError(f"style profile '{name}' not found: {p} (available: {known})")
    return {k: v for k, v in dotenv_values(p).items() if v is not None}


class Env:
    """A merged view of .env + process environment."""

    def __init__(self, values: dict[str, str], source: Path | None = None):
        self.values = {k: v for k, v in values.items() if v is not None and v != ""}
        self.source = source
        self._app: AppSettings | None = None

    # -- loading -------------------------------------------------------------
    @classmethod
    def load(cls, env_file: str | Path | None = None, style: str | None = None) -> "Env":
        """Load .env (or `env_file`), then the style profile named by `style` / STYLE_PROFILE on top of it."""
        path = Path(env_file) if env_file else Path(os.environ.get("SHORTS_ENV_FILE", ".env"))
        file_values: dict[str, str] = {}
        if path.exists():
            file_values = {k: v for k, v in dotenv_values(path).items() if v is not None}
        elif env_file:
            raise ConfigError(f"env file not found: {path}")
        # Real environment only: ignore values a previous load exported itself (else a reload with another
        # style profile would see the old profile's values as if they came from the shell).
        process = {k: v for k, v in os.environ.items() if _EXPORTED.get(k) != v}
        name = style or process.get("STYLE_PROFILE") or file_values.get("STYLE_PROFILE")
        profile: dict[str, str] = {}
        if name:
            styles_dir = Path(process.get("STYLES_DIR") or file_values.get("STYLES_DIR") or "styles")
            profile = load_style(styles_dir, name)
            profile["STYLE_PROFILE"] = name
        merged = {**file_values, **profile, **process}
        if style:
            merged["STYLE_PROFILE"] = style
        # Export to the process so SDKs that read env vars directly
        # (ANTHROPIC_API_KEY, HF_TOKEN, ...) see values from the files too.
        for k, v in {**file_values, **profile}.items():
            if k not in process:
                os.environ[k] = v
                _EXPORTED[k] = v
        return cls(merged, path if path.exists() else None)

    # -- access --------------------------------------------------------------
    @property
    def app(self) -> AppSettings:
        if self._app is None:
            fields = AppSettings.model_fields
            data = {k.lower(): v for k, v in self.values.items() if k.lower() in fields}
            try:
                self._app = AppSettings.model_validate(data)
            except ValidationError as e:
                raise ConfigError(f"invalid global settings:\n{e}") from e
        return self._app

    def section(self, prefix: str) -> dict[str, str]:
        """All keys starting with `prefix`, prefix stripped and lower-cased."""
        prefix = prefix.upper()
        return {k[len(prefix):].lower(): v for k, v in self.values.items() if k.upper().startswith(prefix)}

    def get(self, key: str, default: str | None = None) -> str | None:
        return self.values.get(key, default)
