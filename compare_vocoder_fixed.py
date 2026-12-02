from safetensors import safe_open
from f5_tts.infer.utils_infer import load_vocoder

vocoder = load_vocoder(
    vocoder_name="vocos",
    is_local=False,
    device="cpu"
)

model_keys = vocoder.state_dict()

with safe_open("models/IndicF5/model.safetensors", framework="pt", device="cpu") as f:
    weights = {
        k.replace("vocoder._orig_mod.", "", 1): f.get_tensor(k)
        for k in f.keys()
        if k.startswith("vocoder._orig_mod.")
    }

matches = [k for k in weights if k in model_keys]

shape_matches = [
    k for k in matches
    if weights[k].shape == model_keys[k].shape
]

print("IndicF5 weights:", len(weights))
print("Vocos keys:", len(model_keys))
print("Matching names:", len(matches))
print("Matching shapes:", len(shape_matches))
print("Unmatched:", len(weights) - len(matches))
print("Shape mismatches:", len(matches) - len(shape_matches))
print("SAMPLE:", shape_matches[:10])
print("VOCODER CHECK COMPLETE")
