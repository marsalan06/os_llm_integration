"""Real-file adapter for the macOS desktop development mode."""

from __future__ import annotations

import errno
import os
import stat
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from oslayer.core.file_read import FileReadCode, FileReadError, FileTarget, OpenFile

if TYPE_CHECKING:
    from collections.abc import Iterator


class DevFileAdapter:
    def inspect(self, path: str) -> FileTarget:
        with self._parent(path) as (parent, name, parents):
            metadata = os.stat(name, dir_fd=parent, follow_symlinks=False)
            return self._target(path, metadata, parents)

    @contextmanager
    def open_read(self, path: str) -> Iterator[OpenFile]:
        with self._parent(path) as (parent, name, parents):
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            # NONBLOCK prevents a replaced FIFO from hanging this development reader.
            with open(name, "rb", opener=lambda file, _: os.open(file, flags, dir_fd=parent)) as f:
                yield OpenFile(self._target(path, os.fstat(f.fileno()), parents), f.read)

    @contextmanager
    def _parent(self, path: str) -> Iterator[tuple[int, str, tuple[bytes, ...]]]:
        selected = Path(path)
        if selected.anchor != "/" or selected.suffix.lower() != ".txt" or ".." in selected.parts:
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        try:
            with ExitStack() as handles:
                parent = os.open("/", flags)
                handles.callback(os.close, parent)
                parents = [self._identity(os.fstat(parent))]
                for directory in selected.parts[1:-1]:
                    parent = os.open(directory, flags, dir_fd=parent)
                    handles.callback(os.close, parent)
                    parents.append(self._identity(os.fstat(parent)))
                yield parent, selected.name, tuple(parents)
        except OSError as exc:
            codes = {
                errno.ENOENT: FileReadCode.NOT_FOUND,
                errno.EACCES: FileReadCode.ACCESS_DENIED,
                errno.EPERM: FileReadCode.ACCESS_DENIED,
                errno.ELOOP: FileReadCode.UNSUPPORTED_TARGET,
                errno.ENOTDIR: FileReadCode.UNSUPPORTED_TARGET,
            }
            raise FileReadError(codes.get(exc.errno, FileReadCode.READ_FAILED)) from exc

    @classmethod
    def _target(cls, path: str, info: os.stat_result, parents: tuple[bytes, ...]) -> FileTarget:
        if not stat.S_ISREG(info.st_mode):
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        return FileTarget(
            path, info.st_dev, cls._identity(info), info.st_size, info.st_mtime_ns, parents
        )

    @staticmethod
    def _identity(info: os.stat_result) -> bytes:
        return f"{info.st_dev}:{info.st_ino}".encode("ascii")
