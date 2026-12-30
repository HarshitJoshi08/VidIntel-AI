"""Recover only marked post-decode stages in trusted local storage."""

import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

import portalocker

from .media_files import check_handle, media_stat

MARKER = ".vidintel-decoded-v1"
LOCK = portalocker.LOCK_EX | portalocker.LOCK_NB


@contextmanager
def decoded_stage(stage: Path):
    """Only a hard exit while validating leaves a nonempty unlocked marker."""
    marker = stage / MARKER
    with marker.open("xb") as lease:
        try:
            portalocker.lock(lease, LOCK)
        except portalocker.exceptions.LockException:
            raise OSError("Preview lock unavailable") from None
        try:
            lease.write(stage.name.encode("ascii"))
            lease.flush()
            yield
        finally:
            lease.truncate(0)
    marker.unlink()


def _plain(path):
    info = path.lstat()
    return not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def _recover(stage: Path):
    original = stage.lstat()
    if not stat.S_ISDIR(original.st_mode) or not _plain(stage) or stage.resolve(True) != stage:
        return
    marker = stage / MARKER
    expected = media_stat(marker)
    if not _plain(marker) or expected.st_size != len(stage.name):
        return
    with marker.open("r+b") as lease:
        portalocker.lock(lease, LOCK)
        check_handle(expected, os.fstat(lease.fileno()))
        if lease.read(128) != stage.name.encode("ascii"):
            return
        files = []
        for child in stage.iterdir():
            if child == marker:
                continue
            if not re.fullmatch(r"frame_[0-9]{6}\.jpg|manifest\.json", child.name):
                return
            if not _plain(child) or len(files) >= 10001:
                return
            files.append((child, media_stat(child)))
        for child, info in files:
            if not os.path.samestat(original, stage.lstat()) or stage.resolve(True) != stage:
                return
            check_handle(info, media_stat(child))
            child.unlink()
        lease.truncate(0)
    if os.path.samestat(original, stage.lstat()) and stage.resolve(True) == stage:
        marker.unlink()
        stage.rmdir()


def recover_decoded(root: Path, video_id: UUID):
    for stage in root.iterdir():
        if re.fullmatch(rf"\.{video_id}-[a-z0-9_]{{8}}", stage.name):
            try:
                _recover(stage)
            except (OSError, RuntimeError, portalocker.exceptions.LockException):
                # Busy, changed or unavailable. Do not interfere with a retry.
                continue
