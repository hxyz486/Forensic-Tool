"""Regression tests for the optimized paths. Timing is deliberately not a CI assertion."""

import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi import HTTPException
from PIL import Image

from backend.app import lsb, main, smart_jigsaw


class ToolPerformanceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "测试.png"
        self.pixels = np.random.default_rng(17).integers(0, 256, (11, 13, 4), dtype=np.uint8)
        Image.fromarray(self.pixels).save(self.source)

    def test_planes_match_rgba_including_transparency_and_odd_width(self):
        for channels in ("r", "G", "b", "a", "gb", "bgr", "rgba"):
            for order in ("lsb", "msb"):
                for bit in range(8):
                    request = main.LSBPreviewRequest(image_path=str(self.source), channels=channels, bit=bit, order=order)
                    response = main.toolbox_lsb_plane(request)
                    self.assertEqual(response.media_type, "image/png")
                    with Image.open(io.BytesIO(response.body)) as image:
                        rgb = np.asarray(image.convert("RGB"))
                    indices = [0, 1, 2] if len(channels) >= 3 else ["rgba".index(channels[0].lower())] * 3
                    shift = bit if order == "lsb" else 7 - bit
                    expected = ((self.pixels[:, :, indices] >> shift) & 1) * 255
                    np.testing.assert_array_equal(rgb, expected)
        self.assertEqual(list(self.root.iterdir()), [self.source])
        with self.assertRaises(HTTPException):
            lsb.plane_png(str(self.source), "xyz", 0)

    def test_extraction_matches_reference_and_discards_partial_bytes(self):
        for channels in ("a", "rg", "rgb", "agbr", "rrb"):
            for reverse in (False, True):
                pixels = self.pixels.reshape(-1, 4)
                if reverse:
                    pixels = pixels[::-1]
                bits = "".join(str((pixel["rgba".index(c)] >> 3) & 1) for pixel in pixels for c in channels)
                expected = bytes(int(bits[i:i+8], 2) for i in range(0, len(bits) - 7, 8))
                for limit in (1, 7, 500):
                    self.assertEqual(lsb.extract_bytes(str(self.source), channels, 3, limit, reverse), expected[:limit])

    def test_multichunk_export_msb_and_reverse(self):
        pixels = np.random.default_rng(2).integers(0, 256, (700, 601, 3), dtype=np.uint8)
        Image.fromarray(pixels).save(self.source)
        req = main.LSBExtractRequest(image_path=str(self.source), output_dir=str(self.root),
                                     bit=1, order="msb", reverse=True, max_bytes=145321)
        result = main.toolbox_lsb_extract(req)
        expected = np.packbits(pixels[::-1, ::-1, :] & 64).tobytes()[:req.max_bytes]
        self.assertEqual(Path(result["output"]).read_bytes(), expected)
        self.assertEqual(result["bytes"], len(expected))
        self.assertEqual(result["hex_preview"], expected[:512].hex(" "))

    def test_decode_once_and_invalidate_on_replacement(self):
        with patch.object(Image, "open", wraps=Image.open) as decode:
            lsb.plane_png(str(self.source), "g", 3)
            lsb.extract_bytes(str(self.source), "rgba", 6, 2)
            self.assertEqual(decode.call_count, 1)
            Image.new("RGB", (8, 8), "black").save(self.source)
            self.assertEqual(lsb.extract_bytes(str(self.source), "r", 0, 1), b"\x00")
            self.assertEqual(lsb.extract_bytes(str(self.source), "a", 0, 1), b"\xff")
            self.assertEqual(decode.call_count, 2)

    def test_png_inspection_and_repair_preserve_payload(self):
        Image.new("RGBA", (1300, 1001), "red").save(self.source)
        wrong = self.root / "wrong.png"
        main._patch_png_dimensions(str(self.source), str(wrong), 1300, 800)
        info = main._image_dimensions_inspection(str(wrong))
        self.assertEqual(info["recommended"]["height"], 1001)
        self.assertEqual(info["png"]["decompressed_bytes"], 1001 * (1300 * 4 + 1))
        with patch.object(main, "_pillow_dimension_probe", side_effect=AssertionError):
            repaired = main.toolbox_image_dimensions_repair(main.ImageDimensionRepairRequest(
                image_path=str(wrong), width=1300, height=1001, output_path=str(wrong)))
        self.assertEqual(repaired["before"]["height"], 800)
        self.assertEqual(repaired["after"]["height"], 1001)
        self.assertEqual(self.source.read_bytes(), wrong.read_bytes())

    def test_gif_stops_at_frame_limit(self):
        frames = [Image.new("RGB", (12, 13), color) for color in ("red", "blue", "green", "white")]
        gif = self.root / "sample.gif"
        frames[0].save(gif, save_all=True, append_images=frames[1:], duration=80)
        result = main.toolbox_gif_extract(main.GifExtractRequest(
            gif_path=str(gif), output_dir=str(self.root), every_n=2, max_frames=2))
        self.assertEqual([item["index"] for item in result["frames"]], [0, 2])
        for item in result["frames"]:
            self.assertEqual(item["duration_ms"], 80)
            with Image.open(item["path"]) as image:
                self.assertEqual(image.convert("RGB").tobytes(), frames[item["index"]].tobytes())

    def test_combination_preserves_opaque_rgb(self):
        a, b = self.pixels, self.pixels[::-1].copy()
        x, y = a[:, :, :3], b[:, :, :3]
        rows, cols = np.indices(a.shape[:2]) // 3
        expected = {
            "bit-and": x & y, "bit-or": x | y, "bit-xor": x ^ y,
            "bit-add": np.minimum(x.astype(int) + y, 255),
            "bit-subtract": np.abs(x.astype(int) - y),
            "channel-mix": np.dstack((x[:, :, 0], y[:, :, 1:])),
            "interleave-row": np.where((rows % 2)[:, :, None], y, x),
            "interleave-column": np.where((cols % 2)[:, :, None], y, x),
            "interleave-checker": np.where(((rows + cols) % 2)[:, :, None], y, x),
        }
        req = main.ImageCombineRequest(image_a="", image_b="", interleave_size=3)
        for mode, rgb in expected.items():
            image, _ = main._dual_bitwise_or_interleave(req, Image.fromarray(a), Image.fromarray(b), mode)
            np.testing.assert_array_equal(np.asarray(image)[:, :, :3], rgb)
            self.assertTrue((np.asarray(image)[:, :, 3] == 255).all())

    def test_beam_ties_and_unique_grid(self):
        horizontal = np.full((4, 4), 1, dtype=np.float32)
        vertical = horizontal.copy()
        self.assertEqual(smart_jigsaw._match_grid(horizontal, vertical, 2), (1.0, [0, 1, 2, 3]))
        horizontal[2, 1] = horizontal[3, 0] = 0
        vertical[2, 3] = vertical[1, 0] = 0
        self.assertEqual(smart_jigsaw._match_grid(horizontal, vertical, 2), (0.0, [2, 1, 3, 0]))

    def test_notebook_tree_sort_metadata_and_search_limit(self):
        folder = self.root / "笔记"
        folder.mkdir()
        (folder / "abc.md").write_bytes(b"abc")
        for index in range(105):
            (self.root / f"{index:03}.txt").write_bytes(b"abc")
        children = main._notebook_tree(self.root, self.root)["children"]
        self.assertEqual(len(children), 106)
        self.assertEqual(children[0]["children"][0]["path"], "笔记/abc.md")
        self.assertEqual(children[1]["name"], "000.txt")
        self.assertEqual(children[1]["size"], 3)
        with patch.object(main, "_ensure_notebook_ready", return_value=self.root), \
             patch.object(main, "_read_notebook_text", wraps=main._read_notebook_text) as read:
            self.assertEqual(len(main.notebook_search("abc")["results"]), 100)
            self.assertEqual(read.call_count, 100)

    def test_shutdown_skips_unused_tools_and_runs_once(self):
        with patch.object(main, "_everything_process", None), \
             patch.object(main, "_chat_processes", {}), \
             patch.object(main, "_disk_mounts", []), \
             patch.object(main, "_find_aim_cli", side_effect=AssertionError), \
             patch.object(main, "_dismount_aim_device") as dismount, \
             patch.object(main, "_stop_everything_instance") as stop:
            main.shutdown_cleanup()
            stop.assert_not_called()
            dismount.assert_not_called()
            main._disk_mounts.extend([{"device_path": "test-disk"}, {"device_path": ""}])
            main.shutdown_cleanup()
            main.shutdown_cleanup()
            dismount.assert_called_once_with("test-disk")

    def test_gaps_batched_costs_match_scalar_reference(self):
        with patch.object(sys, "path", [str(main.GAPS_ROOT), *sys.path]):
            from gaps.fitness import dissimilarity_measure
            from gaps.image_analysis import ImageAnalysis
            from gaps.individual import Individual
            from gaps.utils import flatten_image

        pieces, rows, cols = flatten_image(self.pixels[:, :, :3], 3, indexed=True)
        with patch("gaps.image_analysis.print_progress"):
            ImageAnalysis.analyze_image(pieces)
        for orientation in ("LR", "TD"):
            for a in pieces:
                for b in pieces:
                    if a != b:
                        self.assertEqual(ImageAnalysis.get_dissimilarity((a.id, b.id), orientation),
                                         dissimilarity_measure(a, b, orientation))
        expected = 0.001
        for i, piece in enumerate(pieces):
            if (i + 1) % cols:
                expected += dissimilarity_measure(piece, pieces[i + 1], "LR")
        for i, piece in enumerate(pieces[:-cols]):
            expected += dissimilarity_measure(piece, pieces[i + cols], "TD")
        self.assertEqual(Individual(pieces, rows, cols, shuffle=False).fitness, 1000 / expected)

    def test_watermark_matches_full_fft_with_odd_height(self):
        mark = self.root / "mark.png"
        Image.fromarray(self.pixels[:4, :6]).save(mark)
        encoded = self.root / "encoded.png"
        req = main.ImageCombineRequest(image_a=str(self.source), image_b=str(mark), alpha=2.7,
                                       output_path=str(encoded), mode="blind-encode")
        main.toolbox_image_combine_run(req)
        base = self.pixels[:, :, :3].astype(np.float64)
        rows, cols = main._blind_watermark_shuffle(5, 13, req.seed, req.old_seed)
        plain = np.zeros_like(base[:5])
        plain[:4, :6] = base[:4, :6]
        repeated = np.zeros_like(base)
        repeated[:5] = plain[np.ix_(rows, cols)]
        repeated[-5:] = repeated[:5][::-1, ::-1]
        raw = np.fft.ifft2(np.fft.fft2(base) + req.alpha * repeated).real
        expected = np.clip(raw, 0, 255).astype(np.uint8)
        with Image.open(encoded) as image:
            np.testing.assert_array_equal(np.asarray(image), expected)

        decoded = self.root / "decoded.png"
        req.image_b, req.output_path, req.mode = str(encoded), str(decoded), "blind-decode"
        main.toolbox_image_combine_run(req)
        delta = ((np.fft.fft2(expected.astype(float)) - np.fft.fft2(base)) / req.alpha).real
        recovered = np.zeros_like(base)
        for i, row in enumerate(rows):
            recovered[row, cols] = np.clip(delta[i], 0, 255)
        recovered[-5:] = recovered[:5][::-1, ::-1]
        with Image.open(decoded) as image:
            np.testing.assert_array_equal(np.asarray(image), recovered.astype(np.uint8))
