"""Delivery marks in a spoken line: pauses and emotion for the voice, invisible everywhere else.

    No one believed it... [pause 1.2] [loud] Fools! You need to be prepared.

- each sentence is spoken on its own, then joined with a pause: `sentence_pause` after . ! ?, `ellipsis_pause`
  after ... or …, or exactly what a [pause N] right after it says ([pause] alone = 0.8 s);
- [loud], [soft], [slow] or [emotion N] change only the next sentence: louder and more intense, calmer and quieter,
  slower, or the TTS's emotion intensity set to N (Chatterbox "exaggeration": 0.25 flat, 0.5 normal, 1.0+ dramatic).

`plain()` strips the marks for captions, alignment and video prompts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MARK = re.compile(r"\[\s*(pause|loud|soft|slow|emotion)(?:\s+(\d+(?:\.\d+)?))?\s*\]", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?…])[\"')\]]*\s+")
DEFAULT_PAUSE = 0.8

# style mark -> (gain dB, TTS settings); Chatterbox speeds up as exaggeration rises, a lower cfg_weight evens it out
STYLES = {
    "loud": (4.0, {"exaggeration": 0.85, "cfg_weight": 0.3}),
    "soft": (-4.0, {"exaggeration": 0.3}),
    "slow": (0.0, {"cfg_weight": 0.25}),
}


@dataclass
class Piece:
    text: str
    pause: float = 0.0  # silence after this piece, seconds
    gain_db: float = 0.0
    tts: dict = field(default_factory=dict)  # TTS settings for this piece (exaggeration, cfg_weight)


def plain(text: str) -> str:
    """The line as it is shown and aligned: no marks."""
    return re.sub(r"\s{2,}", " ", MARK.sub(" ", text)).strip()


def has_marks(text: str) -> bool:
    return bool(MARK.search(text))


def pieces(text: str, sentence_pause: float = 0.35, ellipsis_pause: float = 0.8) -> list[Piece]:
    """The line cut into sentences, each with its pause after and its delivery."""
    out: list[Piece] = []
    marked: set[int] = set()  # pieces whose pause a [pause] mark set
    style: tuple[float, dict] | None = None
    pos = 0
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
                style = (0.0, {"exaggeration": float(b) if b else 0.8})
            else:
                style = STYLES[a]
            continue
        for sent in _SENTENCE.split(a or ""):
            sent = sent.strip()
            if not sent:
                continue
            ends = sent.rstrip("\"')]")
            pause = ellipsis_pause if ends.endswith(("...", "…")) else sentence_pause
            gain, tts = style or (0.0, {})
            out.append(Piece(sent, pause, gain, dict(tts)))
            style = None
    if out and len(out) - 1 not in marked:
        out[-1].pause = 0.0  # the scene gap follows the line
    return out
