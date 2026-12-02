from pathlib import Path
from safetensors import safe_open
from f5_tts.infer.utils_infer import load_vocoder

print("1. Loading Vocos architecture...")

vocoder = load_vocoder(
    vocoder_name="vocos",
    is_local=False,
    device="cpu"
)

print("2. Reading IndicF5 vocoder weights...")

with safe_open(
    "models/IndicF5/model.safetensors",
    framework="pt",
    device="cpu"
) as f:
    weights = {
        key.replace("vocoder.", "", 1): f.get_tensor(key)
        for key in f.keys()
        if key.startswith("vocoder.")
    }

model_keys = vocoder.state_dict()

matches = [key for key in weights if key in model_keys]

print("IndicF5 vocoder weights:", len(weights))
print("Vocos architecture keys:", len(model_keys))
print("Matching keys:", len(matches))
print("Sample matches:", matches[:10])

print("VOCODER INSPECTION COMPLETE")
