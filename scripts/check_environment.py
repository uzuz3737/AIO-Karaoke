import importlib.util
import os
import shutil
import sys
from pathlib import Path

from local_tools import configure

configure(Path(__file__).resolve().parents[1])
print(f"Python: {sys.version.split()[0]}")
print(f"FFmpeg: {'available' if shutil.which('ffmpeg') else 'not found'}")
print(f"FFprobe: {'available' if shutil.which('ffprobe') else 'not found'}")
if importlib.util.find_spec("torch") is None:
    print("PyTorch: not installed; ML processing is not available yet")
else:
    import torch

    print(f"PyTorch: {torch.__version__}")
    print(f"CUDA: {'available' if torch.cuda.is_available() else 'not available; CPU fallback'}")
if importlib.util.find_spec("mel_band_roformer") is None:
    print("MelBand RoFormer: not installed; run karaoke.py install --ml for native separation")
else:
    print("MelBand RoFormer: installed")
cache = Path(os.environ["MELBAND_MODELS_DIR"]) / "melband-roformer-kim-vocals" / "MelBandRoformer.ckpt"
print(f"Default checkpoint cached: {'yes' if cache.is_file() else 'no (first real inference downloads it)'}")
