import torch
import numpy as np
import soundfile as sf
from pathlib import Path
from safetensors.torch import load_file

from f5_tts.model import DiT
import torchaudio

# Use SoundFile instead of TorchCodec for reading reference audio
def load_audio_with_soundfile(path, *args, **kwargs):
    audio, sr = sf.read(path, dtype="float32", always_2d=True)
    waveform = torch.from_numpy(audio.T.copy())
    return waveform, sr

torchaudio.load = load_audio_with_soundfile
import torchaudio

# Use SoundFile instead of TorchCodec for reading reference audio
def load_audio_with_soundfile(path, *args, **kwargs):
    audio, sr = sf.read(path, dtype="float32", always_2d=True)
    waveform = torch.from_numpy(audio.T.copy())
    return waveform, sr

torchaudio.load = load_audio_with_soundfile
from f5_tts.infer.utils_infer import (
    load_model,
    load_vocoder,
    infer_process,
)

BASE = Path("models/IndicF5")
WEIGHTS = BASE / "model.safetensors"
VOCAB = BASE / "checkpoints/vocab.txt"
REFERENCE = BASE / "prompts/MAR_F_HAPPY_NORMALIZED.wav"
OUTPUT = Path("generated/marathi_test.wav")

DEVICE = "cpu"
torch.set_num_threads(4)
torch.set_num_interop_threads(2)

REF_TEXT = "भावांनो, देशात पेट्रोलचे दर घसरलेत वाटतंय… फुल्ल करून टाक टाकी!"
GEN_TEXT = "नमस्कार! आजच्या महत्त्वाच्या बातम्यांमध्ये आपले स्वागत आहे. देशातील पेट्रोल आणि डिझेलच्या दरांबाबत मोठी बातमी समोर आली आहे."

def main():
    print("\n[1/5] Checking files...")
    for p in [WEIGHTS, VOCAB, REFERENCE]:
        if not p.exists():
            raise FileNotFoundError(f"Missing file: {p}")
    print("All required files found.")

    print("\n[2/5] Building IndicF5 architecture...")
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

    print("\n[3/5] Loading IndicF5 trained EMA weights...")
    state = load_file(str(WEIGHTS), device=DEVICE)
    ema = {
        k.replace("ema_model._orig_mod.", "", 1): v
        for k, v in state.items()
        if k.startswith("ema_model._orig_mod.")
    }
    model.load_state_dict(ema, strict=True)
    model.eval()
    print("EMA weights loaded:", len(ema))

    print("\n[4/5] Loading and patching IndicF5 vocoder...")
    vocoder = load_vocoder(
        vocoder_name="vocos",
        is_local=False,
        device=DEVICE,
    )
    vocoder_weights = {
        k.replace("vocoder._orig_mod.", "", 1): v
        for k, v in state.items()
        if k.startswith("vocoder._orig_mod.")
    }
    vocoder.load_state_dict(vocoder_weights, strict=True)
    vocoder.eval()
    print("Vocoder weights loaded:", len(vocoder_weights))

    print("\n[5/5] Generating Marathi audio...")
    result = infer_process(
        str(REFERENCE),
        REF_TEXT,
        GEN_TEXT,
        model,
        vocoder,
        mel_spec_type="vocos",
        nfe_step=16,
        speed=1.0,
        device=DEVICE,
    )

    audio, sample_rate = result[0], result[1]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(OUTPUT), np.asarray(audio, dtype=np.float32), sample_rate)

    print("\nSUCCESS! AUDIO GENERATED")
    print("File:", OUTPUT)
    print("Sample rate:", sample_rate)
    print("Duration:", len(audio) / sample_rate, "seconds")

if __name__ == "__main__":
    main()






