"""Read-only image integration tests. No system drive or external fixture required."""
import hashlib
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app import main
from backend.app.image_sessions import ImageSessions
import struct
from pathlib import Path


def make_image(path, *, partitioned=False):
    """A 1.44 MiB FAT12 image containing HELLO.TXT and DOCS/NOTE.TXT."""
    image = bytearray(2880 * 512)
    struct.pack_into("<3s8sHBHBHHBHHHII", image, 0, b"\xeb\x3c\x90", b"MSDOS5.0", 512, 1,
                     1, 2, 224, 2880, 240, 9, 18, 2, 0, 0)
    struct.pack_into("<BBBI11s8s", image, 36, 0, 0, 0x29, 42, b"HXY TEST   ", b"FAT12   ")
    image[510:512] = b"\x55\xaa"
    for sector in (1, 10):
        image[sector * 512:sector * 512 + 9] = b"\xf0\xff\xff\xff\xff\xff\xff\x0f\x00"
    def entry(sector, name, attr, cluster, length):
        struct.pack_into("<11sBHHHHHHHHI", image, sector * 512, name, attr, 0, 0, 0x5221, 0x5221,
                         0, 0, 0x5221, cluster, length)
    entry(19, b"HELLO   TXT", 32, 2, 11)
    entry(20, b"DOCS       ", 16, 3, 0)
    image[19 * 512 + 32:19 * 512 + 64] = image[20 * 512:20 * 512 + 32]
    image[20 * 512:20 * 512 + 32] = bytes(32)
    entry(34, b"NOTE    TXT", 32, 4, 6)
    image[33 * 512:33 * 512 + 11] = b"hello world"
    image[35 * 512:35 * 512 + 6] = b"nested"
    if partitioned:
        header = bytearray(512)
        header[510:512] = b"\x55\xaa"
        for i in range(2):
            struct.pack_into("<B3sB3sII", header, 446 + i * 16, 0, bytes(3), 1, bytes(3), 1 + i * 2880, 2880)
        image = header + image + image
    Path(path).write_bytes(image)


class ImageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.image = Path(tmp.name) / "测试 文件.img"
        make_image(self.image)
        self.sessions = ImageSessions()
        self.addCleanup(self.sessions.close_all)

    def test_workflow_without_driver(self):
        before = hashlib.sha256(self.image.read_bytes()).digest()
        with patch.object(main, "_images", self.sessions), patch("backend.app.image_sessions.dokan_installed", return_value=False):
            client = TestClient(main.app)
            def post(op, **args):
                return client.post("/api/disk/" + op, json=args)
            args = dict(image_path=str(self.image))
            self.assertEqual(post("mount", **args, read_only=False).status_code, 400)
            self.assertEqual(post("mount", **args, drive_letter="M:").status_code, 400)
            info = post("mount", **args).json()
            self.assertEqual(info["volumes"][0]["filesystem"], "fat")
            key = info["session_id"]
            self.assertEqual(post("mount", **args).status_code, 400)
            self.assertEqual(post("dismount", session_id="foreign").status_code, 400)
            self.assertEqual(post("dismount", device_path="C:").status_code, 422)
            self.assertEqual(client.get("/api/disk/status").json()["mounted"], [info])
            self.assertEqual(post("list", session_id=key, path="../").status_code, 400)
            self.assertEqual(post("list", session_id=key, offset=-1).status_code, 400)
            files = post("list", session_id=key, offset=1).json()["items"]
            self.assertEqual([f["name"] for f in files], ["DOCS"])
            output = self.image.with_name("文件.txt")
            params = dict(session_id=key, output=str(output), path="DOCS/NOTE.TXT")
            self.assertEqual(post("export", **params).json()["size"], 6)
            self.assertEqual(post("export", **params).status_code, 400)
            self.assertEqual(output.read_bytes(), b"nested")
            self.assertTrue(post("dismount", session_id=key).json()["success"])
            self.assertEqual(post("list", session_id=key).status_code, 400)
        self.assertEqual(before, hashlib.sha256(self.image.read_bytes()).digest())

    def test_partition_folders_and_cleanup(self):
        make_image(self.image, partitioned=True)
        key = self.sessions.mount(str(self.image))["session_id"]
        roots = self.sessions.listing(key, "", 0)["items"]
        self.assertEqual(len(roots), 2)
        for folder in roots:
            files = self.sessions.listing(key, folder["name"] + "/DOCS", 0)
            self.assertEqual(files["items"][0]["name"], "NOTE.TXT")
        self.assertEqual(self.sessions.close_all(), [key])
        self.assertEqual(self.sessions.close_all(), [])

    def test_pagination_keeps_first_entry_of_next_page(self):
        from backend.app.image_reader import Entry, ImageReader
        reader = ImageReader.__new__(ImageReader)
        reader._cursor = None
        def children(path):
            for index in range(1001):
                yield Entry(str(index), False, 10, 0, None)
        with patch.object(reader, "children", side_effect=children) as scan:
            for start in (0, 500, 1000):
                page = reader.listing("", start)
                self.assertEqual(page["items"][0]["name"], str(start))
                self.assertEqual(page["more"], start < 1000)
            scan.assert_called_once_with("")
            self.assertEqual(reader.listing("", 0)["items"][-1]["name"], "499")

    def test_analysis(self):
        import base64
        import time
        key = self.sessions.mount(str(self.image))["session_id"]

        def call(action, **params):
            data = self.sessions.analyze(key, dict(action=action, **params))
            for _ in range(200):
                if data.get("state") != "running":
                    return data
                time.sleep(.01)
                data = self.sessions.analyze(key, {"action": "status"})
            self.fail("analysis did not finish")

        self.assertEqual(call("index")["count"], 2)
        self.assertEqual(call("results", order="size")["items"][0]["name"], "HELLO.TXT")
        self.assertEqual(call("results", category="图片")["total"], 0)
        rows = call("results", query="note", category="文档", order="time")
        path = rows["items"][0]["name"]
        self.assertEqual(path, "DOCS/NOTE.TXT")
        self.assertEqual(base64.b64decode(call("preview", path=path, offset=1)["bytes"]), b"ested")
        self.assertEqual(call("digest", path=path)["sha256"], hashlib.sha256(b"nested").hexdigest())
        with self.assertRaises(ValueError):
            call("preview", path="../test")

    def test_preview_archive_and_image_without_extraction(self):
        import io
        import zipfile
        from PIL import Image
        from unittest.mock import MagicMock
        from backend.app.image_analysis import preview
        reader = MagicMock()
        entry = reader.get.return_value
        entry.directory = False
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("samples/demo.txt", "example")
        entry.size = len(buf.getvalue())
        reader.read.return_value = buf.getvalue()
        items = preview(reader, "demo.zip", 0)["archive"]
        self.assertEqual(items, [{"name": "samples/demo.txt", "size": 7}])
        buf = io.BytesIO()
        Image.new("RGB", (48, 20), "blue").save(buf, format="PNG")
        reader.read.return_value = buf.getvalue()
        entry.size = len(buf.getvalue())
        self.assertIn("thumbnail", preview(reader, "demo.png", 0))

    def test_contiguous_carving_across_block_boundary(self):
        import io
        from unittest.mock import patch
        from PIL import Image
        import threading
        from backend.app.image_carve import carve
        from backend.app.image_reader import ImageReader
        buf = io.BytesIO()
        Image.new("RGB", (32, 16), "green").save(buf, "PNG")
        content = buf.getvalue()
        data = bytearray(self.image.read_bytes())
        offset = 512 * 100 - 2
        data[offset:offset + len(content)] = content
        self.image.write_bytes(data)
        reader = ImageReader(self.image)
        job = {"count": 0}
        with patch("backend.app.image_carve.CHUNK", 51200):
            carve(reader, job, threading.Event())
        self.assertEqual(job["found"], 1)
        path = next(iter(reader.carved))
        self.assertEqual(reader.read(path, 0, len(content)), content)
        output = self.image.with_suffix(".png")
        reader.export(path, str(output))
        self.assertEqual(output.read_bytes(), content)
        reader.close()

    def test_invalid_image_does_not_leak(self):
        self.image.write_bytes(bytes(65536))
        with self.assertRaises(ValueError):
            self.sessions.mount(str(self.image))
        self.assertEqual(self.sessions.sessions, {})
        self.image.unlink()
