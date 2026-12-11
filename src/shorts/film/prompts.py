"""Films: picture and video prompts: keyframes (shot_prompt), motion, talking, scene and take prompts."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from shorts.context import Context
from shorts.media.speech import plain
from shorts.models import FilmScript, FilmShot
from shorts.run import Run

from shorts.film.core import (
    _is_creature, load, log, look_prompt, negative, one_take, setting_of, sizes, take_groups, to_script,
)
from shorts.film.cast import portrait, prop_words


_OPEN_MOUTH = re.compile(r",?\s*(?:with (?:the |her |his )?)?mouth (?:wide )?open(?:ed)?(?: wide)?(?: in an? \w+)?"
                         r"|,?\s*(?:mid-)?scream(?:ing|s)?\b", re.IGNORECASE)


def shot_prompt(film: FilmScript, index: int) -> tuple[str, list[str]]:
    """The keyframe prompt with character ids replaced by 'the ... from image N', and the reference ids in order."""
    s = film.shots[index]
    refs = list(s.characters) + list(s.props)
    names = {c.id: c for c in film.cast}
    text = s.image_prompt
    for cid, c in names.items():
        pat = re.compile(rf"\b{re.escape(cid)}\b", re.IGNORECASE)
        if cid in refs:
            text = pat.sub(f"the character from image {refs.index(cid) + 1}", text)
        else:
            text = pat.sub(c.name, text)
    for p in film.props:
        pat = re.compile(rf"\b(?:the )?{re.escape(p.id)}\b", re.IGNORECASE)
        text = pat.sub(f"the {p.name} from image {refs.index(p.id) + 1}" if p.id in refs else f"the {p.name}", text)
    keep = (" Keep each character's face, hair, body and clothes exactly as in their reference image."
            if s.characters else "")
    keep += "".join(f" Keep the {p.name} exactly as in its reference image: the same model, shape, colors and "
                    "details." for p in film.props if p.id in s.props)
    if s.kind == "dialogue":  # LTX falls back to the first frame's face after the line: never a frozen scream
        text = _OPEN_MOUTH.sub("", text)
        closed = "Every mouth is closed" if len(refs) > 1 else "The mouth is closed"
        text = f"{text.rstrip(' ,.')}. {closed}, a moment before speaking"
    setting = setting_of(film, index)
    where = f" Setting: {setting}." if setting else ""
    return f"{text.rstrip('. ')}.{where}{keep} {look_prompt(film)}.", refs


def render_shot(ctx: Context, run: Run, film: FilmScript, i: int, out: Path, seed: int) -> Path:
    """The first frame of shot i, built from the portraits of the characters in it."""
    prompt, refs = shot_prompt(film, i)
    log.info("[%s] shot %d/%d (%s)", run.id, i + 1, len(film.shots), ", ".join(refs) or "no characters")
    gen = ctx.provider("image", ctx.app.film_image_provider)
    z = sizes(ctx.app, film)
    return gen.generate(prompt=prompt, negative=negative(film), width=z["image_width"], height=z["image_height"],
                        seed=seed, out_path=out, refs=tuple(portrait(run, r) for r in refs))


_TAG = re.compile(r"\[\s*([a-z][a-z0-9_-]*)\s*\]", re.IGNORECASE)


def speaker_parts(film: FilmScript, text: str) -> list[tuple[str | None, str]]:
    """A line typed with speaker tags, split at them: "We have to send help! [narrator] But they needed help..."
    -> [(None, "We have to send help!"), ("narrator", "But they needed help...")]. A tag is "narrator" or a cast id;
    None = the shot's speaker stays. Other [tags] (pauses, sounds) stay in the text."""
    ids = {"narrator": "narrator", **{c.id.lower(): c.id for c in film.cast}}
    parts: list[tuple[str | None, str]] = []
    who, pos = None, 0
    for m in _TAG.finditer(text):
        if m.group(1).lower() in ids:
            parts.append((who, text[pos:m.start()]))
            who, pos = ids[m.group(1).lower()], m.end()
    parts.append((who, text[pos:]))
    return [(w, " ".join(t.split())) for w, t in parts if plain(t).strip()]


def set_speaker(shot: FilmShot, speaker: str) -> None:
    """Who says the shot's line: on screen = LTX speaks it (dialogue), else a voice-over."""
    shot.speaker = speaker
    if speaker in shot.characters:
        shot.kind = "dialogue"
    elif shot.kind == "dialogue":
        shot.kind = "action"


def set_shot_prompt(run: Run, i: int, prompt: str) -> None:
    """Storyboard edit of a shot's first-frame prompt (kept in film.json and script.json)."""
    film = load(run)
    film.shots[i].image_prompt = prompt
    run.write_json("film.json", film)
    run.write_json("script.json", to_script(film))


def make_shots(ctx: Context, run: Run, only: set[int] | None = None) -> None:
    film = load(run)
    run.sub("images").mkdir(parents=True, exist_ok=True)
    firsts = {g[0]: g for g in take_groups(film)} if one_take(film) else {}
    later = {i: g[0] for g in firsts.values() for i in g[1:]}
    for i in range(len(film.shots)):
        out = run.scene_file("images", i, "png")
        if out.exists() and not (only and i in only):
            continue
        if i in later:  # a continuous take starts from its scene's first keyframe; this shot's picture is the
            # take's frame where it starts, made with the take (until then: the scene's keyframe)
            first = run.scene_file("images", later[i], "png")
            if first.exists():
                shutil.copyfile(first, out)
            continue
        render_shot(ctx, run, film, i, out, run.manifest.seed + i)
    ctx.provider("image", ctx.app.film_image_provider).unload()


# ------------------------------------------------------------ motion
def default_motion(film: FilmScript, index: int) -> str:
    """Storyboard motion choice for a shot that has none: every film shot gets real motion (LTX); parallax and
    Ken Burns are only fallbacks (they read as a moving still, not as film)."""
    return "ai"


_TEXT_WORDS = re.compile(r"\b(text|title|titles|caption|captions|subtitle|letters|words|lettering|credits|logo)\b",
                         re.IGNORECASE)


_FADE = re.compile(r"\b(?:(?:a |the )?slow(?:ly)? )?(?:fade|fades|fading|dissolve|dissolves)\s+(?:out|to (?:black|darkness|white))"
                   r"(?:\s+as\b)?", re.IGNORECASE)
_FADES_AWAY = re.compile(r"\b(?:fades|fading|fade) (?:out|away)\b", re.IGNORECASE)


_AMBIENT = [  # things in the frame that should keep moving (LTX animates only what the prompt names; the rest freezes)
    (r"\bsmok\w*", "the smoke billows and drifts"),
    (r"\b(?:fire|flames?|burning|blaz\w*)\b", "the flames flicker"),
    (r"\bdust\w*", "dust blows through the air"),
    (r"\b(?:steam|mist|fog)\b", "the mist drifts"),
    (r"\bclouds?\b", "clouds move across the sky"),
    (r"\b(?:flag|banner|curtains?|laundry)\b", "the cloth flaps in the wind"),
    (r"\b(?:trees?(?! trunk)|palms?|grass|bushes)\b", "the leaves sway in the wind"),
    (r"\b(?:sea|ocean|waves|river(?! town)|lake)\b", "the water ripples"),  # "river town": no water in view
    (r"\b(?:crowd|townspeople|people)\b", "the people in the background move"),
]


def ambient_motion(film: FilmScript, index: int) -> str:
    """'Behind: the smoke billows and drifts, the flames flicker.' for what the keyframe shows, or ''."""
    s = film.shots[index]
    text = f"{s.image_prompt} {setting_of(film, index)}"
    text = re.sub(r"\b(?:no|without) \w+(?:,? (?:or|nor|no) \w+)*", "", text, flags=re.IGNORECASE)  # "no fire, no smoke"
    found = [phrase for pat, phrase in _AMBIENT if re.search(pat, text, re.IGNORECASE)]
    return f" In the background {', '.join(found)}." if found else ""


def motion_prompt(film: FilmScript, index: int) -> str:
    """The video prompt: the shot's action and sound. Character names are left out (LTX writes them on screen),
    and an action about text (titles fading in) becomes subtle movement: our captions add the text."""
    s = film.shots[index]
    action = s.action.strip()
    if s.kind == "dialogue":  # lip sync: the face must stay visible and talking; other actions hide the mouth
        return ("The person faces the camera with the head up and speaks the line, lips clearly moving in sync, "
                "natural small gestures and expressions, the camera holds steady. "
                f"Sound: {s.sound.rstrip('. ')}.")
    # LTX obeys a fade literally: black, then the next shot
    action = _FADE.sub("", _FADES_AWAY.sub("recedes into the distance", action)).strip(" ,.")
    action = action or "Subtle natural movement, a slow camera push-in"
    if _TEXT_WORDS.search(action):
        action = "The scene holds; subtle natural movement, a slow camera push-in"
    for c in film.cast:  # ids written in capitals (ALIEN, HERO) -> plain nouns (names get drawn as on-screen text)
        action = re.sub(rf"\b(?:[Tt]he )?{re.escape(c.id.upper())}\b", _noun(c), action)
    action = prop_words(film, action)
    action = action[:1].upper() + action[1:]
    calm = " Subtle, natural movement only: breathing, blinking, small gestures, a slow camera move." \
        if s.kind == "quiet" else ""
    return f"{action.rstrip('. ')}.{calm}{ambient_motion(film, index)} Sound: {s.sound.rstrip('. ')}."


VOICE_DESC = {
    "man_deep": "in a deep, calm voice", "man_young": "in a young man's voice", "man_british": "in a crisp voice",
    "woman": "in a clear woman's voice", "woman_british": "in a crisp woman's voice", "child": "in a child's voice",
    "creature": "in a slow, strange, rasping voice",
}


def _voice(film: FilmScript, cid: str, refs: tuple[str, ...] | list[str] = ()) -> str:
    """How a speaker's voice is described: their reference recording as H3 tags it (<Audio 1> = the first in refs,
    the speakers that have a film voice), else the cast voice's words."""
    if cid in refs:
        return f"in the voice of <Audio {list(refs).index(cid) + 1}>"
    return VOICE_DESC.get(next((c.voice for c in film.cast if c.id == cid), ""), "")


def _who(film: FilmScript, cid: str, shot=None) -> str:
    """'the man' / 'the woman' / ...; in a shot with two people of the same kind, 'the man on the left' / 'on the
    right' by their order in the shot's characters (left to right), so LTX can tell the speaker from the listener
    (the lake's sheriff and fisherman, 2026-11-23)."""
    noun = _base_who(film, cid)
    if shot is not None and cid in shot.characters:
        same = [c for c in shot.characters if _base_who(film, c) == noun]
        if len(same) > 1:
            c = next((m for m in film.cast if m.id == cid), None)
            if c is not None and c.who.strip() and all(_has_who(film, o) for o in same):
                return c.who.strip()  # their look tells them apart better than left and right
            return f"{noun} on the {'left' if same.index(cid) == 0 else 'right'}"
    return noun


def _has_who(film: FilmScript, cid: str) -> bool:
    return any(m.id == cid and m.who.strip() for m in film.cast)


def _base_who(film: FilmScript, cid: str) -> str:
    c = next((m for m in film.cast if m.id == cid), None)
    if c is None:
        return "the person"
    if c.voice.startswith("woman"):
        return "the woman"
    if c.voice == "child":
        return "the child"
    if c.voice == "creature":
        return "the creature"
    return "the man"


def _noun(c) -> str:
    """How the video prompt calls a cast member: creatures and aliens by what they are ('the ant', 'the alien'),
    people as 'the man' / 'the woman' (a creature called 'the person' became a man in the shot)."""
    if "alien" in c.id.lower():
        return "the alien"
    if c.voice == "creature" or c.voice_effect in ("alien", "robot"):
        return "the " + c.id.lower().replace("_", " ")
    return {"woman": "the woman", "woman_british": "the woman", "child": "the child"}.get(c.voice, "the man")


def talk_prompt(film: FilmScript, index: int, refs: tuple[str, ...] | list[str] = ()) -> str:
    """Dialogue shots: LTX acts and speaks the line itself (natural face and body), from the first frame.
    The voice is converted to the character's cast voice afterwards, keeping the timing."""
    s = film.shots[index]
    scene = _OPEN_MOUTH.sub("", s.image_prompt)  # the line opens the mouth; a held scream comes back after it
    setting = setting_of(film, index)
    if setting:
        scene = f"{scene.rstrip('. ')}. {setting}"
    for c in film.cast:
        scene = re.sub(rf"\b(?:the )?{re.escape(c.id.upper())}\b", _who(film, c.id, s), scene)
    scene = prop_words(film, scene)
    speaker = _who(film, s.speaker, s)
    voice = _voice(film, s.speaker, refs)
    line = plain(s.line).replace('"', "'")
    from shorts.media.speech import TONES, pieces

    parts = pieces(s.line, sentence_pause=0.0, ellipsis_pause=0.0)  # only a [pause] mark leaves a gap
    if any(x.tone in TONES or x.pause for x in parts):  # marks become acting directions, sentence by sentence
        said, cur, gap = [], None, 0.0
        for x in parts:
            tone = TONES.get(x.tone, "")
            text = x.text.replace('"', "'")
            if said and (gap or (tone and tone != cur)):
                beat = f", after a {'long ' if gap >= 1.2 else ''}silent pause with the mouth closed," if gap else ""
                said.append(f'then{beat} {tone or "says"}: "{text}"')
            elif said:
                said[-1] = said[-1][:-1] + f' {text}"'
            else:
                said.append((f"{tone}: " if tone else ": ") + f'"{text}"')
            cur, gap = tone or cur, x.pause
        delivery = " ".join(said)
        voice = voice.replace(", calm", "").replace("crisp", "clear")  # the base voice, not a mood fighting the mark
    else:
        delivery = f': "{line}"'
    after = _FADE.sub("", _FADES_AWAY.sub("recedes into the distance", s.action)).strip(" ,.")
    for c in film.cast:
        after = re.sub(rf"\b(?:[Tt]he )?{re.escape(c.id.upper())}(?:'s)?\b",
                       lambda m: _who(film, c.id, s) + ("'s" if m.group(0).endswith("'s") else ""), after)
    after = prop_words(film, after)
    # without something to do after the line, LTX snaps back to the first frame's expression and holds it
    then = (f" Right after the line: {after[0].lower() + after[1:]}, the face keeps reacting." if after else
            " After the line the face keeps reacting naturally.")
    others = dict.fromkeys(w for c in s.characters if c != s.speaker and (w := _who(film, c, s)) != speaker)
    # two people in the frame: LTX lets either one speak unless told who stays silent
    quiet = "".join(f" {w[0].upper() + w[1:]} only listens, mouth closed, looking at {speaker}, reacting silently."
                    for w in others)
    looks = f"looks at {next(iter(others))}" if others else "looks ahead with the head up"
    acting = "Natural facial expressions and small gestures while speaking, lips moving with the words."
    if _STILL.search(s.action):  # an inhuman stillness (the lake's swimmer, 2026-11-23): the usual gestures and
        # "the face keeps reacting" would undo it
        acting = ("Only the lips move with the words; the head, face and body stay unnaturally still, no "
                  "gestures, no breathing, no blinking, while everything around keeps moving.")
        then = f" Right after the line: {after[0].lower() + after[1:]}." if after else " After the line no one moves."
    look = next((c.look for c in film.cast if c.id == s.speaker), "")
    if _NO_BLINK.search(s.action) or _NO_BLINK.search(look):  # Mr. Grant blinked all through his line
        # (2026-11-23): "natural facial expressions" invites blinking, so the eyes get their own direction
        acting = acting.replace("Natural facial expressions", "A fixed expression").replace(
            ", no blinking", "") + (" The eyes stay wide open and staring the whole time, the eyelids never "
                                    "close, not a single blink from the first frame to the last.")
        then = then.replace(", the face keeps reacting.", ", the eyes stay wide open and staring.").replace(
            "the face keeps reacting naturally.", "the eyes stay wide open and staring.")
    text = (f"{scene.rstrip('. ')}. {speaker[0].upper() + speaker[1:]} {looks} and says "
            f"{voice}{', ' if delivery[0] != ':' else ''}{delivery} {acting}{quiet}{then} The camera holds steady."
            f"{ambient_motion(film, index)} Sound: {s.sound.rstrip('. ')}.")
    return re.sub(r"\b(on the (?:left|right))(?: on the (?:left|right))+", r"\1", text)  # 'SHERIFF on the left'


_NO_BLINK = re.compile(r"\b(never (?:once )?blinks?|unblinking|without (?:a )?blink\w*|(?:does not|doesn't) blink|"
                       r"no blinking)\b", re.IGNORECASE)
_STILL = re.compile(r"\b(motionless|like a statue|unnaturally still|stock[- ]still|barely breath\w*|not breathing)\b",
                    re.IGNORECASE)


def _plain(film: FilmScript, text: str) -> str:
    for c in film.cast:
        text = re.sub(rf"\b(?:the )?{re.escape(c.id.upper())}\b", _who(film, c.id), text)
    return prop_words(film, text).strip().rstrip(".")


def scene_prompt(film: FilmScript, shots: list[int], refs: tuple[str, ...] | list[str] = ()) -> str:
    """LTX-2.5 multishot: the whole scene as ONE chronological paragraph with named hard cuts; each cut re-states
    the framing; spoken lines are quoted; narrator lines are not (the narration is added later)."""
    first = shots[0]
    parts = [f"Use the provided start image as the first frame. {setting_of(film, first)}."]
    for k, i in enumerate(shots):
        s = film.shots[i]
        frame = _plain(film, s.image_prompt)
        body = _plain(film, s.action) if s.kind != "dialogue" else ""
        if s.kind == "dialogue":
            who = _who(film, s.speaker)
            voice = _voice(film, s.speaker, refs)
            other = next((_who(film, c, s) for c in s.characters if c != s.speaker), "")
            face = (f"turns to {other}, looks at {other} and says {voice}" if other else
                    f"faces the camera with the head up and says {voice}")  # people talking face each other
            body = (f"{who[0].upper() + who[1:]} {face}: "
                    f"\"{plain(s.line).replace(chr(34), chr(39))}\", lips moving with the words")
        sound = f" Sound: {s.sound.rstrip('. ')}."
        if k == 0:
            parts.append(f"{frame}. {body}.{sound}" if body else f"{frame}.{sound}")
        else:
            parts.append(f"A hard cut transitions to {frame[0].lower() + frame[1:]}. {body}.{sound}" if body
                         else f"A hard cut transitions to {frame[0].lower() + frame[1:]}.{sound}")
    parts.append("The same people, place and lighting continue across every cut. No one else speaks. "
                 "No black frames.")
    return " ".join(p.replace("..", ".") for p in parts)


def _beat(film: FilmScript, i: int, refs: tuple[str, ...] | list[str] = ()) -> str:
    """One shot of a continuous take as a beat: its action, or the character saying the line (quoted) and then
    the action."""
    s = film.shots[i]
    action = _FADE.sub("", _FADES_AWAY.sub("recedes into the distance", s.action)).strip(" ,.")
    for c in film.cast:
        action = re.sub(rf"\b(?:[Tt]he )?{re.escape(c.id.upper())}(?:'s)?\b",
                        lambda m, c=c: _who(film, c.id, s) + ("'s" if m.group(0).endswith("'s") else ""), action)
    action = prop_words(film, action)
    if s.kind != "dialogue":
        return action
    who = _who(film, s.speaker, s)
    voice = _voice(film, s.speaker, refs)
    others = [w for c in s.characters if c != s.speaker and (w := _who(film, c, s)) != who]
    # people talking look at each other, not into the lens: LTX turned Tommy to the camera for his line though
    # the keyframe had him looking up at his mother (The January Truck, 2026-12-03)
    quiet = "".join(f" {w[0].upper() + w[1:]} only listens, mouth closed, looking at {who}." for w in others)
    # said positively, without "camera": naming the camera (even "not at the camera") draws the eyes to it, as
    # "subtitles" draws text; LTX follows what a prompt names, not its negations (the user's find, 2026-12-03)
    them = "them" if len(others) > 1 else others[0] if others else ""
    to = f" to {others[0]}, turned toward {them}, eyes on {them}'s face" if others else ""
    from shorts.media.speech import TONES, pieces

    tone = next((TONES[x.tone] for x in pieces(s.line, 0.0, 0.0) if x.tone in TONES), "")
    said = f'{who[0].upper() + who[1:]} says {voice}{to}{", " + tone if tone else ""}: ' \
           f'"{plain(s.line).replace(chr(34), chr(39))}", lips moving with the words.{quiet}'
    return f"{said} Then {action[0].lower() + action[1:]}" if action else said


_LEAVES = re.compile(r"\bout of (the )?frame\b|\bleaves the frame\b|\bexits? the frame\b", re.I)


def take_prompt(film: FilmScript, shots: list[int], plan: list[float] | None = None,
                refs: tuple[str, ...] | list[str] = ()) -> str:
    """A scene as ONE continuous LTX take: the start image, the setting, then the shots' beats in order. Timed
    beats kept two characters in sync in the long-take test (Walter speaks, then the mannequins turn behind him,
    2026-11-24). `plan`: seconds per shot; the beats then get times, so a character doesn't speak over the
    narrator's part (Jane spoke at 2.4 s of a take that opened with 6 s of narration, 2026-11-24)."""
    first = shots[0]
    setting = setting_of(film, first)
    setting = setting[:1].upper() + setting[1:]
    # an empty scene must not mention people at all: "the people in the picture stay..." and even "nobody comes"
    # made LTX walk men into Row Thirteen's empty morning lot (2026-11-25)
    # the count, said positively: Going Down's lobby got a woman in a grey suit walking in after Cole (2026-11-28)
    who = {c for i in shots for c in film.shots[i].characters}
    # a monster is not one of the "people": Big Fella's sheriff and ant were "these two people" (2026-12-04)
    cast = {c.id: c for c in film.cast}
    beasts = sorted(_who(film, c) for c in who if c in cast and _is_creature(cast[c]))
    n = len(who) - len(beasts)
    count = {0: "", 1: "this one person", 2: "these two people", 3: "these three people"}.get(n, f"these {n} people")
    count = " and ".join(x for x in (count, *dict.fromkeys(beasts)) if x)
    # a beat that sends someone out ("runs out of the frame") must not fight "stay in the frame": Ugg's exit in
    # the reworked First Wheel gag (2026-12-04)
    leaves = any(_LEAVES.search(film.shots[i].action or "") for i in shots)
    stay = ("the people stay in the frame unless a beat below sends one out" if leaves else
            "the people in the picture stay in the frame until the end")
    people = (f" {stay}, each one keeps doing something "
              f"(breathing, looking around, small gestures) when their part is done. The whole shot shows only "
              f"{count}." if who else
              " the place stays as empty as in the first frame, only the things named below move.")
    parts = [f"Use the provided start image as the first frame.{' ' + setting + '.' if setting else ''} One "
             f"continuous shot with no cuts;{people}"]
    # LTX walks a person out of the frame once their beat is over (Walter left before the mannequins turned
    # behind him, 2 of 3 takes, 2026-11-24)
    at = 0.0
    for k, i in enumerate(shots):
        beat = _beat(film, i, refs).rstrip(". ")
        end = at + (plan[k] if plan else 0.0)
        if beat:
            beat = beat[0].upper() + beat[1:]
            if not plan:
                parts.append(f"{'At first' if k == 0 else 'Then'}: {beat}.")
            elif film.shots[i].kind == "dialogue":
                parts.append(f"At {at:.0f} seconds: {beat}.")
            elif film.format == "quick":  # grunts and gasps are the gag's sound
                parts.append(f"From {at:.0f} to {end:.0f} seconds: {beat}.")
            else:
                parts.append(f"From {at:.0f} to {end:.0f} seconds, nobody speaks: {beat}.")
        at = end
    sounds = list(dict.fromkeys(film.shots[i].sound.strip().rstrip(".") for i in shots if film.shots[i].sound.strip()))
    if sounds:
        parts.append(f"Sound: {', '.join(sounds)}.")
    spoken = any(film.shots[i].kind == "dialogue" for i in shots)
    if film.format == "quick":  # no words beyond the quoted ones, but the effort and surprise are heard; "laugh"
        # made everyone laugh, the loser too (Rock Beats Paper, 2026-12-04): a laugh belongs in a beat's action
        parts.append(("The quoted words are the only words; " if spoken else "Nobody says any words; ") +
                     "the people grunt and gasp with the effort of what they do.")
    else:
        parts.append("Only the quoted words are spoken; no one else speaks." if spoken else
                     "No speech, no dialogue, no voices.")
    return " ".join(p.replace("..", ".") for p in parts)
