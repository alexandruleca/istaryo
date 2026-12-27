"""Writes what the desktop's voice makes of a few phrases, for Ranyar's Kotlin tests (ADR 0650).

Run it in the voice's own Python environment (docs/live-voice.md), with `onnx` added, when the model, its
Python package or a look's voice changes:

    <venv>/bin/python scripts/android_voice_fixture.py <the installed model's folder>

- tokens.json: phrases, and the numbers the Python package turns them into.
- standin/: a model of a few kilobytes with the real one's inputs and outputs, and in standin.json what the
  Python package computes with it. It checks the whole pipeline where the real model (400 MB) is not there.
- speech.json and speech.pcm.gz: two phrases spoken by the real model, 16-bit at 44.1 kHz.
"""
import gzip
import hashlib
import json
import os
import sys
from pathlib import Path

os.environ['ORT_DISABLE_TELEMETRY'] = '1'

import numpy as np
import onnx
from onnx import TensorProto as T, helper as h
from supertonic import TTS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from imprint.supertonic_worker import INPUT_RATE, LANGUAGES, STYLES

OUT = ROOT / 'android/app/src/test/resources/supertonic'
PHRASES = [
    ('Hello.', 'en'), ('Your next meeting starts at 15:30', 'en'), ('It costs 12.50 € (about $13), 40% less!', 'en'),
    ('“Quoted” text – with a dash — and it’s fine…', 'en'), ('Mail bob@example.org , then wait ; ok ?', 'en'),
    ('See e.g., the_notes [today] / a|b #1 → done', 'en'), ('Nice 🎉🎉 work ❤ ☆ © \\ `code` ``x`` ""y""', 'en'),
    ('Two\nlines,\tand   spaces\u00a0here', 'en'), ('Temperature: −5 °C ≈ 23 °F × 2', 'en'), ('naïve café, Ångström, ½ cup', 'en'),
    ('Am găsit două notițe despre copia de siguranță.', 'ro'), ('Știi că în București plouă? Țara întreagă așteaptă!', 'ro'),
    ('Cedile vechi: aşteaptă, ţară', 'ro'), ('Întâlnirea începe la 9:05, nu-i așa', 'ro'),
]


def noise(size: int) -> np.ndarray:
    """Close to a normal distribution and the same in both languages: twelve uniform numbers, less six."""
    values, state = np.zeros(size), 1
    for i in range(size):
        total = 0.0
        for _ in range(12):
            state = (state * 1103515245 + 12345) % 2 ** 31
            total += state / 2 ** 31
        values[i] = total - 6
    return values


def spoken(tts: TTS, phrase: str, look: str, language: str) -> np.ndarray:
    """As imprint/supertonic_worker.py speaks it, but always from the same noise."""
    np.random.randn = lambda *shape: noise(int(np.prod(shape))).reshape(shape)
    waveform, duration = tts.synthesize(phrase, tts.get_voice_style(STYLES[look]), lang=LANGUAGES[language])
    return np.asarray(waveform, dtype='<f4').ravel()[:round(float(duration[0]) * INPUT_RATE)]


def standin(folder: Path) -> None:
    """Four small graphs that use every input, so that a wrong one changes the sound."""
    def save(name, nodes, inputs, output, constants=()):
        info = [h.make_tensor_value_info(n, kind, shape) for n, kind, shape in inputs]
        graph = h.make_graph(nodes, name, info, [h.make_tensor_value_info(*output)],
                             [h.make_tensor(n, kind, [len(v)], v) for n, kind, v in constants])
        model = h.make_model(graph, opset_imports=[h.make_opsetid('', 17)], producer_name='istaryo')
        model.ir_version = 8
        onnx.checker.check_model(model)
        onnx.save(model, folder / 'onnx' / f'{name}.onnx')

    n = h.make_node
    ids, mask = ('text_ids', T.INT64, ['b', 't']), ('text_mask', T.FLOAT, ['b', 1, 't'])
    ttl = ('style_ttl', T.FLOAT, ['b', 50, 256])
    save('duration_predictor', [
        n('Cast', ['text_ids'], ['f'], to=T.FLOAT), n('Squeeze', ['text_mask', 'one'], ['m']), n('Mul', ['f', 'm'], ['fm']),
        n('ReduceMean', ['fm'], ['a'], axes=[1], keepdims=0), n('ReduceMean', ['style_dp'], ['s'], axes=[1, 2], keepdims=0),
        n('Mul', ['a', 'scale'], ['as']), n('Abs', ['s'], ['p']), n('Add', ['as', 'p'], ['duration'])],
        [ids, ('style_dp', T.FLOAT, ['b', 8, 16]), mask], ('duration', T.FLOAT, ['b']),
        [('one', T.INT64, [1]), ('scale', T.FLOAT, [.002])])
    save('text_encoder', [
        n('Cast', ['text_ids'], ['f'], to=T.FLOAT), n('Unsqueeze', ['f', 'one'], ['u']), n('Mul', ['u', 'text_mask'], ['um']),
        n('Mul', ['um', 'scale'], ['x']), n('ReduceMean', ['style_ttl'], ['s'], axes=[1], keepdims=0),
        n('Unsqueeze', ['s', 'two'], ['v']), n('Mul', ['v', 'x'], ['text_emb'])],
        [ids, ttl, mask], ('text_emb', T.FLOAT, ['b', 256, 't']),
        [('one', T.INT64, [1]), ('two', T.INT64, [2]), ('scale', T.FLOAT, [.01])])
    save('vector_estimator', [
        n('Mul', ['text_emb', 'text_mask'], ['e']), n('ReduceMean', ['e'], ['em'], axes=[1, 2], keepdims=1),
        n('ReduceMean', ['style_ttl'], ['sm'], axes=[1, 2], keepdims=1), n('Div', ['current_step', 'total_step'], ['at']),
        n('Unsqueeze', ['at', 'last'], ['at3']), n('Add', ['em', 'sm'], ['es']), n('Add', ['es', 'at3'], ['shift']),
        n('Mul', ['noisy_latent', 'keep'], ['kept']), n('Add', ['kept', 'shift'], ['moved']),
        n('Tanh', ['moved'], ['bent']), n('Mul', ['bent', 'latent_mask'], ['denoised_latent'])],
        [('noisy_latent', T.FLOAT, ['b', 144, 'l']), ('text_emb', T.FLOAT, ['b', 256, 't']), ttl,
         ('latent_mask', T.FLOAT, ['b', 1, 'l']), mask, ('current_step', T.FLOAT, ['b']), ('total_step', T.FLOAT, ['b'])],
        ('denoised_latent', T.FLOAT, ['b', 144, 'l']), [('last', T.INT64, [1, 2]), ('keep', T.FLOAT, [.9])])
    save('vocoder', [
        n('Slice', ['latent', 'from', 'to', 'axis'], ['part']), n('Transpose', ['part'], ['turned'], perm=[0, 2, 1]),
        n('Tile', ['turned', 'times'], ['long']), n('Reshape', ['long', 'flat'], ['wav_tts'])],
        [('latent', T.FLOAT, ['b', 144, 'l'])], ('wav_tts', T.FLOAT, ['b', 's']),
        [('from', T.INT64, [0]), ('to', T.INT64, [128]), ('axis', T.INT64, [1]), ('times', T.INT64, [1, 1, 24]),
         ('flat', T.INT64, [0, -1])])


def main() -> None:
    model = Path(sys.argv[1]).resolve()
    tts = TTS(model_dir=model, auto_download=False, intra_op_num_threads=4, inter_op_num_threads=1)
    reader = tts.model.text_processor
    tokens = [{'text': text, 'language': language, 'tokens': reader([text], language)[0][0].tolist()} for text, language in PHRASES]
    used = {char: number for number, char in enumerate(reader.indexer) if char != -1}
    known = {number: char for char, number in used.items() if char in {t for row in tokens for t in row['tokens']}}
    (OUT / 'tokens.json').write_text(json.dumps({'known': known, 'phrases': tokens}, ensure_ascii=False) + '\n', encoding='utf-8')

    small = OUT / 'standin'
    (small / 'onnx').mkdir(parents=True, exist_ok=True)
    (small / 'voice_styles').mkdir(exist_ok=True)
    standin(small)
    numbers = [known.get(i, -1) for i in range(max(known) + 1)]
    (small / 'onnx/unicode_indexer.json').write_text(json.dumps(numbers, separators=(',', ':')) + '\n')
    (small / 'onnx/tts.json').write_text(json.dumps({
        'ae': {'sample_rate': 44100, 'base_chunk_size': 512}, 'ttl': {'chunk_compress_factor': 6, 'latent_dim': 24}}) + '\n')
    for look, seed in (('echo', 1), ('iris', 2)):
        ttl, dp = ([[[(((i * 7 + j * 3) * seed) % 11 - 5) / 20 for j in range(b)] for i in range(a)]] for a, b in ((50, 256), (8, 16)))
        (small / f'voice_styles/{STYLES[look]}.json').write_text(json.dumps({
            'style_ttl': {'dims': [1, 50, 256], 'data': ttl}, 'style_dp': {'dims': [1, 8, 16], 'data': dp}}, separators=(',', ':')) + '\n')
    tiny = TTS(model_dir=small, auto_download=False, intra_op_num_threads=1, inter_op_num_threads=1)
    rows = []
    for phrase, look, language in ((PHRASES[0][0], 'echo', 'en'), (PHRASES[10][0], 'iris', 'ro')):
        sound = spoken(tiny, phrase, look, language)
        rows.append({'text': phrase, 'look': look, 'language': language, 'samples': len(sound),
                     'every997th': [round(float(x), 7) for x in sound[::997]]})
    (OUT / 'standin.json').write_text(json.dumps(rows, ensure_ascii=False) + '\n', encoding='utf-8')

    rows, pcm = [], b''
    for phrase, look, language in (('Hello.', 'echo', 'en'), ('Bună ziua!', 'iris', 'ro')):
        sound = spoken(tts, phrase, look, language)
        rows.append({'text': phrase, 'look': look, 'language': language, 'samples': len(sound)})
        pcm += np.rint(sound * 32767).astype('<i2').tobytes()
    (OUT / 'speech.json').write_text(json.dumps(rows, ensure_ascii=False) + '\n', encoding='utf-8')
    (OUT / 'speech.pcm.gz').write_bytes(gzip.compress(pcm, 9, mtime=0))
    for path in sorted(p for p in OUT.rglob('*') if p.is_file()):
        print(f'{path.stat().st_size:8,} {hashlib.sha256(path.read_bytes()).hexdigest()[:12]} {path.relative_to(OUT)}')


if __name__ == '__main__':
    main()
