"""Run all MLX work on one dedicated thread.

MLX keeps GPU command streams per thread: a model loaded on one thread fails when
called from another ("There is no Stream(cpu, 1) in current thread"). Speech-to-text
and text-to-speech both use MLX, so every MLX call (load, warm-up, inference) goes
through this single worker thread. They share one GPU anyway, so running them one
at a time costs nothing.
"""

from __future__ import annotations

import functools
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

_THREAD_NAME = "mlx"
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=_THREAD_NAME)


def run[**P, T](fn: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    """Call ``fn`` on the MLX thread and wait for the result (blocking)."""
    if threading.current_thread().name.startswith(_THREAD_NAME):
        return fn(*args, **kwargs)
    return _executor.submit(fn, *args, **kwargs).result()


def on_mlx_thread[**P, T](fn: Callable[P, T]) -> Callable[P, T]:
    """Decorator: the wrapped function always executes on the MLX thread."""

    @functools.wraps(fn)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        return run(fn, *args, **kwargs)

    return wrapper
