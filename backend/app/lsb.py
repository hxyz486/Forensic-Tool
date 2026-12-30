"""Full-resolution RGBA bit planes. Only the most recently decoded image is retained."""

import io
import threading
from pathlib import Path

import numpy as np
from PIL import Image
from fastapi import HTTPException


_MAX_CACHED_BYTES = 128 * 1024 * 1024
_lock = threading.Lock()
_cached = None


def _pixels(source: Path) -> np.ndarray:
    global _cached
    with _lock:
        stat = source.stat()
        key = (str(source.resolve()), stat.st_ino, stat.st_mtime_ns, stat.st_size)
        if _cached is not None and _cached[0] == key:
            return _cached[1]
        _cached = None
        with Image.open(source) as image:
            rgba = np.asarray(image if image.mode == "RGBA" else image.convert("RGBA"))
        if rgba.nbytes <= _MAX_CACHED_BYTES:
            _cached = (key, rgba)
        return rgba


def normalize_channels(channels: str) -> str:
    selected = "".join(c for c in channels.lower() if c in "rgba")
    if not selected:
        raise HTTPException(400, "通道至少选择 r/g/b/a 中的一个")
    return selected


def extract_bytes(image_path: str, channels: str, bit: int, max_bytes: int, reverse: bool = False) -> bytes:
    indices = ["rgba".index(c) for c in normalize_channels(channels)]
    mask = 1 << max(0, min(7, int(bit)))
    limit = max(1, min(int(max_bytes), 50 * 1024 * 1024))
    pixels = _pixels(Path(image_path)).reshape(-1, 4)
    if reverse:
        pixels = pixels[::-1]  # Reverse pixels only, keeping the channel order.
    count = len(indices)
    limit = min(limit, len(pixels) * count // 8)
    pixels = pixels[:(limit * 8 + count - 1) // count]
    # Eight pixels per group keeps every chunk byte-aligned for any channel count.
    step = max(1, 131072 // count) * 8
    output = bytearray()
    for start in range(0, len(pixels), step):
        chunk = pixels[start:start + step]
        if count == 1:
            selected = chunk[:, indices[0]] & mask
        else:
            selected = np.empty((len(chunk), count), dtype=np.uint8)
            for col, index in enumerate(indices):
                np.bitwise_and(chunk[:, index], mask, out=selected[:, col])
        output.extend(np.packbits(selected, bitorder="big").tobytes())
    del output[limit:]
    return bytes(output)


def plane_png(image_path: str, channels: str, bit: int, order: str = "lsb") -> bytes:
    channels = normalize_channels(channels)
    bit = max(0, min(7, int(bit)))
    mask = 1 << (7 - bit if order.lower() == "msb" else bit)
    pixels = _pixels(Path(image_path))
    stream = io.BytesIO()
    if set(channels) >= {"r", "g", "b"}:
        # Eight possible colors, including black. Keep the RGB values exact.
        colors = np.zeros(pixels.shape[:2], dtype=np.uint8)
        for index in range(3):
            colors <<= 1
            colors |= (pixels[:, :, index] & mask) != 0
        plane = Image.fromarray(colors)
        plane.putpalette([255 if value & flag else 0 for value in range(8) for flag in (4, 2, 1)])
        plane.save(stream, "PNG", bits=4, compress_level=1)
    else:
        channel = pixels[:, :, "rgba".index(channels[0])]
        plane = Image.fromarray((channel & mask) != 0)
        plane.save(stream, "PNG", compress_level=1)
    return stream.getvalue()
