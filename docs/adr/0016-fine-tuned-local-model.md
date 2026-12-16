# ADR 0016: A fine-tuned 1.7B model as an optional brain

- **Status:** Accepted as an option; `qwen3.5:4b` stays the default for now
- **Date:** 2026-12-16

## Context
`qwen3.5:4b` holds 6 to 12.6 GB of memory and typically takes 1.6 s to reply. That strains a
16 GB Mac and rules out phones. It also needs a long prompt to behave.

## Decision
1. **Fine-tune Qwen3-1.7B** (Apache 2.0, so it can be sold) with LoRA on this Mac, using
   6,000 simulated conversations. See `training/README.md`.
2. **Use a short prompt and a plain action format** (`> name {json}`), in
   `tommy/brain/compact.py`. Training and the app share this code so they can't drift apart.
3. **Ship 4-bit weights** and run them in Ollama with `--llm tuned`.
4. **Keep the default** until the tuned model has been used in real spoken conversations.

Rejected: Qwen3.5-2B. It took about 14 s per training step and 12 GB in MLX.

## Consequences
- Conversations 92/98 (4B: 90/98); single commands 79/88 (4B: 81/88). Too close to call.
- Median conversation reply 294 ms instead of 1602 ms; 2.3 GB of memory.
- It gets more facts wrong than a bigger model, and sometimes writes an invalid action.
  Restricting its output to valid actions would prevent the second.
- A new skill now also needs training examples and a retrain (about 100 minutes).
- Examples are simulated. Real transcripts, used with consent, would be better.
