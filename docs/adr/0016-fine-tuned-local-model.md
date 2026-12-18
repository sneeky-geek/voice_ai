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

## Round two (2026-12-16)
Same settings, new examples aimed at round one's mistakes. Scored over three runs each, which
gave identical results:

| Test | Round one | Round two |
|---|---|---|
| Unseen conversations (blind2, 50 lines) | 43 | 45 |
| Older conversations (98 lines) | 92 | 90 |
| Single commands (88) | 79 | 82 |

It fixed "Play it" and "Stop, that's the wrong one", but set a 4-minute timer for "forty
minutes" and 2 min 30 s for "make it 15", and named Neil Armstrong as the first person in space.
**Decision: keep round one.** A wrong timer is worse than a clumsy reply. The data is kept in
`training/data/round2/`.

## Round three (prepared 2026-12-18, not yet trained)
1. **Code works out timer lengths.** The model copies the length as said
   (`timer_set {"length": "forty minutes"}`) and `tommy/brain/tuned.py` turns it into seconds.
   Arithmetic was the model's weak spot; spotting the length is not.
2. **Facts stay spoken; year-specific questions are searched.** Round one answered every fact
   question in the evals correctly, so a search would make common questions slower and no more
   accurate. Questions with a year and a name ("who won the 1987 Tour de France") go to
   `web_search`, because that is where a small model invents answers.
3. **Notes, lists, reminders and dictation** examples (1,316 of 7,602), and "write this down"
   and "add milk to my list" no longer taught as impossible. Personal questions that a note
   could answer ("where did I park?") search the notes.
4. **Balance restored** with 8,000 examples instead of 6,000; one pass is now 1,901 steps
   (about 135 minutes). The step count follows the data.
