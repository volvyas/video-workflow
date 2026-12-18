# Rules for new uploads: titles, descriptions, hashtags

Agreed with the user on 2026-12-09, after an audit of the first 15 uploads. They apply to **new videos only**:
the published ones stay as they are. The `youtube-promoter` agent follows this file, and the storyboard's
**YouTube** panel drafts and checks each run's title and description by it (`src/shorts/youtube.py`).

Why it matters only a little: 86-96% of views come from the Shorts feed, where nobody reads the title first. The
first second decides (see "Opening" below). The title still counts for search, for the line under the video, for the
channel page and for the suggested "next video".

## Titles

1. **Situation + curiosity, plain words.** Say what happens, then leave one question open.
   "Cavemen invent rock-paper-scissors", "The first wheel was NOT round", "He built a boat in his living room".
2. **At most 50 characters.** Longer titles are cut on phones.
3. **Never hashtags in the title.** They go in the description.
4. **No quote marks around the whole title, no trailing dots.** Quotes only for a spoken line: `1950s scientist: "Fascinating."`.
5. **Sentence case**, one word in CAPITALS at most, for the twist ("NOT round"). One emoji at most, at the end.
6. **Name the hook word people search for**: caveman, robot, alien, scientist, 1950s. Not insider names
   ("Grog", "Walt") and not the film's on-screen title alone ("The first wheel").
7. **Don't give away the punchline.** "Robot serves tea" yes, "Robot pours tea on the cat" no.
8. **Honest.** No "real footage", "true story", "lost 1958 film".
9. **Series episodes**: `<Series> #N: <situation>`, e.g. "Robot Butler #2: Breakfast in bed". Only once the user
   has picked the series names (below).
10. **Trailers and legends** keep their forms: "THEY NEVER BLINK | 1950s Sci-Fi Trailer",
    "Never board the blue streetcar | Urban Legends". Hook first, series name after `|`.

Bad, from our own uploads: "Mothman #trailer #shorts #thriller #mothman" (hashtags), `"If the ice cream truck comes
in January... | Urban Legends"` (quotes), "Dead frequency. Trailer." (dots, no hook), "New problem - old solution"
(says nothing).

## Descriptions

Three short lines, then hashtags:

```
A 1950s caveman discovers the wheel... sort of.          <- what happens, with the search words, no punchline
New retro gag every day. Series: The cavemen          <- the series / playlist
What should he invent next?                               <- a question for the comments
Video powered by MiniMax H3.                              <- H3 films only: required by the licence exemption
#shorts #comedy #1950s #retro #caveman
```

No "Made with AI tools." line (2026-12-18): the user ticks YouTube's AI-content flag on upload instead.

## Hashtags

- **3-5 in total**, the strongest first: the first three are shown above the title.
- Use: `#shorts`, then the genre (`#comedy`, `#funny`, `#thriller`, `#urbanlegends`), then `#1950s`, `#retro`, then
  the subject (`#caveman`, `#robot`, `#alien`, `#scientist`).
- Don't use: `#50s` / `#60s` (ambiguous: ages, songs, cars), `#shortvideo`, `#action` (millions of unrelated
  videos), more than 5. Check the spelling (an old upload had `#mistery`).
- YouTube's own **tags** field: 5-10 plain search phrases ("caveman comedy", "1950s robot", "retro sci-fi gag").

## Series and playlists (proposed except where marked decided; the user picks the names)

Recurring characters with **different situations** each time (the same situation with the same outcome is what
YouTube's inauthentic-content policy targets). One playlist per series, the episode number in the title.

| Series (proposed) | Films so far |
|---|---|
| **The cavemen** (decided 2026-12-09: the user's playlist; titles "The Cavemen #3: ...") | Rock Beats Paper, The First Wheel |
| Robot Butler | More Tea? |
| The Lab | Fascinating |
| Take Me To Your Leader | (batch 1, not uploaded) |

## Pinned comment

A question that is easy to answer: "What should the caveman invent next?", "Would you drink it?". Reply to every
comment in the first days.

## Upload checklist

- Title, description and hashtags by the rules above; Shorts (vertical, under 60 s); not made for kids.
- "Altered or synthetic content" ticked (realistic AI people). TikTok: the "AI-generated content" label on.
- H3 films (style profile h3): the description says "Video powered by MiniMax H3." (the H3 licence exemption,
  2026-12-11: marked as AI content and powered by MiniMax H3, they may be shown in the US/EU/UK/KR too).
- Added to its series playlist.
- Posted about an hour before the audience peak (Studio -> Audience -> "When your viewers are on YouTube").
- Behind-the-scenes / pipeline videos (agents, the office) don't go on this channel: its viewers want gags.
  They suit AI communities (r/comfyui, r/StableDiffusion, r/LocalLLaMA; check each one's self-promotion rules first)
  or a separate channel.

## Opening (film side, not SEO, but it decides the reach)

From the numbers (channel-stats): 37-51% of feed viewers stay, and those who stay watch ~100%. So:
- The **first frame is already odd** (the robot already holding the teapot over the cat), the payoff by 6-8 s,
  gags 10-12 s.
- An ending that **loops** into the first frame invites a rewatch.
- Proposed, not built: a 3-5 word hook caption on the first second (our plain white title card, made in assembly,
  never asked of LTX).
- Judge a Short after 48 h by "viewed vs swiped away" among feed viewers. Aim for 60%+.
