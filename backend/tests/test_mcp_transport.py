import json
from pathlib import Path
import subprocess
import sys
import unittest


class TransportTests(unittest.TestCase):
    def test_stdio_newlines_and_legacy_content_length(self):
        entry = Path(__file__).resolve().parents[2] / "main.py"
        init = b'{"jsonrpc":"2.0","method":"initialize","id":1}'
        notify = b'{"jsonrpc":"2.0","method":"notifications/initialized"}'
        tools = b'{"jsonrpc":"2.0","method":"tools/list","id":2}'
        ping = b'{"jsonrpc":"2.0","method":"ping","id":3}'
        frames = b"\n".join((init, notify, tools)) + b"\nContent-Length: %d\r\n\r\n" % len(ping) + ping
        data = subprocess.check_output([sys.executable, "-B", entry, "--mcp-service"], input=frames, timeout=8)
        first, second, legacy = data.split(b"\n", 2)
        self.assertEqual(json.loads(first)["id"], 1)
        names = {item["name"] for item in json.loads(second)["result"]["tools"]}
        self.assertTrue({"hxy_disk_mount", "hxy_disk_export", "hxy_disk_dismount"} <= names)
        header, body = legacy.split(b"\r\n\r\n", 1)
        self.assertEqual(header, b"Content-Length: %d" % len(body))
        self.assertEqual(json.loads(body)["id"], 3)
