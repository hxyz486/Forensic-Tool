"""Exercise the local plain-text notebook without opening the user's notebook."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import main


class NotebookTests(unittest.TestCase):
    def setUp(self):
        vault = tempfile.TemporaryDirectory()
        self.addCleanup(vault.cleanup)
        self.root = Path(vault.name).resolve()
        active = patch.object(main, "_ensure_notebook_ready", return_value=self.root)
        active.start()
        self.addCleanup(active.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def test_new_notes_are_text(self):
        self.assertEqual(main.notebook_status()["editor"], "txt")
        for name, target in [("工作日志", "工作日志.txt"), ("普通.txt", "普通.txt"),
                             ("foo.markdown", "foo.txt"), ("调查.1", "调查.1.txt"), ("a.md", "a.txt")]:
            result = self.client.post("/api/notebook/create", json={"name": name})
            self.assertEqual(result.json()["path"], target)
            self.assertEqual((self.root / target).read_bytes(), b"")

    def test_old_notes_stay_literal(self):
        content = "# 日志\n[[计划]] #标签\n- [ ] 文本 **原样**"
        for suffix in [".md", ".markdown", ".txt"]:
            path = self.root / ("旧笔记" + suffix)
            path.write_bytes(content.encode())
            item = main.notebook_read(path.name)
            self.assertEqual(item["content"], content)
            response = self.client.post("/api/notebook/save", json={
                "path": path.name, "content": content + "\n一行", "expected_modified_ns": item["revision"],
            })
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("metadata", response.json())
            self.assertEqual(path.read_text("utf8"), content + "\n一行")
        self.assertEqual(len(main.notebook_search("[[计划]]")["results"]), 3)

    def test_chinese_text_encodings(self):
        path = self.root / "日志.txt"
        for codec in ["utf-8", "utf-8-sig", "utf-16", "gb18030"]:
            path.write_bytes("中文测试".encode(codec))
            self.assertEqual(main.notebook_read(path.name)["content"], "中文测试")

    def test_no_markdown_services(self):
        for route in ["index", "image"]:
            self.assertEqual(self.client.get("/api/notebook/" + route).status_code, 404)
        self.assertEqual(self.client.post("/api/notebook/paste", content=b"image").status_code, 404)

    def test_reject_outside_paths(self):
        for path in ("../escape.txt", "C:/escape.txt"):
            self.assertEqual(self.client.get("/api/notebook/read", params={"path": path}).status_code, 400)
        self.assertEqual(self.client.post("/api/notebook/create", json={"parent": "..", "name": "escape"}).status_code, 400)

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
        self.assertNotIn("metadata", response.json())
        self.assertEqual(main.notebook_read(path.name)["revision"], response.json()["revision"])
        self.assertEqual(path.read_text("utf8"), "[[日志]]")
