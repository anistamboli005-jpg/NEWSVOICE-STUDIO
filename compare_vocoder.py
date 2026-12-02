from safetensors import safe_open
from f5_tts.infer.utils_infer import load_vocoder

vocoder = load_vocoder(
    vocoder_name="vocos",
    is_local=False,
    device="cpu"
)

print("\n===== INDICF5 VOCODER KEYS =====")

with safe_open("models/IndicF5/model.safetensors", framework="pt", device="cpu") as f:
    keys = [k for k in f.keys() if k.startswith("vocoder.")]
    for k in keys[:25]:
        print(k)

print("\n===== VOCOS MODEL KEYS =====")

for k in list(vocoder.state_dict().keys())[:25]:
    print(k)

print("\n===== VOCODER COMPARISON COMPLETE =====")
