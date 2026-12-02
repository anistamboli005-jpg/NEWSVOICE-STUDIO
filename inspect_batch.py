import inspect
from f5_tts.infer.utils_infer import infer_batch_process, load_vocoder

print("===== INFER BATCH PROCESS =====")
print(inspect.signature(infer_batch_process))
print(inspect.getsource(infer_batch_process)[-3500:])

print("\n===== VOCODER LOADER =====")
print(inspect.signature(load_vocoder))
