"""Locate LiveTrans's Whisper model before any Python dependencies are installed.

Apple silicon runs Whisper large-v3 on MLX (GPU). MLX has no Intel build, so Intel Macs (v0.4.9) run Whisper small
through CTranslate2 (faster-whisper) on the CPU: large-v3 is ~6x the compute and would fall behind every sentence.
LIVETRANS_ARCH overrides the detected architecture for tests only.
"""
import json
import os
from pathlib import Path
import platform
import re

ARCH = os.environ.get('LIVETRANS_ARCH') or platform.machine()
INTEL = ARCH == 'x86_64'

MLX_MODEL = 'mlx-community/whisper-large-v3-mlx'
CT2_MODEL = 'Systran/faster-whisper-small'
KNOWN_MODELS = (MLX_MODEL, CT2_MODEL)

if INTEL:
    BACKEND = 'ctranslate2'
    MODEL = CT2_MODEL
    MODEL_LABEL = 'Whisper small'
    MODEL_WEIGHTS = 'model.bin'
    WEIGHTS_SIZE = 483_546_902
    MODEL_EXTRAS = ('tokenizer.json', 'vocabulary.txt')
else:
    BACKEND = 'mlx'
    MODEL = MLX_MODEL
    MODEL_LABEL = 'Whisper large-v3'
    MODEL_WEIGHTS = 'weights.npz'
    WEIGHTS_SIZE = 3_083_520_416
    MODEL_EXTRAS = ()
MODEL_CONFIG = 'config.json'
MODEL_FILES = (MODEL_CONFIG, *MODEL_EXTRAS, MODEL_WEIGHTS)


def hub_cache():
    default = os.path.join(os.environ.get('XDG_CACHE_HOME', str(Path.home() / '.cache')), 'huggingface')
    home = os.path.expandvars(os.path.expanduser(os.environ.get('HF_HOME', default)))
    legacy = os.environ.get('HUGGINGFACE_HUB_CACHE', os.path.join(home, 'hub'))
    return Path(os.path.expandvars(os.path.expanduser(os.environ.get('HF_HUB_CACHE', legacy))))


def repo_dir(model=MODEL):
    return 'models--' + model.replace('/', '--')


def valid_config(folder):
    try:
        config = json.loads((folder / MODEL_CONFIG).read_text())
        return isinstance(config, dict) and bool(config) and all(
            (folder / name).is_file() and (folder / name).stat().st_size > 0 for name in MODEL_EXTRAS)
    except (OSError, ValueError):
        return False


def complete(folder):
    weights = folder / MODEL_WEIGHTS
    try:
        return valid_config(folder) and weights.is_file() and weights.stat().st_size == WEIGHTS_SIZE
    except OSError:
        return False


def cached_model():
    repo = hub_cache() / repo_dir()
    try:
        revision = (repo / 'refs' / 'main').read_text().strip()
    except (OSError, ValueError):
        return None
    if re.fullmatch(r'[0-9a-f]{40}', revision):
        folder = repo / 'snapshots' / revision
        if complete(folder):
            return folder
    return None


if __name__ == '__main__':
    raise SystemExit(0 if cached_model() else 1)
