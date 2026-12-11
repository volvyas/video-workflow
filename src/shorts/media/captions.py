"""Build styled ASS subtitles: short word groups with the spoken word highlighted (karaoke style)."""

from __future__ import annotations

import re

from shorts.config import AppSettings
from shorts.models import Scene, SceneTiming, WordTiming


def ass_color(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"color must be #RRGGBB, got {hex_color}")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def ass_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _clean(text: str) -> str:
    return re.sub(r"[{}\\]", "", text)


def group_words(words: list[WordTiming], max_words: int) -> list[list[WordTiming]]:
    groups: list[list[WordTiming]] = []
    cur: list[WordTiming] = []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or w.word[-1:] in ".!?,;:":
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def build_ass(app: AppSettings, words: list[WordTiming], scenes: list[Scene] | None = None,
              timings: list[SceneTiming] | None = None) -> str:
    W, H = app.video_width, app.video_height
    primary = ass_color(app.caption_color)
    outline = ass_color(app.caption_outline_color)
    highlight = ass_color(app.caption_highlight_color)
    bold = -1 if app.caption_bold else 0
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{app.caption_font},{app.caption_font_size},{primary},{highlight},{outline},&H80000000,{bold},0,0,0,100,100,0,0,1,{app.caption_outline},2,2,60,60,{app.caption_margin_bottom},1
Style: Overlay,{app.caption_font},{int(app.caption_font_size * 0.8)},{highlight},{primary},{outline},&H80000000,{bold},0,0,0,100,100,0,0,1,{app.caption_outline},2,8,60,60,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines: list[str] = []
    groups = group_words(words, max(1, app.caption_words_per_group))
    for gi, group in enumerate(groups):
        g_end = groups[gi + 1][0].start if gi + 1 < len(groups) else group[-1].end + 0.4
        g_end = min(g_end, group[-1].end + 0.6)  # don't linger over pauses between scenes
        tokens = [_clean(w.word.upper() if app.caption_uppercase else w.word) for w in group]
        for wi, w in enumerate(group):
            start = group[0].start if wi == 0 else w.start
            end = group[wi + 1].start if wi + 1 < len(group) else g_end
            if end <= start:
                continue
            parts = []
            for ti, tok in enumerate(tokens):
                if ti == wi:
                    parts.append(r"{\c" + highlight + r"&\fscx108\fscy108}" + tok + r"{\c" + primary + r"&\fscx100\fscy100}")
                else:
                    parts.append(tok)
            lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Caption,,0,0,0,,{' '.join(parts)}")

    if scenes and timings:
        for scene, t in zip(scenes, timings):
            text = _clean(scene.on_screen_text.strip())
            if text:
                fade = r"{\fad(150,150)}"
                lines.append(
                    f"Dialogue: 1,{ass_time(t.start)},{ass_time(t.start + t.slot)},Overlay,,0,0,0,,{fade}{text.upper()}"
                )
    return header + "\n".join(lines) + "\n"


def _font_file(fonts_dir, family: str):
    """The .ttf in fonts_dir whose family name is `family` (for measuring letters), or None."""
    from pathlib import Path

    from PIL import ImageFont

    for f in sorted(Path(fonts_dir or ".").glob("*.[ot]tf")):
        try:
            if ImageFont.truetype(str(f), 20).getname()[0].lower() == family.lower():
                return f
        except OSError:
            continue
    return None


def arch_title(text: str, size: int, W: int, center_y: float, font_file=None, max_width: float = 0.86,
               arc_deg: float = 44.0) -> list[tuple[str, float, float, float, int]]:
    """Lay out a period movie title: the first line bent up in an arch, an optional second line straight under it.

    Returns (letter or line, x, y, rotation in degrees, size) per piece, positions in pixels (centre of the piece)."""
    import math

    from PIL import ImageFont

    def measure(s: str, sz: int) -> list[float]:
        if font_file:
            f = ImageFont.truetype(str(font_file), sz)
            return [f.getlength(ch) for ch in s]
        return [sz * (0.35 if ch == " " else 0.72) for ch in s]

    words = text.split()
    lines = [text]
    if ":" in text.strip(":"):  # a series title, "URBAN LEGENDS: THE BLUE STREETCAR": the series on the arch, the
        # name straight under it (the user's legend shorts, 2026-11-24)
        lines = [x.strip() for x in text.split(":", 1)]
        words = []
    # two lines (first arched, second straight) when one arch would have to shrink the letters much
    if len(words) > 1 and sum(measure(text, size)) > W * max_width * 0.92 / 0.85:
        best = min(range(1, len(words)), key=lambda k: abs(len(" ".join(words[:k])) - len(" ".join(words[k:]))))
        lines = [" ".join(words[:best]), " ".join(words[best:])]

    out = []
    top = lines[0]
    sz = size
    while sum(measure(top, sz)) > W * max_width * 0.92 and sz > 40:
        sz = int(sz * 0.93)
    adv = measure(top, sz)
    total = sum(adv)
    theta = math.radians(arc_deg) * min(1.0, total / (W * 0.75))  # short titles bend less
    R = total / theta if theta > 0 else 1e9
    cx = W / 2
    cy_circle = center_y + R  # the arch's top is at center_y; the circle's centre is below it
    pos = -total / 2
    for ch, a in zip(top, adv):
        mid = pos + a / 2
        ang = mid / R  # radians from the top of the arch
        x = cx + R * math.sin(ang)
        y = cy_circle - R * math.cos(ang)
        if ch != " ":
            out.append((ch, x, y, -math.degrees(ang), sz))
        pos += a
    if len(lines) > 1:
        sz2 = sz
        while sum(measure(lines[1], sz2)) > W * max_width and sz2 > 40:
            sz2 = int(sz2 * 0.93)
        sag = R - R * math.cos(theta / 2)
        out.append((lines[1], cx, center_y + sag + sz * 0.55 + sz2 * 0.75, 0.0, round(sz2 * 1.15)))
    return out


def fit_card(text: str, size: int, W: int, font_file, max_width: float = 0.88) -> tuple[list[str], int]:
    """A title-card phrase on one line, or two balanced lines, at the biggest size up to `size` that fits."""
    def width(s: str, sz: int) -> float:
        if font_file is None:
            return len(s) * sz * 0.62  # wide display fonts run about 0.6 em per capital
        from PIL import ImageFont

        return ImageFont.truetype(str(font_file), sz).getlength(s)

    words = text.split()
    options = [[text]]
    if len(words) > 1:  # the split that makes the longer line shortest
        k = min(range(1, len(words)), key=lambda j: max(width(" ".join(words[:j]), size),
                                                         width(" ".join(words[j:]), size)))
        options.append([" ".join(words[:k]), " ".join(words[k:])])
    for lines in options:
        if max(width(s, size) for s in lines) <= W * max_width:
            return lines, size
    lines = options[-1]
    return lines, int(size * W * max_width / max(width(s, size) for s in lines))


def promo_phrases(words: list[WordTiming]) -> list[list[WordTiming]]:
    """The promo line in its spoken phrases: 'This winter...' / 'at a theater near you.'"""
    out: list[list[WordTiming]] = [[]]
    for w in words:
        out[-1].append(w)
        if w.word.endswith(("...", "\u2026", ",", ";", ":")):
            out.append([])
    return [p for p in out if p]


def _sub_chunks(words: list[WordTiming], t: SceneTiming, text: str) -> list[tuple[float, float, str]]:
    """A shot's subtitles: (start, end, text) chunks of up to 7 words, broken after sentence ends."""
    shot_words = [w for w in words if t.start - 0.05 <= w.start < t.start + t.duration + 0.05]
    chunks: list[list[WordTiming]] = []
    for w in shot_words:
        if not chunks or len(chunks[-1]) >= 7 or chunks[-1][-1].word[-1:] in ".!?":
            chunks.append([])
        chunks[-1].append(w)
    if not chunks:
        return [(t.start, t.start + t.duration, text.strip())] if text.strip() else []
    out = [(c[0].start, c[-1].end + 0.35, " ".join(w.word for w in c)) for c in chunks]
    # never overlap the next chunk: libass would stack the newer one ABOVE the older one
    out = [(s0, min(e0, out[k + 1][0]) if k + 1 < len(out) else e0, tx) for k, (s0, e0, tx) in enumerate(out)]
    out = [(s0, min(e0, t.start + t.slot), tx) for s0, e0, tx in out]
    # the window's 0.05 s tolerance catches the next shot's first word; clipped to this shot's end it lasts 0 s, and
    # a zero-length event makes ffmpeg's subtitles filter drop the event before it (MORE TEA?'s "More tea?" never
    # showed, 2026-12-05). That word is the next shot's own subtitle.
    return [(s0, e0, tx) for s0, e0, tx in out if e0 - s0 >= 0.1]


def build_srt(words: list[WordTiming], timings: list[SceneTiming], lines: list[tuple[str, bool]]) -> str:
    """The film's subtitles as an .srt file (movies: uploaded to YouTube as captions, not burned in)."""
    def ts(x: float) -> str:
        ms = max(0, round(x * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        sec, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"

    cues = [c for (text, _), t in zip(lines, timings) for c in _sub_chunks(words, t, text)]
    return "\n".join(f"{n}\n{ts(a)} --> {ts(b)}\n{_clean(tx)}\n" for n, (a, b, tx) in enumerate(cues, 1) if b > a)


def build_film_ass(app: AppSettings, words: list[WordTiming], timings: list[SceneTiming], lines: list[tuple[str, bool]],
                   title: str, tagline: str, look: str, promo_index: int | None = None, subtitles: bool = True,
                   hook: str = "") -> str:
    """Film captions in the period style: a big white title card over the opening shot, the white tagline over the
    last shot, and plain white subtitles (narrator in italics) instead of the karaoke captions.

    `lines`: (spoken text, is_narrator) per shot. The promo shot (`promo_index`) gets title cards instead of
    subtitles: each spoken phrase in big straight title letters that fly out of the screen at the viewer.
    `subtitles=False`: only the title cards (movies: the subtitles go to an .srt)."""
    W, H = app.video_width, app.video_height
    k = min(W, H) / 1080  # a 1920x1080 movie: the same letter sizes as a 1080-wide short
    # period films used plain white lettering (sometimes outlined), never coloured titles or subtitles
    title_fill = ass_color("#FFFFFF")
    title_edge = ass_color("#000000")
    shadow = ass_color("#000000", 0x60)
    white, black = ass_color("#FFFFFF"), ass_color("#000000")
    sub_size, title_size, tag_size = round(54 * k), round(app.film_title_size * k), round(76 * k)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{app.film_sub_font},{sub_size},{white},{white},{black},&H64000000,0,0,0,0,100,100,0,0,1,{round(3 * k)},{round(2 * k)},2,{round(90 * k)},{round(90 * k)},{round(app.film_sub_margin * k)},1
Style: Title,{app.film_title_font},{title_size},{title_fill},{title_fill},{title_edge},{shadow},0,0,0,0,100,100,{round(2 * k)},0,1,{round(9 * k)},{round(10 * k)},5,{round(60 * k)},{round(60 * k)},0,1
Style: Promo,{app.film_title_font},{title_size},{title_fill},{title_fill},{title_edge},{shadow},0,0,0,0,100,100,{round(2 * k)},0,1,{round(8 * k)},{round(10 * k)},5,{round(50 * k)},{round(50 * k)},0,1
Style: Hook,{app.film_hook_font},{round(150 * k)},{ass_color(app.film_hook_color)},{white},{black},&H80000000,0,0,0,0,100,100,{round(2 * k)},0,1,{round(11 * k)},{round(6 * k)},5,{round(50 * k)},{round(50 * k)},0,1
Style: Tagline,{app.film_title_font},{tag_size},{title_fill},{title_fill},{title_edge},{shadow},0,0,0,0,100,100,{round(2 * k)},0,1,{round(6 * k)},{round(7 * k)},8,{round(70 * k)},{round(70 * k)},{round(330 * k)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    font = _font_file(app.caption_fonts_dir, app.film_title_font)
    for n, ((text, narrator), t) in enumerate(zip(lines, timings)):
        shot_words = [w for w in words if t.start - 0.05 <= w.start < t.start + t.duration + 0.05]
        if n == promo_index and shot_words:
            phrases = promo_phrases(shot_words)
            for j, ph in enumerate(phrases):
                start = ph[0].start - 0.08  # the card lands with the first word
                end = phrases[j + 1][0].start - 0.1 if j + 1 < len(phrases) else t.start + t.slot
                card, size = fit_card(_clean(" ".join(w.word for w in ph).upper().rstrip(".,;:\u2026")),
                                      round(app.film_title_size * 0.9 * k), W, font, max_width=0.78)  # fits at 112 %
                ms = round((end - start) * 1000)
                # thrown at the viewer: from small, faint and blurred to past full size in 0.3 s, a settle, then a
                # slow drift on toward the audience
                fx = (r"{\an5\pos(" + f"{W / 2:.0f},{H * app.film_promo_y:.0f}" + r")\fs" + str(size) +
                      r"\fscx20\fscy20\blur8\alpha&H90&\t(0,300,\fscx112\fscy112\blur0\alpha&H00&)"
                      r"\t(300,420,\fscx100\fscy100)\t(420," + str(ms) + r",\fscx108\fscy108)\fad(0,180)}")
                card_text = "\\N".join(card)
                events.append(f"Dialogue: 3,{ass_time(start)},{ass_time(end)},Promo,,0,0,0,,{fx}{card_text}")
            continue
        if not subtitles:
            continue
        for start, end, sub in _sub_chunks(words, t, text):
            style = r"{\i1}" if narrator else ""
            events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Sub,,0,0,0,,{style}{_clean(sub)}")
    if timings and title.strip():
        t0 = timings[0]
        begin, end = t0.start, t0.start + min(t0.slot, app.film_title_seconds)
        said = [w for w in words if t0.start - 0.05 <= w.start < t0.start + t0.duration + 0.05]
        if app.film_title_at == "after_line" and said and 0 != promo_index:
            # the face and the opening line first, uncovered; the title lands after the last word and may run into
            # the second shot (not into the promo, which has its own cards)
            nxt = timings[1] if len(timings) > 1 and promo_index != 1 else t0
            begin = said[-1].end + 0.3
            end = min(begin + app.film_title_seconds, nxt.start + nxt.slot)
            if end - begin < 1.0:  # no room after the line: over the opening shot as before
                begin, end = t0.start, t0.start + min(t0.slot, app.film_title_seconds)
        for piece, x, y, rot, size in arch_title(_clean(title.strip().upper()), title_size, W, H * 0.36, font):
            fx = (r"{\an5\pos(" + f"{x:.1f},{y:.1f}" + r")\frz" + f"{rot:.2f}" + r"\fs" + str(size) +
                  r"\fad(250,400)\fscx94\fscy94\t(0," + str(round((end - begin) * 1000)) + r",\fscx102\fscy102)}")
            events.append(f"Dialogue: 2,{ass_time(begin)},{ass_time(end)},Title,,0,0,0,,{fx}{piece}")
    if timings and hook.strip() and app.film_hook:
        # the hook over the first second, the way other Shorts open: it pops in with the first frame (also the
        # cover) and is gone before the title card
        end = min(app.film_hook_seconds, timings[0].start + timings[0].slot)
        if title.strip():
            end = min(end, begin)
        if end > 0.5:
            card, size = fit_card(_clean(hook.strip().upper()), round(150 * k), W,
                                  _font_file(app.caption_fonts_dir, app.film_hook_font), max_width=0.86)
            ms = round(end * 1000)
            fx = (r"{\an5\pos(" + f"{W / 2:.0f},{H * app.film_hook_y:.0f}" + r")\fs" + str(size) +
                  r"\frz-3\fscx85\fscy85\t(0,140,\fscx112\fscy112)\t(140,260,\fscx100\fscy100)"
                  r"\t(260," + str(ms) + r",\fscx106\fscy106)\fad(0,160)}")
            events.append(f"Dialogue: 4,{ass_time(0)},{ass_time(end)},Hook,,0,0,0,,{fx}" + "\\N".join(card))
    if timings and tagline.strip():
        tl = timings[-1]
        # movies: the closing card ("THE END") big in the middle of the frame, like the title
        where = "" if subtitles else r"\an5\pos(" + f"{W / 2:.0f},{H / 2:.0f}" + r")\fs" + str(title_size)
        events.append(f"Dialogue: 2,{ass_time(tl.start + 0.3)},{ass_time(tl.start + tl.slot)},Tagline,,0,0,0,,"
                      r"{\fad(400,300)" + where + "}" + _clean(tagline.strip().upper()))
    return header + "\n".join(events) + "\n"
