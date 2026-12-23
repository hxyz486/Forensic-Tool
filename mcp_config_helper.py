# -*- coding: utf-8 -*-
"""Generate copy-ready MCP client configuration for HXY Tool."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any


DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_MAX_RESPONSE_CHARS = "60000"
SERVER_KEY = "hxy-mcp-service"
HTTP_SERVER_KEY = "hxy-mcp-http"


def _app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def build_mcp_config() -> dict[str, Any]:
    root = _app_root()
    base_url = os.environ.get("HXY_MCP_BASE_URL", DEFAULT_BASE_URL)
    max_chars = os.environ.get("HXY_MCP_MAX_RESPONSE_CHARS", DEFAULT_MAX_RESPONSE_CHARS)

    if getattr(sys, "frozen", False):
        command = str(Path(sys.executable).resolve())
        args = ["--mcp-service"]
    else:
        command = str(Path(sys.executable).resolve())
        args = [str(root / "main.py"), "--mcp-service"]

    return {
        "mcpServers": {
            SERVER_KEY: {
                "command": command,
                "args": args,
                "env": {
                    "HXY_MCP_BASE_URL": base_url,
                    "HXY_MCP_MAX_RESPONSE_CHARS": max_chars,
                },
            }
        }
    }


def build_mcp_http_config() -> dict[str, Any]:
    base_url = os.environ.get("HXY_MCP_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    return {
        "mcpServers": {
            HTTP_SERVER_KEY: {
                "type": "http",
                "url": f"{base_url}/mcp",
                "transport": "streamable-http",
            }
        }
    }


def render_copy_text(json_only: bool = False) -> str:
    stdio_config = build_mcp_config()
    http_config = build_mcp_http_config()
    json_text = json.dumps(stdio_config, ensure_ascii=False, indent=2)
    http_json_text = json.dumps(http_config, ensure_ascii=False, indent=2)
    if json_only:
        return json_text

    root = _app_root()
    entry = stdio_config["mcpServers"][SERVER_KEY]
    http_entry = http_config["mcpServers"][HTTP_SERVER_KEY]
    return "\n".join(
        [
            "HXY MCP服务配置已自动生成。",
            "",
            f"软件目录: {root}",
            f"HTTP MCP端点: {http_entry['url']}",
            f"启动命令: {entry['command']}",
            f"启动参数: {entry['args']}",
            "",
            "推荐：支持 HTTP MCP / Streamable HTTP 的客户端使用下面这段：",
            "",
            http_json_text,
            "",
            "兼容：只支持 stdio 的客户端使用下面这段：",
            "",
            json_text,
            "",
            "提示: 正常打开 HXY 软件后，GUI 与 HTTP MCP 会共用同一个本地后端。",
        ]
    )


def main(json_only: bool = False) -> int:
    print(render_copy_text(json_only=json_only))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(json_only="--json" in sys.argv))
