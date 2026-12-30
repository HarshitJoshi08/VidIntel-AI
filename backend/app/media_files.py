"""Bind a canonical file check to the handle used for reading."""

import os
import stat
from pathlib import Path

JPEG_LIMIT = 512_000
MANIFEST_LIMIT = 4_000_000


class UnavailableFile(OSError):
    """Storage changed or could not be verified."""


def media_stat(path: Path) -> os.stat_result:
    try:
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or not info.st_ino
            or path.resolve(strict=True) != path
        ):
            raise UnavailableFile
        return info
    except (OSError, RuntimeError):
        raise UnavailableFile from None


def check_handle(expected: os.stat_result, opened: os.stat_result) -> None:
    if (
        not stat.S_ISREG(opened.st_mode)
        or opened.st_nlink != 1
        or not os.path.samestat(expected, opened)
        or opened.st_size != expected.st_size
        or opened.st_mtime_ns != expected.st_mtime_ns
    ):
        raise UnavailableFile


def _open_readonly(path: str, flags: int) -> int:
    return os.open(path, flags | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))


def read_media(path: Path, limit: int) -> bytes:
    expected = media_stat(path)
    if expected.st_size > limit:
        raise UnavailableFile
    with open(path, "rb", opener=_open_readonly) as stream:
        check_handle(expected, os.fstat(stream.fileno()))
        data = stream.read(limit + 1)
        check_handle(expected, os.fstat(stream.fileno()))
    if len(data) != expected.st_size:
        raise UnavailableFile
    return data
