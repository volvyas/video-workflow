"""Delivery marks in a spoken line: pauses and emotion for the voice, invisible everywhere else.

    No one believed it... [pause 1.2] [loud] Fools! You need to be prepared.

- each sentence is spoken on its own, then joined with a pause: `sentence_pause` after . ! ?, `ellipsis_pause`
  after ... or …, or exactly what a [pause N] right after it says ([pause] alone = 0.8 s);
- [loud], [soft], [slow], [joy], [fear], [sad] or [emotion N] change only the next sentence: louder and more
  intense, calmer and quieter, slower, joyful (livelier, pitch slightly up), frightened (quieter, a trembling voice),
  grieving (quiet and slow; in a character's line LTX is told: broken voice, holding back tears, no smile), or the
  TTS's emotion intensity set to N (Chatterbox "exaggeration": 0.25 flat, 0.5 normal, 1.0+ dramatic).
  With FILM_EMOTION_EDIT=editx, [joy] and [fear] in recorded lines are an edit of the plain recording instead
  (EDITS: a chuckle before the sentence, a whisper).
- in characters' lines (LTX speaks them) the marks become acting directions in the video prompt (TONES).
- any other [name] is a sound tag (films): the sound file `name` from FILM_TAG_SOUND_DIR starts playing at the word
  right after it (`sound_tags()`), e.g. "[statics-1] Ten... nine... eight...". Nobody speaks it. A number after the
  name scales its volume: [statics-1 0.5] half as loud, [statics-1 2] twice as loud.

`plain()` strips the marks for captions, alignment and video prompts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MARK = re.compile(r"\[\s*(pause|loud|soft|slow|emotion|joy|fear|sad)(?:\s+(\d+(?:\.\d+)?))?\s*\]", re.IGNORECASE)
SOUND = re.compile(r"\[\s*(?!(?:pause|loud|soft|slow|emotion|joy|fear|sad)\b)([a-z][a-z0-9_-]*)(?:\s+(\d+(?:\.\d+)?))?\s*\]",
                   re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?…])[\"')\]]*\s+")
DEFAULT_PAUSE = 0.8

# style mark -> (gain dB, TTS settings, audio filter after the TTS); Chatterbox speeds up as exaggeration rises, a
# lower cfg_weight evens it out. The TTS has no emotions of its own: joy and fear are approximated with effects
STYLES = {
    "loud": (4.0, {"exaggeration": 0.85, "cfg_weight": 0.3}, ""),
    "soft": (-4.0, {"exaggeration": 0.3}, ""),
    "slow": (0.0, {"cfg_weight": 0.25}, ""),
    "joy": (2.0, {"exaggeration": 0.7, "cfg_weight": 0.4}, "rubberband=pitch=1.04"),  # brighter, a smiling voice
    "fear": (-3.0, {"exaggeration": 0.45, "cfg_weight": 0.4}, "vibrato=f=6.5:d=0.18"),  # quieter, the voice trembles
    "sad": (-3.0, {"exaggeration": 0.35, "cfg_weight": 0.3}, ""),  # quiet and slow, no effect (effects sounded fake)
}
# FILM_EMOTION_EDIT=editx: these marks are done by editing the plain recording with Step Audio EditX instead of the
# STYLES settings and effects: (edit_type, option, text template). The user's picks, 2026-12-03
# A 4th value is the number of edit passes: one whisper pass left "January" voiced; three whisper every word and
# whisper still hears them all (The January Truck, 2026-12-03)
EDITS = {
    "joy": ("paralinguistic", "none", "<chuckle> {text}", 1),  # speaking through laughter: a chuckle, then the words
    "fear": ("style", "whisper", "{text}", 3),
}
# a mark carries on after a "..." pause ("[fear] And every January... the truck comes back." is one whispered phrase,
# The January Truck 2026-12-03); for these edits the continuation is recorded and edited together with the sentence
# before it (EditX whispered short pieces only in part), for the others it stays plain (one chuckle is enough)
EDIT_CARRIES = {"fear"}
# how LTX is asked to act a character's line with that mark (it speaks those lines itself)
TONES = {
    "loud": "loudly, almost shouting",
    "soft": "softly, almost whispering",
    "slow": "slowly, weighing every word",
    "joy": "joyfully, with a bright, smiling voice",
    "fear": "softly, in a trembling, frightened voice",
    # a grieving mother smiled through "My Mary died on Route 9" without it (2026-11-25)
    "sad": "quietly, in a broken, grieving voice, holding back tears, the face full of sorrow, no smile",
}


@dataclass
class Piece:
    text: str
    pause: float = 0.0  # silence after this piece, seconds
    gain_db: float = 0.0
    tts: dict = field(default_factory=dict)  # TTS settings for this piece (exaggeration, cfg_weight)
    filter: str = ""  # ffmpeg audio filter after the TTS (joy: pitch up, fear: vibrato)
    tone: str = ""  # the mark that styles this piece (loud, soft, slow, joy, fear, emotion) or ""
    carried: bool = False  # the mark came from the sentence before, which ended in "..."


def plain(text: str) -> str:
    """The line as it is shown and aligned: no marks."""
    return re.sub(r"\s{2,}", " ", SOUND.sub(" ", MARK.sub(" ", text))).strip()


def sound_tags(text: str) -> list[tuple[str, int, float]]:
    """The sound tags in a line: (name, how many spoken words come before it, volume factor)."""
    return [(m.group(1).lower(), len(plain(text[:m.start()]).split()), float(m.group(2)) if m.group(2) else 1.0)
            for m in SOUND.finditer(text)]


def has_marks(text: str) -> bool:
    return bool(MARK.search(text))


def pieces(text: str, sentence_pause: float = 0.35, ellipsis_pause: float = 0.8) -> list[Piece]:
    """The line cut into sentences, each with its pause after and its delivery."""
    text = SOUND.sub(" ", text)  # sound tags aren't spoken
    out: list[Piece] = []
    marked: set[int] = set()  # pieces whose pause a [pause] mark set
    style: tuple[str, float, dict, str] | None = None  # (mark, gain, tts, filter)
    pos = 0
    carried = False
    tokens: list[tuple[str, str | None, str | None]] = []  # ("text", chunk, None) or ("mark", name, value)
    for m in MARK.finditer(text):
        tokens.append(("text", text[pos:m.start()], None))
        tokens.append(("mark", m.group(1).lower(), m.group(2)))
        pos = m.end()
    tokens.append(("text", text[pos:], None))
    for kind, a, b in tokens:
        if kind == "mark":
            if a == "pause":
                if out:
                    out[-1].pause = float(b) if b else DEFAULT_PAUSE
                    marked.add(len(out) - 1)
            elif a == "emotion":
                style, carried = ("emotion", 0.0, {"exaggeration": float(b) if b else 0.8}, ""), False
            else:
                style, carried = (a, *STYLES[a]), False
            continue
        for sent in _SENTENCE.split(a or ""):
            sent = sent.strip()
            if not sent:
                continue
            ends = sent.rstrip("\"')]")
            pause = ellipsis_pause if ends.endswith(("...", "…")) else sentence_pause
            tone, gain, tts, flt = style or ("", 0.0, {}, "")
            out.append(Piece(sent, pause, gain, dict(tts), flt, tone, carried))
            # a "..." is a beat inside the phrase: the mark goes on to the next sentence (an explicit mark resets it)
            carried = bool(style) and ends.endswith(("...", "…"))
            if not carried:
                style = None
    if out and len(out) - 1 not in marked:
        out[-1].pause = 0.0  # the scene gap follows the line
    return out
