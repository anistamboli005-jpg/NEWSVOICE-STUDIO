import inspect
from pathlib import Path
from f5_tts.infer.utils_infer import infer_process, preprocess_ref_audio_text

print("===== INFER PROCESS =====")
print(inspect.signature(infer_process))
print(inspect.getsource(infer_process)[:5000])

print("\n===== REFERENCE AUDIO PREPROCESSOR =====")
print(inspect.signature(preprocess_ref_audio_text))

print("\n===== AVAILABLE AUDIO FILES =====")
for folder in [Path("models/IndicF5"), Path("uploads")]:
    print("\nFolder:", folder)
    if folder.exists():
        files = list(folder.rglob("*.wav")) + list(folder.rglob("*.mp3"))
        for f in files[:20]:
            print(f)
        if not files:
            print("No audio files found")
