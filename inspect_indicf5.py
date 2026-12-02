import torch
from pathlib import Path
from safetensors import safe_open
from f5_tts.infer.utils_infer import load_model

p = Path("models/IndicF5")

model_cfg = dict(
    dim=1024,
    depth=22,
    heads=16,
    ff_mult=2,
    text_dim=512,
    conv_layers=4
)

print("Creating IndicF5 model structure...")
model = load_model(
    model_cls=__import__("f5_tts.model", fromlist=["DiT"]).DiT,
    model_cfg=model_cfg,
    mel_spec_type="vocos",
    vocab_file=str(p / "checkpoints" / "vocab.txt"),
    device="cpu"
)

model_keys = model.state_dict()
print("MODEL KEY COUNT:", len(model_keys))

with safe_open(str(p / "model.safetensors"), framework="pt", device="cpu") as f:
    weights = list(f.keys())

normalized = [
    k.replace("ema_model._orig_mod.", "")
    for k in weights if k.startswith("ema_model.")
]

matches = [k for k in normalized if k in model_keys]

print("WEIGHT EMA KEYS:", len(normalized))
print("MATCHING KEYS:", len(matches))
print("MODEL MATCH SAMPLE:", matches[:10])
print("STRUCTURE CHECK COMPLETE")
