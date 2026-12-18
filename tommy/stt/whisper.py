"""OpenAI Whisper large-v3-turbo running on Apple Silicon via MLX.

Slower than Parakeet (about 0.9 s a command on an M3 against 0.13 s), but it takes a
prompt: words to expect, such as "Liked Songs", "The Weeknd" or the items on a shopping
list. Names and short words are where accents trip speech-to-text up most.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import mlx_whisper
import numpy as np

from tommy.audio import AudioFrame
from tommy.mlx_thread import on_mlx_thread
from tommy.stt import Transcript

# Words Tommy hears often that a general model gets wrong. Written as Whisper would see
# them in earlier text: it copies the spelling of words it has "already seen".
BASE_HINTS = (
    "Tommy, Jarvis. Spotify, Liked Songs, The Weeknd, playlist. YouTube, Chrome, Gmail. "
    "Set a timer, cancel the timer, shopping list, take notes, remind me."
)

# Whisper sometimes "hears" its prompt or a stock phrase in silence or noise.
_STOCK = re.compile(r"^(?:thanks? (?:you )?for watching|subtitles? by .*|you)[.!]?$", re.I)


class WhisperSTT:
    name = "whisper"

    def __init__(
        self, repo: str, language: str = "en", hints: Callable[[], str] | None = None
    ) -> None:
        self._repo = repo
        self._language = language
        self._hints = hints  # more words to expect, e.g. the current shopping list

    def prompt(self) -> str:
        extra = self._hints() if self._hints else ""
        return f"{BASE_HINTS} {extra}".strip()

    @on_mlx_thread
    def transcribe(self, audio: AudioFrame) -> Transcript:
        prompt = self.prompt()
        result = mlx_whisper.transcribe(
            audio.astype(np.float32) / 32768.0,
            path_or_hf_repo=self._repo,
            language=self._language,
            temperature=0.0,  # greedy decoding: fastest, no retries
            condition_on_previous_text=False,
            initial_prompt=prompt,
            without_timestamps=True,
        )
        text = str(result["text"]).strip()
        if _STOCK.match(text) or (len(text) > 20 and text in prompt):
            text = ""  # made up from the prompt or from noise, not heard
        return Transcript(text=text)

    def warm_up(self) -> None:
        self.transcribe(np.zeros(16_000, dtype=np.int16))
