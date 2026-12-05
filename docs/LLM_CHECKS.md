# Script LLM checks

Twice a month (see AGENTS.md): newer local LLMs that could write better film scripts. Newest first.
Current: Qwen3.8-27B on llama-swap (AI box, RTX 5070 Ti 16 GB + 64 GB RAM). Note: the last films' scripts were
written by Claude by hand; the LLM's copied the instruction examples and broke rules (2026-11-22), so the bar for a
new model is following film_system.txt's rules and JSON, not only nicer prose.

## 2026-12-05: Qwen4-35B-A3B test

The user installed `qwen4-35b-a3b` in llama-swap (32K context, experts in RAM, thinking off). Same
`scratch/llm_compare/compare.py` run, now with a third premise (quick gag: two fishermen, a bigger fish swallows the
catch). Log `scratch/llm_compare/qwen4_run.log`, JSON next to it. Problems per answer, seconds per answer:

| Model | Trailer | Legend | Quick | s/answer |
|---|---|---|---|---|
| qwen4-35b-a3b | 1 -> 1 -> 2 | 2 -> 3 -> 3 | 7 -> 4 -> 4 | 19-65 (mostly 25-35) |
| qwen3.8-27b | 5 -> 1 -> 4 | 3 -> **0** | 5 -> **0** | 32-56 |

Reading the scripts:
- Qwen4 writes cleaner first answers for trailers, and some good lines ("If it comes up those stairs, I'll be
  ready.", the voice: "I can see your kitchen light, Margaret."). But it doesn't fix problems when told: no script
  reached 0 in three tries. It copied an instruction example ("Did you see it with your own eyes?"), sent the keeper's
  eyes "to the camera", left speakers empty in the quick gag, and changed the gag's premise (a sea serpent eats
  the fisherman, not his fish).
- Qwen3.8 reaches valid scripts after the problem list (legend and quick at 0), but its English slips ("the stairs
  would wet") and its gag is flat (a character's line is "SPLASH!").
- Neither writes a gag that's funny on its own: quick gags stay with the user's pitch (memory quick-gag-rules).

Verdict: keep Qwen3.8-27B for scripts; following the rules on retry matters more than a cleaner first draft.
Qwen4-35B-A3B is somewhat faster and could serve for brainstorming premises. One sampling run per premise only;
not worth a bigger test unless a Qwen4 dense model or a writing finetune appears.

## 2026-12-03

Sources were mostly listicles and auto-generated comparison pages; no trustworthy creative-writing benchmark for
these sizes (EQ-Bench Creative Writing v3 has no dates and ranks opposite to arena.ai's creative category).

| Model | Released | Fits 16 GB? | For us |
|---|---|---|---|
| Gemma 4 31B (dense) | 2026 | IQ3_XS ~15.8 GB, 16K ctx | **Test.** The one model here with its own published creative-writing score; called the "prose pick". |
| Gemma 4 26B-A4B (MoE) | 2026 | yes; 4B active, higher quants with RAM offload | **Test.** Fast; could run a better quant than the dense models. |
| Muse Glimmer 30B (Meta, dense) | 2026-08, Apache 2.0 + usage policy | Q4_K_M wants 24 GB; Q3 ~14 GB | Maybe. Built for agentic/coding work; no writing reviews. Writing finetune Gleam-30B has no GGUF. |
| Mistral Small 3.2 24B | 2025 | Q4 ~14 GB, 32K ctx | No: older than what we run; some guides' top pick only by habit. |
| Hemmingway-1 27B (Altworld) | 2026-09 | Q4 | No: a Qwen3.8-27B finetune for short everyday messages; licence unclear (Apache-2.0 vs CC BY-NC). |
| Kimi K3.1 Pro, Ripple-65B | 2026-11 | no (2.8T MoE / 39 GB Q4) | Too big. |

### Test run (same evening, `scratch/llm_compare/compare.py`, results JSON next to it)

32K context, thinking off. Two premises: a trailer (lighthouse keeper and daughter, wet footprints) and a legend (the
party line). Problems per answer (first answer, then retries with the problem list), seconds per answer:

| Model | Trailer | Legend | s/answer |
|---|---|---|---|
| qwen3.8-27b | 6 -> 0 | 4 -> 2 -> 2 | 30-80 |
| gemma4-26b-a4b | 1 -> 0 | 5 -> 3 -> 4 | 8-16 |
| gemma4-31b | 1 -> 0 | 6 -> 3 -> 4 | 180-260 |

Reading the scripts: Qwen's trailer is the best: tense, the characters carry it ("Don't look at the door. It's not
a ghost." / "Dad... don't turn around."). Both Gemmas write stock trailer cliches ("No one can hear you scream",
"Some secrets should stay buried", "From the depths... comes a nightmare") and put [pause 1.2] into almost every line,
characters' too. Gemma 31B had the best legend twist (her house is the only one on the road, no neighbours for
miles) but is 3-5x slower than Qwen. No model wrote a valid legend: all ignored the cold open, overfilled the 19 s
takes and wrote too few words - points at the legend instructions, not the models.

Verdict: keep Qwen3.8-27B. Gemma 4 26B-A4B is 5x faster with fewer first-try problems but weaker writing; worth
keeping for bulk ideas/premises. Next: make the legend rules in film_system.txt easier to meet (say 3-4 scenes and
about N words per scene, instead of a total word range plus a per-take time limit).

### Round 2: new legend rules (3-4 scenes, at most 26 words per scene, 40-90 in all)

| Model | Trailer | Legend |
|---|---|---|
| qwen3.8-27b | 3 -> 1 -> 3 | 3 -> **1** -> 1 |
| gemma4-26b-a4b | 2 -> 1 -> 1 | 5 -> 4 -> 2 |

Qwen no longer overfills the takes; its best legend is short by 3 words. Still ignored now and then: the cold open
(shot 1 a character's line). The trailer numbers moved only by sampling (rules unchanged). Round 1 results:
`scratch/llm_compare/round1/`.

Earlier verdict: no clear upgrade over Qwen3.8-27B. Worth one side-by-side when the AI box is on: the same two premises
(trailer + legend) through Qwen3.8-27B, Gemma 4 31B IQ3_XS and Gemma 4 26B-A4B; compare `problems()` counts,
copied example lines, and the user's read of the scripts.
