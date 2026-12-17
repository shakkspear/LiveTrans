"""LiveTrans-owned storage and narrowly scoped cleanup."""
from datetime import datetime
import fcntl
import os
from pathlib import Path
import re
import shutil
import stat
import time

from model_cache import hub_cache, repo_dir

MAIN_BUNDLE = "local.livetrans.launcher"  # Both old and current app display names use this identifier.
BUNDLE_IDS = (MAIN_BUNDLE, "cn.livetrans.overlay", "local.livetrans.apple-asr", "local.livetrans.audio")
INSTALL_CACHE = "uv-cache"
LOG = re.compile(r"\d{4}-\d{2}-\d{2}_\d{4}_[^/]*\.log")
TEMP_MARKDOWN = re.compile(r"\d{4}-\d{2}-\d{2}_\d{4}_[^/]*\.md\.tmp-[0-9a-f]{32}")
DAY = 24 * 3600


def model_path():
    return hub_cache() / repo_dir()


def children(root):
    try:
        return list(root.iterdir())
    except OSError:
        return []


def size(root, skip=None, *, linked_files=()):
    return file_sizes([root], skip, linked_files=linked_files)


def file_sizes(pending, skip=None, *, linked_files=(), recurse=True):
    total, seen = 0, set()
    while pending:
        path = pending.pop()
        if skip and skip(path):
            continue
        try:
            info = path.lstat()
            if linked_files and stat.S_ISLNK(info.st_mode):
                target = path.resolve(strict=True)
                if not any(folder in target.parents for folder in linked_files):
                    continue
                info = target.stat()
                if not stat.S_ISREG(info.st_mode):
                    continue
        except (OSError, RuntimeError):
            continue
        if stat.S_ISDIR(info.st_mode):
            if recurse:
                pending.extend(children(path))
        elif stat.S_ISREG(info.st_mode) and (info.st_dev, info.st_ino) not in seen:
            seen.add((info.st_dev, info.st_ino))
            total += info.st_size
    return total


def usage(install, archive):
    install, archive = install.resolve(), archive.resolve()
    cache = install / INSTALL_CACHE
    model = model_path().resolve()

    def is_log(path):
        return path.parent == archive and LOG.fullmatch(path.name) is not None

    return {
        "install": size(install, skip=lambda path: path == cache or archive != install and path == archive),
        "cache": size(cache),
        # HF may link snapshots via this repository's blobs to the hub-wide blobs store.
        # Count each referenced file once, without traversing the shared store or linked directories.
        "model": size(model, linked_files=(model, (model.parent / "blobs").resolve())),
        "diagnostics": file_sizes([path for path in children(archive) if is_log(path)], recurse=False),
        "records": size(archive, skip=lambda path: is_log(path) or (
            path.parent == archive and TEMP_MARKDOWN.fullmatch(path.name))),
    }


def remove_tree(path, protected=()):
    if path != path.resolve() or not path.is_dir():
        return False
    if any(path == folder or path in folder.parents for folder in (Path(p).resolve() for p in protected)):
        return False
    shutil.rmtree(path)
    return True


def clean_install_cache(install, archive):
    return remove_tree(install / INSTALL_CACHE, (archive, model_path()))


def clean_diagnostics(archive, cutoff=None):
    removed = 0
    for path in children(archive):
        if not LOG.fullmatch(path.name):
            continue
        journal = path.with_suffix(".jsonl")
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or cutoff is not None and info.st_mtime >= cutoff:
                continue
            if journal.exists():
                with journal.open("rb") as original:
                    fcntl.flock(original, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    path.unlink()
            else:
                path.unlink()
            removed += 1
        except OSError:
            continue
    return removed


def clean_bundle_data(library, archive, *, uninstall=False):
    # The display name changed in v0.4.1, but the bundle ID did not. During upgrades,
    # clear disposable caches only. Website data is also removed on explicit uninstall.
    folders = ("Caches", "WebKit", "HTTPStorages") if uninstall else ("Caches",)
    for name in folders:
        for identifier in BUNDLE_IDS:
            try:
                remove_tree(library / name / identifier, (archive, model_path()))
            except OSError:
                continue


def daily_cleanup(install, archive, now=None):
    now = time.time() if now is None else now
    today = datetime.fromtimestamp(now).date().isoformat()
    stamp = install / ".last-storage-cleanup"
    with os.fdopen(os.open(stamp, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "r+") as state:
        fcntl.flock(state, fcntl.LOCK_EX)
        if state.read().strip() == today:
            return False
        cutoff = now - 30 * DAY
        clean_diagnostics(archive, cutoff)
        temporary = [install / "uv-install.sh"]
        temporary.extend(p for p in children(archive) if TEMP_MARKDOWN.fullmatch(p.name))
        for path in temporary:
            try:
                info = path.lstat()
                if stat.S_ISREG(info.st_mode) and info.st_mtime < cutoff:
                    path.unlink()
            except OSError:
                continue
        # Abandoned generated overlay bundles are local build artifacts.
        generated = install / "overlay" / ".build"
        for path in children(generated):
            if not re.fullmatch(r"previousBundle-\d+", path.name):
                continue
            try:
                if path.lstat().st_mtime < cutoff:
                    remove_tree(path, (archive, model_path()))
            except OSError:
                continue
        state.seek(0)
        state.write(today)
        state.truncate()
        return True
