"""Fine-tune Qwen3 1.7B on Tommy's examples with LoRA, on this Mac.

    uv run --group train python -m training.train --iters 20     # quick trial
    uv run --group train python -m training.train                # the real run

Only the small LoRA add-ons are trained; the model itself is frozen. They are saved in
training/runs/<name>/. Close Tommy and Ollama models first: training needs the memory.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import mlx.core as mx
import mlx.optimizers as optim
import numpy as np
from mlx.utils import tree_flatten
from mlx_lm import load
from mlx_lm.tuner.callbacks import TrainingCallback
from mlx_lm.tuner.datasets import CacheDataset
from mlx_lm.tuner.trainer import TrainingArgs, train
from mlx_lm.tuner.utils import linear_to_lora_layers

from tommy.brain.compact import END, Turn, render_prompt
from tommy.eval.cases import REPO_ROOT

BASE = "Qwen/Qwen3-1.7B"
DATA = REPO_ROOT / "training" / "data"
RUNS = REPO_ROOT / "training" / "runs"


class Examples:
    """Rows as (tokens, where the reply starts). Loss is only counted on the reply: we
    want Tommy to learn to answer, not to imitate the user."""

    def __init__(self, path: Path, tokenizer: Any) -> None:
        self._rows = [json.loads(line) for line in path.read_text().splitlines()]
        self._tokenizer = tokenizer

    def __len__(self) -> int:
        return len(self._rows)

    def __getitem__(self, i: int) -> dict[str, Any]:
        row: dict[str, Any] = self._rows[i]
        return row

    def process(self, row: dict[str, Any]) -> tuple[list[int], int]:
        prompt = render_prompt([Turn(**t) for t in row["history"]], row["user"], row["date"],
                               str(row.get("now", "")))  # fmt: skip
        start = self._tokenizer.encode(prompt, add_special_tokens=False)
        reply = self._tokenizer.encode(row["reply"] + END, add_special_tokens=False)
        return [*start, *reply], len(start)


class Log(TrainingCallback):
    """Keeps every loss in losses.jsonl, to look at the learning curve afterwards."""

    def __init__(self, path: Path) -> None:
        self._file = path.open("w")

    def _write(self, kind: str, info: dict[str, Any]) -> None:
        row = {"kind": kind, **{k: float(v) for k, v in info.items()}}
        self._file.write(json.dumps(row) + "\n")
        self._file.flush()

    def on_train_loss_report(self, info: dict[str, Any]) -> None:
        self._write("train", info)

    def on_val_loss_report(self, info: dict[str, Any]) -> None:
        self._write("valid", info)


def _size(weights: Any) -> int:
    arrays: Any = tree_flatten(weights)
    return sum(v.size for _, v in arrays)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--name", default="tommy-1.7b")
    p.add_argument("--base", default=BASE)
    p.add_argument("--iters", type=int, help="steps (default: one pass over the examples)")
    p.add_argument("--batch", type=int, default=4, help="examples per step")
    p.add_argument("--rate", type=float, default=1e-4, help="peak learning rate")
    p.add_argument("--rank", type=int, default=16, help="size of the LoRA add-ons")
    p.add_argument("--layers", type=int, default=16, help="train the last N of 28 layers")
    a = p.parse_args()
    if a.iters is None:
        examples = len((DATA / "train.jsonl").read_text().splitlines())
        a.iters = -(-examples // a.batch)  # one epoch, rounded up

    mx.random.seed(7)
    np.random.seed(7)
    model, tokenizer = load(a.base)[:2]
    model.freeze()
    lora = {"rank": a.rank, "scale": 2.0, "dropout": 0.05}
    linear_to_lora_layers(model, a.layers, lora)
    count = _size(model.trainable_parameters())
    total = _size(model.parameters())
    print(f"training {count / 1e6:.1f}M of {total / 1e6:.0f}M weights ({count / total:.1%})")

    run = RUNS / a.name
    run.mkdir(parents=True, exist_ok=True)
    # The names mlx_lm's fuse/generate commands expect.
    config = {"fine_tune_type": "lora", "num_layers": a.layers, "lora_parameters": lora,
              "model": a.base, "iters": a.iters, "batch": a.batch, "rate": a.rate}  # fmt: skip
    (run / "adapter_config.json").write_text(json.dumps(config, indent=2))

    # Ease in, then slow down: big nudges at the start would damage what it already knows.
    warm = max(1, a.iters // 20)
    rate = optim.join_schedules(
        [optim.linear_schedule(a.rate / 100, a.rate, warm),
         optim.cosine_decay(a.rate, a.iters - warm, a.rate / 20)], [warm])  # fmt: skip
    t0 = time.time()
    train(
        model=model,
        optimizer=optim.AdamW(learning_rate=rate, weight_decay=0.01),
        train_dataset=CacheDataset(Examples(DATA / "train.jsonl", tokenizer)),
        val_dataset=CacheDataset(Examples(DATA / "valid.jsonl", tokenizer)),
        args=TrainingArgs(
            batch_size=a.batch,
            iters=a.iters,
            val_batches=25,
            steps_per_report=10,
            steps_per_eval=200,
            steps_per_save=200,
            max_seq_length=512,
            adapter_file=str(run / "adapters.safetensors"),
            grad_checkpoint=True,  # recompute instead of store: 5 GB, not 10
        ),
        training_callback=Log(run / "losses.jsonl"),
    )
    minutes, gb = (time.time() - t0) / 60, mx.get_peak_memory() / 1e9
    print(f"done in {minutes:.1f} min, peak memory {gb:.1f} GB")


if __name__ == "__main__":
    main()
