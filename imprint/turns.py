"""When the person speaks, and when they are done (ADR 0657).

In hands-free, Echo's page opens a turn by its loudness and sends the sound of it here while
it lasts. Silero (shipped inside faster-whisper) says until when somebody
spoke. After a moment of quiet Smart Turn, an optional download, hears the turn
so far and says whether the person sounds done, which sets how much quiet ends
the turn. The page decides, and falls back to loudness alone without answers.

Sound stays in memory. Nothing is loaded on import.
"""
from __future__ import annotations

import base64
import binascii
import io
import sys
import threading
import wave

import httpx

from .audio_ingest import ModelSpec, ensure_model, model_root

SETTING = "voice.wait_when_unfinished"
RATE = 16000
# The full-precision weights: the makers' int8 file of 9 MB takes unfinished turns for finished ones more often (ADR 0657).
FILE = "smart-turn-v3.2-gpu.onnx"
MODEL = ModelSpec("pipecat-ai/smart-turn-v3", "f766f81d3cfdf7737ac64aad813d91bbfd56bf93", {
    FILE: (32411198, "ab8dc64b88713f90b571c15b714bd1330e6c883cad8763dacf65c9376dc539be")})
CHUNK_TEXT = 4 * ((44 + 2 * RATE + 2) // 3)  # at most a second of sound in one message

WINDOW, CONTEXT = 512, 64  # Silero's step, and the samples before it that it also gets
SPEECH, QUIET = .4, .25    # above, somebody starts to speak; below, they have stopped
SPOKEN_MS = 96             # less speech than this in a whole turn is a noise
ASK_MS = 160               # the quiet after which Smart Turn hears the turn
TURN_SECONDS = 8           # what it hears of it
# Milliseconds of quiet that end a turn: while nothing was said yet, without Smart
# Turn, and with its probability of being done from the highest down.
UNSPOKEN_MS, PLAIN_MS = 900, 600
WAITS = ((.9, 400), (.5, 1000), (0., 2000))


_starting = threading.Lock()
_downloading = False
_state = ""  # the download's percentage, or why the last one failed


def enabled() -> bool:
    from .config_schema import resolve
    return bool(resolve(SETTING)[0])


def installed() -> bool:
    return (model_root(MODEL) / FILE).is_file()


def install_if_enabled(*, wait: bool = False) -> None:
    """Download Smart Turn when the setting is on and its file is missing, in a
    daemon thread unless ``wait``. ``status`` reports it (as for ADR 0472)."""
    global _downloading, _state
    with _starting:
        if _downloading or not enabled() or installed():
            return
        _downloading, _state = True, ""

    def progress(stage, done=0, total=0, unit="bytes"):
        global _state
        if total:
            _state = f" ({done * 100 // total}%)"

    def run():
        global _downloading, _state
        failure = ""
        try:
            ensure_model(MODEL, progress=progress)
        except httpx.HTTPError:
            failure = "Could not download Smart Turn from Hugging Face. Check the connection and turn it on again."
        except Exception as error:  # noqa: BLE001 - the setting says why
            failure = f"Could not install Smart Turn. {type(error).__name__}: {error}"
        with _starting:
            _downloading, _state = False, failure

    if wait:
        run()
    else:
        threading.Thread(target=run, name="install-smart-turn", daemon=True).start()


def status() -> tuple[str, bool]:
    """Why Smart Turn is not in use yet, empty once its file is here, and
    whether it is downloading now."""
    if _downloading:
        return f"Downloading Smart Turn{_state}.", True
    return ("", False) if installed() else (_state or "Smart Turn is not downloaded yet.", False)


def wait_ms(done: float) -> int:
    """How much quiet ends a turn that sounds done with this probability."""
    return next(wait for least, wait in WAITS if done >= least)


def samples(encoded: str):
    """A base64 mono PCM16 16 kHz WAV as float32 samples, or ValueError."""
    import numpy as np
    try:
        with wave.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as reader:
            if reader.getnchannels() != 1 or reader.getsampwidth() != 2 or reader.getframerate() != RATE:
                raise ValueError("Use mono PCM16 WAV at 16 kHz.")
            return np.frombuffer(reader.readframes(RATE), dtype="<i2").astype(np.float32) / 32768
    except (wave.Error, EOFError, binascii.Error) as error:
        raise ValueError("Invalid WAV audio.") from error


def features(audio):
    """Smart Turn's input: the last 8 s with zeros before a shorter turn, brought to mean 0 and variance 1, as
    Whisper's 80 log-mel bands. Without BLAS, whose threads would take every core for each pause."""
    import numpy as np
    from faster_whisper.feature_extractor import FeatureExtractor
    size = TURN_SECONDS * RATE
    audio = np.asarray(audio[-size:], dtype=np.float32)
    audio = np.pad(audio, (size - len(audio), 0))
    audio = (audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)
    window = np.hanning(401)[:-1].astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(audio, 200, mode="reflect"), 400)[::160][:size // 160]
    power = np.abs(np.fft.rfft(frames * window, axis=1)).astype(np.float32) ** 2
    mel = np.einsum("mf,tf->mt", FeatureExtractor.get_mel_filters(RATE, 400, 80).astype(np.float32), power)
    log = np.log10(np.maximum(mel, 1e-10))
    return ((np.maximum(log, log.max() - 8) + 4) / 4)[None].astype(np.float32)


class Models:
    """One Silero and one Smart Turn on one thread each, loaded with the first turn."""
    def __init__(self):
        self.lock = threading.Lock()
        self.vad = self.turn = None
        self.broken = False

    def load(self, unfinished: bool) -> None:
        """Smart Turn too when ``unfinished`` and its file is here and whole."""
        with self.lock:
            if self.vad is None:
                from faster_whisper.vad import get_vad_model
                self.vad = get_vad_model().session
            if not unfinished or self.turn is not None or self.broken or not installed():
                return
            try:
                import onnxruntime
                options = onnxruntime.SessionOptions()
                options.intra_op_num_threads = options.inter_op_num_threads = 1
                root = ensure_model(MODEL, progress=lambda *a, **kw: None, download=False)
                self.turn = onnxruntime.InferenceSession(str(root / FILE), options, providers=["CPUExecutionProvider"])
            except Exception as error:  # noqa: BLE001 - Silero alone still works
                self.broken = True
                print(f"[imprint] Smart Turn does not load, so a pause can end a question: {error}", file=sys.stderr)

    def done(self, audio) -> float:
        return float(self.turn.run(None, {"input_features": features(audio)})[0].reshape(-1)[0])


class Turn:
    """One turn as it is spoken. ``feed`` takes its next sound and answers with the milliseconds of quiet so far, how
    many end it, and whether anything was said. Silero goes on from where the turn ``after`` which this one comes left
    it: started anew each time, it takes music and knocks for speech several times as often (ADR 0657)."""
    def __init__(self, models: Models, unfinished: bool = False, after: "Turn | None" = None):
        import numpy as np
        self.models, self.unfinished = models, unfinished
        self.audio = np.empty(0, np.float32)
        self.rest = np.empty(0, np.float32)
        self.context = np.zeros(CONTEXT, np.float32)
        self.h, self.c = (after.h, after.c) if after else (np.zeros((1, 1, 128), np.float32),) * 2
        self.quiet = self.spoken = 0  # Silero steps
        self.wait = UNSPOKEN_MS

    def feed(self, audio) -> dict:
        import numpy as np
        self.audio = np.concatenate([self.audio, audio])[-TURN_SECONDS * RATE:]
        audio = np.concatenate([self.rest, audio])
        steps = len(audio) // WINDOW
        self.rest = audio[steps * WINDOW:]
        for step in audio[:steps * WINDOW].reshape(steps, WINDOW):
            out, self.h, self.c = self.models.vad.run(
                None, {"input": np.concatenate([self.context, step])[None], "h": self.h, "c": self.c})
            self.context = step[-CONTEXT:]
            self.hear(float(out.reshape(-1)[0]))
        quiet = self.quiet * WINDOW * 1000 // RATE
        if self.unfinished and self.models.turn is not None and self.wait == PLAIN_MS and quiet >= ASK_MS:
            self.wait = wait_ms(self.models.done(self.audio))
        return {"quiet": quiet, "wait": self.wait, "said": self.said}

    @property
    def said(self) -> bool:
        return self.spoken * WINDOW * 1000 >= SPOKEN_MS * RATE

    def hear(self, speech: float) -> None:
        if speech > (SPEECH if self.quiet else QUIET):
            self.quiet, self.wait = 0, PLAIN_MS if self.said else UNSPOKEN_MS
        else:
            self.quiet += 1
        self.spoken += speech > SPEECH
