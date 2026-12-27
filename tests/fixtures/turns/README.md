# Speech for the turn tests

`finished.wav` is a whole sentence and `unfinished.wav` the same sentence cut after "the", each with 200 ms of quiet after it (16 kHz mono PCM16).
They are cut from utterance 8297-275155-0003 of [LibriSpeech](https://www.openslr.org/12) dev-clean, by Vassil Panayotov and others, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), raised to a peak of 0.5.

`expected.json` holds what [`imprint/turns.py`](../../../imprint/turns.py) makes of them, for a test here and for a port to another language:

- `features`: some of Smart Turn's input values, each as `[mel band, frame, value]`, and the `mean` of all of them.
- `silero`: Silero's probability of speech for each step of 512 samples, from a new state.
- `done`: Smart Turn's answer for the whole file, by model file.
