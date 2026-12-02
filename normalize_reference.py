import soundfile as sf
import numpy as np

source = "models/IndicF5/prompts/MAR_F_HAPPY_00001.wav"
target = "models/IndicF5/prompts/MAR_F_HAPPY_NORMALIZED.wav"

audio, sr = sf.read(source, dtype="float32")

peak = np.max(np.abs(audio))
if peak > 0:
    audio = audio * (0.85 / peak)

sf.write(target, audio, sr)

print("NORMALIZED REFERENCE CREATED")
print("File:", target)
print("Sample Rate:", sr)
print("Peak:", np.max(np.abs(audio)))
