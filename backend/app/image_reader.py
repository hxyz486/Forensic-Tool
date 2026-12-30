"""Read-only filesystem views over local images. Run in a dedicated worker."""
from __future__ import annotations

import os
import stat
import threading
from dataclasses import dataclass
from functools import lru_cache
from itertools import chain, islice
from pathlib import Path

from dissect.target import container, filesystem, volume
from dissect.target.exceptions import FilesystemError, VolumeSystemError


class _AnonymousReader:
    """Do not let disk descriptors infer a host path for external parent disks."""

    def __init__(self, source):
        self.read = source.read
        self.seek = source.seek
        self.tell = source.tell


@dataclass
class Entry:
    name: str
    directory: bool
    size: int
    modified: float
    node: object


def _partitions(disk):
    try:
        parts = list(volume.open(disk).volumes)
    except VolumeSystemError:
        parts = []
    views = []
    for part in parts or [disk]:
        try:
            fs = filesystem.open(part)
            root = fs.get("/")
        except (FilesystemError, NotImplementedError, ValueError, OSError):
            continue
        views.append((getattr(part, "number", 1), part.size, fs.__type__, root))
    if not views and parts:
        # A filesystem boot sector can resemble a partition table.
        try:
            fs = filesystem.open(disk)
            views.append((1, disk.size, fs.__type__, fs.get("/")))
        except FilesystemError:
            pass
    if not views:
        raise ValueError("未识别到可读取的文件系统，请检查镜像格式、分卷完整性及分区状态。")
    return views


def normalize(path: str) -> str:
    parts = path.replace("\\", "/").strip("/").split("/")
    if any(part in (".", "..") or ":" in part or "\0" in part for part in parts):
        raise ValueError("无效的镜像内路径")
    return "/".join(filter(None, parts))


class ImageReader:
    def __init__(self, path: Path):
        self.lock = threading.RLock()
        self._cursor = None
        self.carved = {}
        self.source = None
        try:
            if path.suffix.lower() in {".e01", ".ex01", ".s01", ".001"}:
                self.disk = container.open(path)
            else:
                self.source = path.open("rb")
                self.disk = container.open(_AnonymousReader(self.source))
            parts = _partitions(self.disk)
        except Exception:
            if self.source:
                self.source.close()
            raise
        self.volumes = []
        self.roots = {}
        for number, size, fs, root in parts:
            name = f"分区 {number} ({fs.upper()})" if len(parts) > 1 else ""
            self.roots[name] = Entry(name, True, 0, 0, root)
            self.volumes.append({"number": number, "size": size, "filesystem": fs, "folder": name})
        self.size = sum(v["size"] for v in self.volumes)
        if len(parts) > 1:
            self.roots[""] = Entry("", True, 0, 0, None)
        self._cached = lru_cache(maxsize=2048)(self._lookup)

    def close(self):
        self._cursor = None
        self._cached.cache_clear()
        try:
            self.disk.close()
        finally:
            if self.source:
                self.source.close()

    def _lookup(self, path: str) -> Entry:
        if path in self.roots:
            return self.roots[path]
        folder, _, name = path.rpartition("/")
        base = self._cached(folder)
        if not base.directory or base.node is None:
            raise FileNotFoundError(path)
        try:
            child = base.node.get(name)
            return self._entry(name, child)
        except FilesystemError as exc:
            raise FileNotFoundError(path) from exc

    @staticmethod
    def _entry(name, node):
        info = node.lstat()
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)) or node.is_symlink():
            raise FileNotFoundError(name)
        return Entry(name, stat.S_ISDIR(info.st_mode), info.st_size, info.st_mtime or 0, node)

    def get(self, path: str) -> Entry:
        with self.lock:
            if path.startswith(":carve/") and path in self.carved:
                return self.carved[path]
            return self._cached(normalize(path))

    def children(self, path: str):
        parent = self.get(path)
        if not parent.directory:
            raise NotADirectoryError(path)
        if parent.node is None:
            yield from (item for key, item in self.roots.items() if key)
            return
        with self.lock:
            entries = iter(parent.node.scandir())
        while True:
            with self.lock:
                item = next(entries, None)
                if item is None:
                    return
                name = item.name
                if not name or name in (".", "..") or any(c in name for c in "/\\:\0"):
                    continue
                try:
                    child = self._entry(name, item.get())
                except (OSError, FilesystemError, ValueError, OverflowError):
                    continue
            # Never hold the parser lock while calling a filesystem driver.
            yield child

    def listing(self, path: str, offset: int):
        # The worker serializes browser requests. Reuse the iterator for
        # consecutive pages without keeping a whole directory in memory.
        cursor, self._cursor = self._cursor, None
        if cursor and cursor[:2] == (path, offset):
            entries = cursor[2]
        else:
            entries = islice(self.children(path), offset, None)
        page = list(islice(entries, 501))
        more = len(page) > 500
        if more:
            self._cursor = (path, offset + 500, chain([page.pop()], entries))
        items = [
            {"name": e.name, "directory": e.directory, "size": e.size, "modified": e.modified}
            for e in page
        ]
        return {"items": items, "more": more}

    def read(self, path: str, offset: int, size: int) -> bytes:
        entry = self.get(path)
        if entry.directory:
            raise IsADirectoryError(path)
        if offset < 0 or size < 0:
            raise ValueError("无效读取范围")
        if offset >= entry.size:
            return b""
        with self.lock, entry.node.open() as source:
            source.seek(offset)
            return source.read(min(size, entry.size - offset))

    def export(self, path: str, dest: str):
        target = Path(dest)
        if not target.is_absolute() or not target.parent.is_dir() or target.is_reserved() or ":" in target.name:
            raise ValueError("请选择有效的本地输出路径")
        entry = self.get(path)
        if entry.directory:
            raise IsADirectoryError("请选择单个文件")
        try:
            out = target.open("xb")
        except FileExistsError as exc:
            raise ValueError("目标文件已存在，请选择新的文件名。") from exc
        try:
            with self.lock:
                source = entry.node.open()
            with out, source:
                remaining = entry.size
                while remaining:
                    with self.lock:
                        block = source.read(min(1024 * 1024, remaining))
                    if not block:
                        raise OSError("镜像数据不完整")
                    out.write(block)
                    remaining -= len(block)
        except Exception:
            out.close()
            target.unlink(missing_ok=True)
            raise
        return {"size": entry.size, "output": os.fspath(target)}
