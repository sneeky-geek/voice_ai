# ADR 0019: Whisper by default, with words to expect, and music turned down while listening

- **Status:** Accepted (changes the speech-to-text choice in ADR 0001)
- **Date:** 2026-12-19

## Context
The user speaks English with an Indian accent. In a live session, whole sentences came
through almost word for word, but names, Spotify terms and short words did not ("light
socks" for Liked Songs, "odds" for oats, "dood pub", "Javis"), and music in the room added
turns made of song lyrics. The user asked for Whisper large-v3-turbo.

Test with three macOS Indian English voices (Rishi, Aman, Tara), 8 commands each:

| | Wrong words (besides "the weekend") | Time per command (M3) |
|---|---|---|
| Parakeet TDT 0.6B v2 | 3 ("light songs" x2, "past a timer") | 0.13 s |
| Whisper turbo, no hints | 2 ("like songs", "pastor timer") | 0.92 s |
| Whisper turbo, with hints | 0 | 0.99 s |

"The Weeknd" came out as "the weekend" in most runs either way; Spotify's search copes.

## Decision
1. **Whisper large-v3-turbo is the default** (`stt_backend`). Parakeet stays one flag away
   (`--stt parakeet`) for speed.
2. **Words to expect** go in Whisper's prompt: a fixed list (Tommy, Liked Songs, The Weeknd…)
   plus, live, the user's list items, timer names and songs played in the last day
   (`tommy.session.stt_hints`). Text Whisper invents from its prompt or from noise is dropped.
3. **Spotify is turned down to 25% while Tommy listens** and back up when the turn ends
   (`tommy/ducking.py`). Only Spotify's volume changes, so Tommy's own voice stays loud.
4. **Turn audio is saved** (`save_turn_audio`, on this Mac only) so the user's own recordings
   can replace the synthetic voices when choosing and tuning speech-to-text.

## Consequences
- Every turn takes about 0.8 s longer before Tommy answers; the 150 ms speech-to-text budget
  is now missed on every turn. If that is too slow, the next step is to compare on the
  user's saved recordings and consider Parakeet plus name correction, or fine-tuning.
- Synthetic voices are not the user's voice: the numbers above are a first signal only.
- Ducking doesn't cover YouTube in Chrome or other apps yet.
