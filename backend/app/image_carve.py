"""Find contiguous file candidates in the logical disk, without changing it."""
from dataclasses import dataclass

from dissect.util.stream import RangeStream

from backend.app.image_reader import Entry

SIGNATURES = (
    ("png", b"\x89PNG\r\n\x1a\n", b"\0\0\0\0IEND\xaeB\x60\x82"),
    ("jpg", b"\xff\xd8\xff", b"\xff\xd9"),
    ("pdf", b"%PDF-", b"%%EOF"),
)
MAX_SIZE = 64 * 1024 * 1024
MAX_COUNT = 10_000
CHUNK = 2 * 1024 * 1024


@dataclass
class Region:
    disk: object
    start: int
    size: int

    def open(self):
        return RangeStream(self.disk, self.start, self.size)


def carve(reader, job, cancel):
    """Retain only candidate ranges. A short overlap covers split markers."""
    size = reader.disk.size
    job.update(total=size, found=0)
    pending = {}
    overlap = b""
    seen = set()
    while job["count"] < size and not cancel.is_set():
        position = job["count"]
        with reader.lock:
            reader.disk.seek(position)
            block = reader.disk.read(min(CHUNK, size - position))
        if not block:
            raise OSError("读取镜像时提前到达末尾")
        data = overlap + block
        base = position - len(overlap)
        for ext, header, footer in SIGNATURES:
            cursor = 0
            while cursor < len(data) and not cancel.is_set():
                marker = footer if ext in pending else header
                start = data.find(marker, cursor)
                if start < 0:
                    break
                cursor = start + len(marker)
                if base + cursor <= position:
                    continue
                if ext not in pending:
                    pending[ext] = base + start
                    continue
                offset = pending.pop(ext)
                length = base + cursor - offset
                if length > MAX_SIZE or length < 16 or offset in seen:
                    continue
                seen.add(offset)
                name = f"0x{offset:012X}.{ext}"
                item = Entry(name, False, length, 0, Region(reader.disk, offset, length))
                with reader.lock:
                    reader.carved[":carve/" + name] = item
                job["found"] = len(seen)
                if len(seen) >= MAX_COUNT:
                    job["limited"] = True
                    return
            if ext in pending and base + len(data) - pending[ext] > MAX_SIZE:
                pending.pop(ext)
        overlap = data[-16:]
        job["count"] += len(block)
