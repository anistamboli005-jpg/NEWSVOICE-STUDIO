
import threading
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torchaudio
from safetensors.torch import load_file

from f5_tts.model import DiT


BASE = Path(__file__).resolve().parent
MODEL_DIR = BASE / "models" / "IndicF5"

WEIGHTS = MODEL_DIR / "model.safetensors"
VOCAB = MODEL_DIR / "checkpoints" / "vocab.txt"
REFERENCE = MODEL_DIR / "prompts" / "MAR_F_HAPPY_NORMALIZED.wav"

REF_TEXT = "भावांनो, देशात पेट्रोलचे दर घसरलेत वाटतंय… फुल्ल करून टाक टाकी!"

DEVICE = "cpu"

_model = None
_vocoder = None

_model_lock = threading.Lock()
_generation_lock = threading.Lock()


def load_audio_with_soundfile(path, *args, **kwargs):
    audio, sr = sf.read(
        path,
        dtype="float32",
        always_2d=True
    )
    waveform = torch.from_numpy(audio.T.copy())
    return waveform, sr


torchaudio.load = load_audio_with_soundfile


def load_engine():
    global _model, _vocoder

    if _model is not None and _vocoder is not None:
        return _model, _vocoder

    with _model_lock:
        if _model is not None and _vocoder is not None:
            return _model, _vocoder

        for path in [WEIGHTS, VOCAB, REFERENCE]:
            if not path.exists():
                raise FileNotFoundError(f"Missing model file: {path}")

        torch.set_num_threads(4)

        from f5_tts.infer.utils_infer import (
            load_model,
            load_vocoder,
            infer_process,
        )

        model = load_model(
            DiT,
            dict(
                dim=1024,
                depth=22,
                heads=16,
                ff_mult=2,
                text_dim=512,
                conv_layers=4,
            ),
            mel_spec_type="vocos",
            vocab_file=str(VOCAB),
            device=DEVICE,
        )

        state = load_file(str(WEIGHTS), device=DEVICE)

        ema = {
            key.replace("ema_model._orig_mod.", "", 1): value
            for key, value in state.items()
            if key.startswith("ema_model._orig_mod.")
        }

        model.load_state_dict(ema, strict=True)
        model.eval()

        vocoder = load_vocoder(
            vocoder_name="vocos",
            is_local=False,
            device=DEVICE,
        )

        vocoder_weights = {
            key.replace("vocoder._orig_mod.", "", 1): value
            for key, value in state.items()
            if key.startswith("vocoder._orig_mod.")
        }

        vocoder.load_state_dict(vocoder_weights, strict=True)
        vocoder.eval()

        _model = model
        _vocoder = vocoder

        return _model, _vocoder


def generate_audio(script, output_path):
    script = script.strip()

    if not script:
        raise ValueError("Script cannot be empty.")

    if len(script) > 1000:
        raise ValueError("Maximum script length is 1000 characters.")

    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with _generation_lock:
        model, vocoder = load_engine()

        from f5_tts.infer.utils_infer import infer_process

        result = infer_process(
            str(REFERENCE),
            REF_TEXT,
            script,
            model,
            vocoder,
            mel_spec_type="vocos",
            nfe_step=16,
            speed=1.0,
            device=DEVICE,
        )

        audio, sample_rate = result[0], result[1]

        sf.write(
            str(output_path),
            np.asarray(audio, dtype=np.float32),
            sample_rate
        )

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError("Audio generation failed.")

    return output_path
