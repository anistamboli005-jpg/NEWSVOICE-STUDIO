import torch
from pathlib import Path
from safetensors.torch import load_file
from f5_tts.infer.utils_infer import load_model
from f5_tts.model import DiT

BASE = Path("models/IndicF5")
DEVICE = "cpu"

print("1. Creating IndicF5 architecture...")

model = load_model(
    model_cls=DiT,
    model_cfg={
        "dim": 1024,
        "depth": 22,
        "heads": 16,
        "ff_mult": 2,
        "text_dim": 512,
        "conv_layers": 4,
    },
    mel_spec_type="vocos",
    vocab_file=str(BASE / "checkpoints" / "vocab.txt"),
    device=DEVICE,
)

print("2. Loading trained weights...")

state = load_file(
    str(BASE / "model.safetensors"),
    device=DEVICE
)

ema_weights = {}

for key, value in state.items():
    if key.startswith("ema_model._orig_mod."):
        new_key = key.replace("ema_model._orig_mod.", "", 1)
        ema_weights[new_key] = value

print("EMA weights:", len(ema_weights))

result = model.load_state_dict(ema_weights, strict=True)

print("3. Weight loading successful!")
print("Missing keys:", result.missing_keys)
print("Unexpected keys:", result.unexpected_keys)

model.eval()

print("INDICF5 TRAINED MODEL READY")
