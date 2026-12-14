# Training the "Hey Tommy" wake word

Until this is done, Tommy uses openWakeWord's pre-trained **"Hey Jarvis"** model as a
stand-in (`Settings.wake_model = "hey_jarvis_v0.1"`).

## How openWakeWord models work

1. Audio is turned into a mel spectrogram (`melspectrogram.onnx`).
2. A pre-trained Google speech-embedding model turns that into 96-number feature
   vectors (`embedding_model.onnx`). This part is shared by every wake word.
3. A tiny classifier, the part we train, looks at the last ~1.5 s of features and
   outputs a score from 0 to 1 for "was the wake phrase just said?"

Because only step 3 is trained, it can be trained on **synthetic speech**: a TTS
model generates thousands of "hey tommy" clips in many voices, plus similar-sounding
negatives ("hey tom", "hey mommy").

## Step 1: train the base model (~1 hour, free)

1. Open openWakeWord's automatic training notebook in Google Colab
   (`notebooks/automatic_model_training.ipynb` in the openWakeWord GitHub repo).
2. Set the target phrase to `hey tommy`. Defaults are fine for the rest.
3. Run all cells and download the resulting `hey_tommy.onnx`.
4. Put it at `models/openwakeword/hey_tommy.onnx`.
5. Run: `uv run tommy --wake-model hey_tommy`

## Step 2: custom verifier on your voice (~10 minutes)

The verifier is a second, tiny model trained on your own recordings. It cuts false
triggers sharply because it only accepts your voice saying the phrase.

1. Record 20–50 clips of you saying "Hey Tommy" and ~2 minutes of you talking normally
   (negatives).
2. Train with `openwakeword.train_custom_verifier(...)`.
3. Wire the verifier path into `OpenWakeWordDetector` (Phase 1 follow-up).

## Step 3: measure

- **Misses:** say "Hey Tommy" 50 times at different distances and volumes; target < 5% missed.
- **False triggers:** leave Tommy running overnight with normal background noise
  (TV, music, talking); target < 1 per 8 hours. Detections are logged to
  `logs/turns.jsonl`.
- Tune `--wake-threshold` (default 0.5): higher = fewer false triggers, more misses.
