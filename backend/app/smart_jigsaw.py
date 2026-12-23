"""Restore a regular image grid from upright, rectangular tiles."""

import math
import re
from pathlib import Path
from statistics import median

import numpy as np
from PIL import Image, ImageOps


_COORDINATES = re.compile(r"(?:^|[_ -])(?:row|r)(\d+)[_ -]*(?:col|c)(\d+)$", re.IGNORECASE)
_EDGE_SAMPLES = 56
_BEAM_WIDTH = 80
_MAX_UNORDERED_TILES = 128
_MAX_PIXELS = 40_000_000
_MAX_SIDE = 16_384


def _named_grid(paths: list[Path]) -> tuple[list[int], int] | None:
    coordinates = [_COORDINATES.search(path.stem) for path in paths]
    if not all(coordinates):
        return None
    indices = [(int(match[1]), int(match[2])) for match in coordinates if match]
    rows, cols = (sorted(set(axis)) for axis in zip(*indices))
    if (len(set(indices)) != len(indices) or len(rows) * len(cols) != len(indices)
            or rows[-1] - rows[0] + 1 != len(rows) or cols[-1] - cols[0] + 1 != len(cols)):
        raise ValueError("文件名标注的行列有缺失或重复，请检查碎块。")
    order = sorted(range(len(paths)), key=indices.__getitem__)
    return order, len(cols)


def _edge_samples(tile: Image.Image) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    # Compare the two nearest pixel lines on each edge, resampled along the seam.
    width, height = tile.size
    edges = {
        "left": (0, 0, min(2, width), height),
        "right": (max(0, width - 2), 0, width, height),
        "top": (0, 0, width, min(2, height)),
        "bottom": (0, max(0, height - 2), width, height),
    }
    samples = {}
    for side, box in edges.items():
        strip = tile.crop(box)
        background = Image.new("RGBA", strip.size, "white")
        rgb = Image.alpha_composite(background, strip).convert("RGB")
        if side in ("top", "bottom"):
            rgb = rgb.transpose(Image.Transpose.TRANSPOSE)
        lines = np.asarray(rgb.resize((2, _EDGE_SAMPLES), Image.Resampling.BILINEAR), dtype=np.float32) / 255
        outer, inner = (1, 0) if side in ("right", "bottom") else (0, 1)
        samples[side] = lines[:, outer], lines[:, inner]
    return samples


def _seam_cost(samples: list[dict], outgoing: str, incoming: str) -> np.ndarray:
    exit_edge, exit_inner = np.asarray([tile[outgoing] for tile in samples]).transpose(1, 0, 2, 3)
    entry_edge, entry_inner = np.asarray([tile[incoming] for tile in samples]).transpose(1, 0, 2, 3)
    step = entry_edge[None, :] - exit_edge[:, None]
    slope = ((exit_edge - exit_inner)[:, None] + (entry_inner - entry_edge)[None, :]) / 2
    cost = 0.55 * np.abs(step).mean(axis=(2, 3)) + 0.45 * np.abs(step - slope).mean(axis=(2, 3))
    np.fill_diagonal(cost, np.inf)
    return cost


def _match_grid(horizontal: np.ndarray, vertical: np.ndarray, cols: int) -> tuple[float, list[int]]:
    count = len(horizontal)
    # Each candidate tracks its placed tiles and which indices are still available.
    beam = [(0.0, (tile,), ((1 << count) - 1) ^ (1 << tile)) for tile in range(count)]
    empty_cost = np.zeros(count)
    indices = tuple(1 << tile for tile in range(count))
    for pos in range(1, count):
        linked_left = pos % cols != 0
        linked_above = pos >= cols
        next_beam = []
        for score, order, remaining in beam:
            left = horizontal[order[-1]] if linked_left else empty_cost
            above = vertical[order[pos - cols]] if linked_above else empty_cost
            costs = left + above
            shortlist = [tile for tile in costs.argsort() if remaining & indices[tile]][:6]
            next_beam.extend(
                (score + float(costs[tile]), (*order, int(tile)), remaining ^ indices[tile])
                for tile in shortlist
            )
        beam = sorted(next_beam)[:_BEAM_WIDTH]
    score, order, _ = beam[0]
    seams = 2 * count - cols - count // cols
    return score / seams, list(order)


def _match_edges(tiles: list[Image.Image]) -> tuple[list[int], int]:
    samples = [_edge_samples(tile) for tile in tiles]
    horizontal = _seam_cost(samples, "right", "left")
    vertical = _seam_cost(samples, "bottom", "top")
    width = median(tile.width for tile in tiles)
    height = median(tile.height for tile in tiles)
    count = len(tiles)
    candidates = []
    for cols in range(1, count + 1):
        if count % cols:
            continue
        cost, order = _match_grid(horizontal, vertical, cols)
        # A weak aspect-ratio prior breaks ties on nearly featureless edges.
        aspect = (cols * width) / (count // cols * height)
        candidates.append((cost + 0.01 * abs(math.log2(aspect)), cols, order))
    _, cols, order = min(candidates)
    return order, cols


def restore_tiles(
    paths: list[Path], width: int = 0, height: int = 0
) -> tuple[Image.Image, int, int, str]:
    if len(paths) < 2:
        raise ValueError("请选择至少包含两张碎块图片的文件夹。")
    named = _named_grid(paths)
    if not named and len(paths) > _MAX_UNORDERED_TILES:
        raise ValueError(f"自动匹配边缘最多支持 {_MAX_UNORDERED_TILES} 张碎块。更多碎块可使用 r1_c1 格式标注行列。")
    tiles = []
    pixels = 0
    for path in paths:
        try:
            with Image.open(path) as image:
                pixels += image.width * image.height
                if pixels > _MAX_PIXELS:
                    raise ValueError("碎块总像素数超过 4000 万，请缩小源文件后重试。")
                tiles.append(ImageOps.exif_transpose(image).convert("RGBA"))
        except (OSError, Image.DecompressionBombError) as exc:
            raise ValueError(f"无法读取碎块 {path.name}") from exc

    order, cols = named or _match_edges(tiles)
    tiles = [tiles[index] for index in order]
    rows = len(tiles) // cols
    col_widths = [int(median(tile.width for tile in tiles[col::cols])) for col in range(cols)]
    row_heights = [int(median(tile.height for tile in tiles[row * cols:(row + 1) * cols])) for row in range(rows)]
    natural_width, natural_height = sum(col_widths), sum(row_heights)
    if width and not height:
        height = max(1, round(natural_height * width / natural_width))
    elif height and not width:
        width = max(1, round(natural_width * height / natural_height))
    width, height = width or natural_width, height or natural_height
    if (width < cols or height < rows or max(width, height) > _MAX_SIDE or width * height > _MAX_PIXELS):
        raise ValueError("输出尺寸须容纳每个碎块，且单边不能超过 16384 像素，总像素不能超过 4000 万。")

    # Scale the cut points together, keeping each column and row at least one pixel wide.
    def offsets(lengths: list[int], target: int) -> list[int]:
        total = sum(lengths)
        scaled = [0]
        position = 0
        for index, length in enumerate(lengths, 1):
            position += length
            proposed = round(position * target / total)
            scaled.append(min(target - (len(lengths) - index), max(scaled[-1] + 1, proposed)))
        return scaled

    x_edges, y_edges = offsets(col_widths, width), offsets(row_heights, height)
    canvas = Image.new("RGBA", (width, height))
    for index, tile in enumerate(tiles):
        row, col = divmod(index, cols)
        x, y = x_edges[col], y_edges[row]
        cell = (x_edges[col + 1] - x, y_edges[row + 1] - y)
        if tile.size != cell:
            tile = tile.resize(cell, Image.Resampling.LANCZOS)
        canvas.paste(tile, (x, y))
    return canvas, rows, cols, "filename" if named else "edges"
