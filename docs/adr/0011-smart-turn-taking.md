# ADR 0011: Turn-taking with Smart Turn v3 plus a word-level check

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
Tommy ended a turn after a fixed 400 ms of silence. In daily use it cut the user off at
natural pauses ("Play…" was heard as "Played"), and 400 ms was over the 300 ms budget
for finished sentences anyway. People don't wait a fixed time: they hear whether the
other person sounds finished and whether the sentence is complete.

## Decision
Three layers, cheapest first:
1. **Smart Turn v3** (`pipecat-ai/smart-turn-v3`, v3.2 CPU int8, 8 MB, BSD-2): at the
   first 240 ms pause, the model judges from the audio (intonation, trailing off,
   fillers) whether the turn is complete. ~14 ms on the M3 CPU. Done means the turn ends.
   Not done means Tommy keeps listening and asks again every 400 ms of continued
   silence; after 2 s of silence the turn ends regardless.
2. **Word check** (`tommy/vad/turn_text.py`): after transcribing, if the last word
   can't end a request ("from", "the", "and", "um", a bare "play"), Tommy goes back
   to listening for up to 1.5 s (at most twice per turn) and joins what follows. Audio
   heard while transcribing is kept, so nothing said in that gap is lost. If the user
   stays quiet, Tommy uses the words it already has, without transcribing again.
3. **Silence fallback**: `--turn silence` restores the fixed-silence behaviour.

## Alternatives considered
- **Longer fixed silence (700–1000 ms):** fewer cut-offs but every command gets slower.
- **Text-only check on streaming transcripts:** needs streaming STT; Parakeet runs in
  ~130 ms on the whole utterance, so the check after transcription is enough.
- **LiveKit's text-based turn detector:** needs a language model per check; heavier
  and needs the transcript before deciding.

## Consequences
Measured on 20 synthetic commands with the real models: end of turn p50 417 → 281 ms
(budget 300 ms), end to end p50 752 → 583 ms; transcripts unchanged. Synthetic speech
always sounds finished, so the "keep listening" behaviour is covered by unit tests and
needs confirming on the user's real voice. Unfinished sentences now take up to 1.5–2 s
longer to answer, which is the intended trade.
