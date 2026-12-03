# Script LLM checks

Twice a month (see AGENTS.md): newer local LLMs that could write better film scripts. Newest first.
Current: Qwen3.8-27B on llama-swap (AI box, RTX 5070 Ti 16 GB + 64 GB RAM). Note: the last films' scripts were
written by Claude by hand; the LLM's copied the instruction examples and broke rules (2026-11-22), so the bar for a
new model is following film_system.txt's rules and JSON, not only nicer prose.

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

Verdict: no clear upgrade over Qwen3.8-27B. Worth one side-by-side when the AI box is on: the same two premises
(trailer + legend) through Qwen3.8-27B, Gemma 4 31B IQ3_XS and Gemma 4 26B-A4B; compare `problems()` counts,
copied example lines, and the user's read of the scripts.
