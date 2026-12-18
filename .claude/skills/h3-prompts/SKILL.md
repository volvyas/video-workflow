---
name: h3-prompts
description: Write or review MiniMax H3 video prompts for this project (films with style profile h3, hand-written takes in scratch/film/*, the film_h3 provider). Use before writing any H3 take prompt, when a take has the wrong person speaking, lips moving on a listener, an unasked cut, or when changing how prompts are built for H3.
---

# H3 prompts for the shorts films

H3 is trained on structured prompts. MiniMax's own pipeline runs a hosted rewriter (H3-Context-IR, not open)
that turns a request into that structure; we must write the structure ourselves. Official sources (read them
when in doubt; a local copy for reading only, not in git: `scratch/h3docs/`):
- https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_base_en.md
- https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md
- https://github.com/MiniMax-AI/MiniMax-H3/tree/main/skills/h3-prompt-writing

## 1. Pick the mode (and the model)

| Our take | Mode | Model file (ComfyUI) |
|-|-|-|
| keyframe, no film voices | I2VA | `minimax_h3_fl2va_int8_convrot` |
| keyframe + film voices (`cast/<id>_filmvoice.wav`) | Ref2VA, `[keyframe completion + audio reference]` | `minimax_h3_ref2va_int8_convrot` (pending the speaker test, `scratch/film/h3speakers/`) |
| first + last frame | FL2VA | fl2va |

Only the Ref2VA model is documented to take reference audio (README: "Audio: <= 3 clips"). Until 2026-12-18 we fed
voices to the fl2va model with a free-prose prompt: the likely cause of lines in the wrong mouth (first dog,
the tax).

## 2. I2VA layout (no voices)

```
For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] <style>, <framing> ... first-frame anchor -> action onset ->
continuous development -> result.

overall_soundscape: 1-4 sentences of ambience and physical sounds (no dialogue).

non_diegetic_music: N/A   (we add our own score in assembly)
```

## 3. Ref2VA layout (keyframe + voices): six sections, this order

```
subject_definitions:
<Picture 1> is the first frame of [Shot 1], showing ...
<Subject 1> is <look + position> in <Picture 1>: ...
<Subject 2> is <look + position> in <Picture 1>: ...
<Audio 1> is the voice-timbre reference for <Subject 1> (S1), containing a spoken English male voice.
<Audio 2> is the voice-timbre reference for <Subject 2> (S2), ...

summary:
[keyframe completion + audio reference] one short paragraph, labels only from above.

retention_analysis:
<Picture 1> ([Shot 1] first frame): fully_preserved - ...
<Subject 1> (appears in [Shot 1]): fully_preserved - ...
<Audio 1>: reference - its vocal timbre guides the dialogue delivery of <Subject 1> without copying the original signal.

detailed_description:
The target video is <style in one or two sentences>.
[Shot 1] The shot begins from <Picture 1>, ... <Subject 1> (S1) ... says in the ... voice referenced from <Audio 1>: <d>[English] What?</d> <Subject 2> keeps his lips closed while he listens. ...

overall_soundscape:
...

non_diegetic_music:
N/A
```

Rules:
- `<Audio N>` numbers follow the order the voice files are wired into the node (`voice_1`, then `add_voices`);
  `(Sx)` follows the order people first speak in the take. Keep both orders the same: first speaker = S1 = Audio 1.
- Every line: `<Subject N> (Sx)` + action + delivery outside, then `<d>[English] exact words.</d>`. Only the words
  and one closing mark inside `<d>`. No quotes around spoken lines (quotes mean visible text).
- After each line, say what the listener does with closed lips ("keeps his lips closed while he listens").
- People who never speak get no `(Sx)`. Off-screen narrator: "says in an off-screen voiceover" + "while his lips
  remain completely closed".
- No per-line timecodes ("At 7 seconds"): order the lines by events. Cuts only as `[Shot N] At MM:SS.mmm, ...`.
- No negatives ("no cuts", "not at the camera"): state what should happen ("the camera holds a static shot").
- Total action must fit the take length (4-15 s at 24 fps).

## 4. Our H3 lessons (from rendered films)

- Name people by look, never "the man on the left/right" (lips moved on the wrong man, the first dog).
- It over-sizes liquids: "a few drops drip from the hem, leaving small wet spots" (the kitten's pee: a stream,
  then blood-red when called a "dark wet stain", then from the cat's mouth when "drips between his feet").
- People face the way they move: never "walks backwards" when the keyframe faces the camera.
- It adds a line or a word after the last one ("Roads. Roads.", mumbles): trim after the last line.
- It may cut to a closer framing by itself early in a take: say "a static shot ... both stay in frame".
- It acts every object a gesture names; it can't show what the first frame hides.
- Check every take with `uv run shorts look`, and crop the faces during each line to see who speaks.
