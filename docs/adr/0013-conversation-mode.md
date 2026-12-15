# ADR 0013: Conversation mode and smoother speech

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
Tommy needed the wake word before every command, which doesn't feel like a conversation.
It only listened without the wake word when its reply ended in a question. The user also
found the voice rough. Measured: no clipping and no buffer underruns when idle, but the
default voice (`am_michael`) is one of Kokoro's lowest-rated (C+), voices differed in
loudness by about 6 dB, and the local LLM holds 12.6 GB on a 16 GB Mac, so the system
swaps, which can starve audio playback.

## Decision
1. **Conversation mode (default on):** after every reply Tommy keeps listening for 8 s
   (`followup_window_ms`) with the same VAD, Smart Turn and word check; each reply opens
   a new window. No extra models, so it costs nothing while idle.
   - It ends when the user goes quiet, says they're done ("thanks", "that's all", "bye",
     "go to sleep"), only says a filler ("hmm"), or an action starts music or a video
     (Spotify, YouTube, resume, next): without echo cancellation the mic would hear the
     music as the user. The wake word still talks over music.
   - Mic frames from the first 250 ms after Tommy stops talking are ignored, so the
     room's echo of Tommy's own voice isn't taken for the user.
   - "Hey Jarvis, …" said mid-conversation is stripped to the command.
   - `--no-conversation` restores one command per wake word; `--followup-s` sets the window.
2. **Smoother speech:** every sentence is levelled to -20 dBFS RMS with a -1 dBFS peak
   limit and 6 ms fades at both ends, so voices and sentences are equally loud and join
   without clicks. Speaker buffer 24 → 33 ms. `scripts/voice_samples.py` plays the best
   Kokoro voices and blends (Kokoro averages comma-separated voices) so the user picks.

## Alternatives considered
- **Always listening (no wake word at all):** false triggers from TV and other people,
  and it would transcribe everything said in the room.
- **Speech barge-in during conversations:** needs acoustic echo cancellation (macOS
  voice-processing I/O); without it Tommy interrupts itself on laptop speakers.
- **A bigger TTS model (CSM, Orpheus, Chatterbox):** more natural but 0.5-3 B parameters;
  slower first audio and no memory to spare next to the LLM on 16 GB.

## Consequences
- Background speech in the 8 s window can start a turn; the loudness gate and min-speech
  rule limit it, and `--followup-s` can shorten the window.
- Timer announcements wait until the conversation window closes.
- The voice is the user's choice from the samples; the Qwen memory use (12.6 GB) remains
  the main risk to smooth audio until a smaller build is used.
