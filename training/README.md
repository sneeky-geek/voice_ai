# Fine-tuning Tommy's language model

Fine-tuning takes a model that already knows English and teaches it one job. Here the job
is: read a short conversation, then either write an action or say a short reply.

```
User: play some jazz        →  > media_play {"query": "jazz", "type": "playlist"}
User: what's 12 times 12    →  144.
```

## Run it

Needs an Apple Silicon Mac, about 10 GB of free disk and 6 GB of free memory. Close Tommy
and heavy apps first. `caffeinate -i` stops the Mac going to sleep when idle; keep the lid open.

```bash
# 1. Write the examples (seconds)
uv run python -m training.make_data --examples 8000

# 2. Train: one pass over the examples (about 135 minutes on an M3 for 8,000).
#    Try --iters 20 --name trial first.
caffeinate -i uv run --group train python -m training.train

# 3. Merge the trained add-on into the model
uv run --group train mlx_lm.fuse --model Qwen/Qwen3-1.7B \
  --adapter-path training/runs/tommy-1.7b --save-path training/runs/tommy-1.7b-full

# 4. Shrink to 4-bit and load into Ollama
ollama create tommy-1.7b -f training/Modelfile --quantize int4

# 5. Test, then use it
caffeinate -i uv run python evals/run_conversations.py --llm tuned
caffeinate -i uv run python evals/run_evals.py --llm tuned --concurrency 1
uv run tommy --llm tuned
```

## The ideas

1. **Write the exam first.** `evals/` decides whether a model is better. Without it you
   are guessing.
2. **Training examples matter most.** `make_data.py` simulates a user and writes 6,000
   conversations with the right reply. The model copies whatever is there, mistakes included.
3. **Keep the exam secret.** Examples close to an eval sentence are thrown away. Otherwise
   the score only shows that the model memorised the answers.
4. **Train a small add-on (LoRA).** The original weights stay frozen and a small set of
   extra ones learns the job. That fits on a laptop and is harder to break.
5. **Loss is how wrong the model is.** It should fall on the training examples *and* on
   the validation examples it never trains on. If only the first falls, it is memorising:
   stop. Ours fell from 5.66 to 0.018 on validation.
6. **Low loss isn't success.** Validation comes from the same generator as training, so
   it is easy. The evals are the real result.
7. **Shrink last, then test again.** 4-bit weights cut the model from 3.4 to about 1 GB.
   Ours kept its score, though a few different answers changed.
8. **Let code do exact work.** The model copies a timer's length as said ("forty minutes")
   and code works out the seconds. The model is good at spotting things, bad at arithmetic.
9. **Fine-tuning teaches behaviour, not facts.** A 1.7B model knows little, and more
   examples won't fix that. Send facts to a search or a bigger model.

## Results (2026-12-16, M3 16 GB, through Ollama)

| | qwen3.5:4b | tommy-1.7b |
|---|---|---|
| Conversation turns right | 90/98 (92%) | 92/98 (94%) |
| Single commands right | 81/88 (92%) | 79/88 (90%) |
| Median reply (conversations) | 1602 ms | 294 ms |
| Slowest reply (conversations) | 6648 ms | 666 ms |
| Memory | 6.1–12.6 GB | 2.3 GB |

The accuracy gaps are too small to call. Speed and memory are the real gains.

Round two changed only the examples. It fixed what it aimed at but set wrong timer lengths,
so round one is still the one to use. Details and round three's changes: ADR 0016.

## Improving it

Find the *kind* of mistake in the eval output, then add a "move" to `make_data.py` or
phrases to `words.py` that teach it. Never copy the eval sentence. Once you have read a
missed sentence and trained for it, it is no longer a blind test, so write new ones too.

`training/data/` and `training/runs/` are not in git; the steps above rebuild them.
