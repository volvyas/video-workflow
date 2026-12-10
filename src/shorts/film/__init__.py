"""`shorts film`: short photorealistic 1950s-60s style sci-fi films (trailer, narrated story or dialogue).

A film run is a normal run (`kind: film`) that reuses voice, align, music, storyboard and assembly. What differs:
- script: the LLM writes film.json (format, look, cast, shots); script.json is derived from it for the rest of
  the pipeline (one scene per shot, the shot's line as its narration);
- review: skipped (fiction, nothing to fact-check);
- cast: a photorealistic portrait per character (IMAGE_PROVIDER, e.g. Z-Image) and a voice sample per character
  (a Kokoro preset, cloned per line by the Chatterbox TTS);
- voice: each line in its speaker's voice (narrator = the default TTS voice), plus a voice effect
  (alien, robot, radio);
- images: each shot's first frame built from the portraits of the characters in it (FILM_IMAGE_PROVIDER=klein),
  so faces and clothes stay the same across shots;
- motion: dialogue shots lip-sync to the line, action shots get LTX motion with generated sound, quiet shots
  use parallax;
- assemble: the action shots' sound under the voices, no whooshes, and the era grade (B&W or Technicolor,
  grain, gate weave).


The code lives in submodules (split 2026-12-04, outside feedback): `core`, `checks`, `script`, `cast`, `prompts`, `takes`, `effects`. Everything is re-exported here, so `film.<name>` keeps working; patch a function in its own submodule
(e.g. `shorts.film.takes.generate_motion`) to change what the other submodules call."""

# names film.py imported, used by callers as film.<name>
from shorts.media import ffmpeg  # noqa: F401
from shorts.media.speech import MARK, plain  # noqa: F401
from shorts.models import FilmScript, FilmShot  # noqa: F401
from shorts.film.core import (  # noqa: F401
    CREATURE_PORTRAIT,
    FORMATS,
    LEGEND_SCENES,
    LEGEND_SCENE_WORDS,
    LEGEND_WORDS,
    LOOKS,
    LOOK_PROMPT,
    MIN_CHARACTER_LINES,
    NEGATIVE,
    PORTRAIT,
    PRACTICAL,
    PROP_PICTURE,
    QUICK_SECONDS,
    QUICK_WORDS,
    RETRIES,
    SHOT_SECONDS,
    SPOKEN,
    TAKE_SECONDS,
    VOICE_EFFECTS,
    WORDS_PER_SECOND,
    _PROMO,
    _WHEN,
    _is_creature,
    _studio,
    _words,
    add_promo,
    app_for,
    is_film,
    is_movie,
    is_promo,
    landscape,
    line_seconds,
    load,
    log,
    look_prompt,
    negative,
    one_take,
    promo_line,
    request,
    scene_groups,
    setting_of,
    shot_need,
    silent,
    sizes,
    styled_motion,
    take_groups,
    to_script,
    word_range,
    words_text,
)
from shorts.film.checks import (  # noqa: F401
    EXAMPLE_LINES,
    _BEAM,
    _LENS_GAZE,
    _PEOPLE,
    _TEXTY,
    _clean,
    _line_words,
    outline_problems,
    problems,
    prompt_problems,
)
from shorts.film.script import (  # noqa: F401
    COLD_OPEN,
    MOVIE_DRAFT,
    NARRATOR_RULES,
    _best_json,
    _outline_film,
    create,
    create_from,
    narrator_rules,
    write_movie,
    write_script,
)
from shorts.film.cast import (  # noqa: F401
    _kokoro_sample,
    _voice_map,
    apply_voice_effect,
    MAX_VOICE_REFS,
    cast_dir,
    film_voice,
    make_cast,
    make_film_voice,
    make_portrait,
    make_prop,
    portrait,
    promo_voice,
    prop_words,
    voice_for,
    voice_refs,
    voice_sample,
)
from shorts.film.prompts import (  # noqa: F401
    VOICE_DESC,
    _AMBIENT,
    _FADE,
    _FADES_AWAY,
    _NO_BLINK,
    _OPEN_MOUTH,
    _STILL,
    _TAG,
    _TEXT_WORDS,
    _base_who,
    _beat,
    _noun,
    _plain,
    _who,
    ambient_motion,
    default_motion,
    make_shots,
    motion_prompt,
    render_shot,
    scene_prompt,
    set_shot_prompt,
    set_speaker,
    shot_prompt,
    speaker_parts,
    take_prompt,
    talk_prompt,
)
from shorts.film.takes import (  # noqa: F401
    RETAKE_SEED_STEP,
    _animate_clean,
    _continue_from,
    _cut_plan,
    _keep_old_keyframe,
    _line_spans,
    _render_scene,
    _render_take,
    _split_take,
    _take_need,
    deblink,
    end_cut,
    find_cuts,
    generate_motion,
    hard_cut,
    recut_takes,
    refresh_take_lines,
    retake_scene,
    speech_from_clip,
    split_clip,
    take_cuts,
    take_file,
    take_slot,
    take_start,
    unblinking,
)
from shorts.film.effects import (  # noqa: F401
    clip_sounds,
    damage_overlay,
    grade_filter,
    stings,
    summary_lines,
    tag_sounds,
)
