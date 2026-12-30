"""Exercise the local Markdown vault without opening the user's notebook."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from backend.app import main


class NotebookTests(unittest.TestCase):
    def setUp(self):
        vault = tempfile.TemporaryDirectory()
        self.addCleanup(vault.cleanup)
        self.root = Path(vault.name).resolve()
        active = patch.object(main, "_ensure_notebook_ready", return_value=self.root)
        active.start()
        self.addCleanup(active.stop)
        self.addCleanup(main._indexed_note.cache_clear)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def test_default_extension_and_legacy_notes(self):
        for name, target in [("工作日志", "工作日志.md"), ("旧版.txt", "旧版.txt"), ("foo.markdown", "foo.markdown")]:
            result = self.client.post("/api/notebook/create", json={"name": name})
            self.assertEqual(result.json()["path"], target)
            self.assertTrue((self.root / target).is_file())

    def test_incremental_index(self):
        path = self.root / "文档.md"
        path.write_text("# 记录\n[[计划|安排]] [[计划#清单]] #项目/进度 #项目/进度\n"
                        "`[[忽略]]`\n```py\n[[示例]] #标签\n```\n![[照片.png]]", encoding="utf8")
        (self.root / "计划.txt").write_text("内容", encoding="utf8")
        with patch.object(main, "_read_notebook_text", wraps=main._read_notebook_text) as read:
            self.assertEqual(main.notebook_index()["文档.md"], {"links": ["计划"], "tags": ["项目/进度"]})
            main.notebook_index()
            self.assertEqual(read.call_count, 2)
            path.write_text("[[其他]]", encoding="utf8")
            self.assertEqual(main.notebook_index()["文档.md"]["links"], ["其他"])
            self.assertEqual(read.call_count, 3)

    def test_conflict_and_atomic_write(self):
        path = self.root / "日志.md"
        path.write_text("初始", encoding="utf8")
        previous = main.notebook_read(path.name)
        path.write_text("其他编辑器", encoding="utf8")
        payload = {"path": path.name, "expected_modified_ns": str(int(previous["revision"]) - 1), "content": "[[日志]]"}
        response = self.client.post("/api/notebook/save", json=payload)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(path.read_text("utf8"), "其他编辑器")
        self.assertEqual(list(self.root.iterdir()), [path])
        response = self.client.post("/api/notebook/save", json={**payload, "force": True})
        self.assertEqual(response.json()["metadata"]["links"], ["日志"])
        self.assertEqual(main.notebook_read(path.name)["revision"], response.json()["revision"])
        self.assertEqual(path.read_text("utf8"), "[[日志]]")

    def test_local_images(self):
        image = io.BytesIO()
        Image.new("RGB", (14, 20)).save(image, "PNG")
        result = self.client.post("/api/notebook/paste", content=image.getvalue())
        name = result.json()["name"]
        response = self.client.get("/api/notebook/image", params={"path": name})
        self.assertEqual(response.content, image.getvalue())
        self.assertEqual(self.client.post("/api/notebook/paste", content=b"bad").status_code, 400)
        for path in ("../escape.png", "C:/escape.png", "//outside/photo.png"):
            self.assertEqual(self.client.get("/api/notebook/image", params={"path": path}).status_code, 400)
        self.assertEqual(self.client.post("/api/notebook/paste?parent=..", content=image.getvalue()).status_code, 400)
        self.assertFalse(main.notebook_tree()["children"])
