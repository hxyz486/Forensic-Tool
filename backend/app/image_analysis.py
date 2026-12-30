"""Bounded, read-only previews and per-image background analysis."""
import base64
import hashlib
import io
from pathlib import PurePosixPath
import threading
import zipfile

from backend.app.image_reader import normalize
from backend.app.image_carve import carve

PAGE = 16 * 1024
MAX_FILES = 200_000
TYPES = {
    "图片": "jpg jpeg png bmp gif webp tif tiff heic",
    "文档": "txt md pdf csv doc docx xls xlsx ppt pptx rtf odt log json xml",
    "影音": "wav mp3 flac ogg aac mp4 mov avi mkv webm",
    "压缩包": "zip rar 7z gz tar bz2 xz",
    "数据库": "db sqlite sqlite3 mdb accdb",
}
EXTENSIONS = {ext: group for group, values in TYPES.items() for ext in values.split()}


def preview(reader, path, offset, small=False):
    item = reader.get(path)
    if item.directory or offset < 0 or offset > item.size:
        raise ValueError("请选择文件及有效偏移量")
    chunk = reader.read(path, offset, PAGE)
    result = dict(size=item.size, modified=item.modified, offset=offset,
                  bytes=base64.b64encode(chunk).decode(), more=offset + len(chunk) < item.size)
    if not offset and item.size <= 12 * 1024 * 1024 and chunk.startswith(
        (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF8", b"BM", b"RIFF", b"II*\0", b"MM\0*")
    ):
        from PIL import Image
        try:
            with Image.open(io.BytesIO(reader.read(path, 0, item.size)),
                            formats=("PNG", "JPEG", "GIF", "BMP", "WEBP", "TIFF")) as image:
                if image.width * image.height <= 25_000_000:
                    image.thumbnail((176, 128) if small else (880, 660))
                    buf = io.BytesIO()
                    image.convert("RGBA").save(buf, "PNG", compress_level=2)
                    result["thumbnail"] = base64.b64encode(buf.getvalue()).decode()
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
    if small:
        return {"thumbnail": result.get("thumbnail")}
    if not offset and item.size <= 32 * 1024 * 1024 and chunk.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(reader.read(path, 0, item.size))) as archive:
                result["archive"] = [dict(name=x.filename, size=x.file_size) for x in archive.infolist()[:500]]
                result["entries"] = len(archive.filelist)
        except (ValueError, OSError, zipfile.BadZipFile, NotImplementedError):
            pass
    return result


class Analysis:
    """No evidence index, digest or preview persists after the worker exits."""

    def __init__(self, reader):
        self.reader = reader
        self.index = []
        self.indexed = False
        self.limited = False
        self.skipped = 0
        self.carve_done = False
        self.cancel = threading.Event()
        self.job = {"state": "idle"}
        self.worker = None

    def handle(self, action, path="", offset=0, query="", category="", order=""):
        if action in ("preview", "thumbnail"):
            return preview(self.reader, path, offset, small=action == "thumbnail")
        if action == "results":
            return self._results(query, category, order, offset)
        if action == "candidates":
            if offset < 0:
                raise ValueError("无效的偏移量")
            with self.reader.lock:
                entries = list(self.reader.carved.items())
            return {"total": len(entries), "items": [
                dict(name=key, directory=False, size=entry.size, modified=0)
                for key, entry in entries[offset:offset + 100]
            ]}
        if action == "cancel":
            self.cancel.set()
        elif action in ("index", "digest", "carve"):
            if self.job["state"] == "running":
                raise ValueError("请先等待当前任务完成或停止任务")
            self.cancel.clear()
            self.job = {"action": action, "path": path, "state": "running", "count": 0}
            if action == "carve":
                self.carve_done = False
                with self.reader.lock:
                    self.reader.carved.clear()
            self.worker = threading.Thread(target=self._run, args=(action, path), daemon=True)
            self.worker.start()
        elif action != "status":
            raise ValueError("未知分析操作")
        return dict(self.job, indexed=self.indexed, index_limit=self.limited, skipped=self.skipped, carved=self.carve_done)

    def _run(self, action, path):
        try:
            if action == "index":
                self._index()
            elif action == "carve":
                carve(self.reader, self.job, self.cancel)
                self.carve_done = True
            else:
                self._digest(path)
            self.job["state"] = "cancelled" if self.cancel.is_set() else "done"
        except Exception as exc:
            self.job.update(error=str(exc) or type(exc).__name__, state="error")

    def _index(self):
        self.indexed = self.limited = False
        self.index = []
        self.skipped = 0
        pending = [""]
        visited = 0
        while pending and not self.cancel.is_set():
            folder = pending.pop()
            try:
                for item in self.reader.children(folder):
                    if self.cancel.is_set():
                        return
                    visited += 1
                    if visited > MAX_FILES:
                        self.limited = True
                        self.indexed = True
                        return
                    path = normalize(folder + "/" + item.name)
                    if item.directory:
                        if path.count("/") < 64:
                            pending.append(path)
                        else:
                            self.skipped += 1
                        continue
                    ext = PurePosixPath(item.name).suffix.lower().lstrip(".")
                    self.index.append((path, item.size, item.modified, EXTENSIONS.get(ext, "其他")))
                    self.job["count"] = len(self.index)
            except Exception:
                self.skipped += 1
        self.indexed = not self.cancel.is_set()

    def _results(self, query, category, order, offset):
        if not self.indexed or offset < 0:
            raise ValueError("请先建立索引")
        needle = query.strip().casefold()
        rows = [row for row in self.index if (not category or category == row[3])
                and (not needle or needle in row[0].casefold())]
        if order == "time":
            rows.sort(key=lambda row: row[2], reverse=True)
        elif order == "size":
            rows.sort(key=lambda row: row[1], reverse=True)
        return {"total": len(rows), "items": [
            dict(name=path, size=size, modified=modified, category=kind, directory=False)
            for path, size, modified, kind in rows[offset:offset + 100]
        ]}

    def _digest(self, path):
        item = self.reader.get(path)
        if item.directory:
            raise ValueError("请选择单个文件")
        self.job["total"] = item.size
        digest = hashlib.sha256()
        with self.reader.lock:
            source = item.node.open()
        with source:
            while self.job["count"] < item.size:
                if self.cancel.is_set():
                    return
                with self.reader.lock:
                    data = source.read(min(1024 * 1024, item.size - self.job["count"]))
                if not data:
                    raise OSError("镜像数据不完整")
                digest.update(data)
                self.job["count"] += len(data)
        self.job["sha256"] = digest.hexdigest()
