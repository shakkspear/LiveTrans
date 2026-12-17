"""Download the Whisper model used by LiveTrans and verify it before installation."""
import fcntl
import hashlib
import logging
from pathlib import Path
import re
import time

from huggingface_hub import get_hf_file_metadata, hf_hub_url, snapshot_download
from huggingface_hub.file_download import http_get
from huggingface_hub.utils import enable_progress_bars

from i18n import tr
from model_cache import (INTEL, MODEL, MODEL_CONFIG, MODEL_EXTRAS, MODEL_WEIGHTS, WEIGHTS_SIZE, cached_model, complete,
                         hub_cache, valid_config)


def download_weights(folder):
    if complete(folder):
        return
    # Hub 2.4 removes its temporary downloads on failure. Keep our own partial,
    # keyed by the Hub's SHA-256 ETag, and use its HTTP Range downloader.
    repo = folder.parent.parent
    with (repo / '.livetrans-weights.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if complete(folder):
            return
        metadata = get_hf_file_metadata(hf_hub_url(MODEL, MODEL_WEIGHTS, revision=folder.name), token=False)
        digest = metadata.etag or ''
        if metadata.size != WEIGHTS_SIZE or not re.fullmatch(r'[0-9a-f]{64}', digest):
            raise ValueError(tr('model_incomplete'))
        partial = repo / f'.livetrans-{digest}.incomplete'
        with partial.open('a+b') as stream:
            http_get(metadata.location, stream, resume_size=stream.tell(),
                     expected_size=metadata.size, displayed_filename=MODEL_WEIGHTS)
            stream.seek(0)
            if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                partial.unlink()
                raise ValueError(tr('model_incomplete'))
        partial.replace(folder / MODEL_WEIGHTS)


def prepare():
    folder = cached_model()
    if folder is not None:
        print(tr('model_cached'), flush=True)
        return folder
    print(tr('model_download_intel' if INTEL else 'model_download'), flush=True)
    print(tr('model_progress'), flush=True)
    enable_progress_bars()
    for attempt in range(1, 4):
        try:
            folder = Path(snapshot_download(MODEL, cache_dir=hub_cache(), allow_patterns=[MODEL_CONFIG, *MODEL_EXTRAS],
                                           token=False))
            if not valid_config(folder):
                raise ValueError(tr('model_incomplete'))
            download_weights(folder)
        except Exception:
            # HTTP errors can include signed URLs or other credentials.
            if attempt == 3:
                raise SystemExit(tr('model_download_failed')) from None
            delay = 2 * attempt
            print(tr('model_download_retry', attempt=attempt, total=3, seconds=delay), flush=True)
            time.sleep(delay)
        else:
            print(tr('model_ready'), flush=True)
            return folder


if __name__ == '__main__':
    # Report only localized progress and errors, including when Hub debug logging is configured.
    logging.disable(logging.CRITICAL)
    prepare()
