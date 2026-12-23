# -*- coding: utf-8 -*-
"""MCP stdio bridge for HXY Tool.

The server speaks Model Context Protocol over stdio and forwards tool calls to
the local HXY backend. Keep stdout reserved for MCP frames only.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


SERVER_NAME = "hxy-mcp-service"
SERVER_VERSION = "1.0.0"
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
BASE_URL = os.environ.get("HXY_MCP_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
MAX_RESPONSE_CHARS = int(os.environ.get("HXY_MCP_MAX_RESPONSE_CHARS", "60000") or "60000")


class BridgeError(RuntimeError):
    pass


def _json_text(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, indent=2)
    if len(text) > MAX_RESPONSE_CHARS:
        suffix = f"\n\n... 已截断，原始长度 {len(text)} 字符。可调大 HXY_MCP_MAX_RESPONSE_CHARS。"
        text = text[: max(0, MAX_RESPONSE_CHARS - len(suffix))] + suffix
    return text


def _tool_result(value: Any, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": _json_text(value)}],
        "isError": bool(is_error),
    }


def _read_frame() -> dict[str, Any] | None:
    headers: dict[str, str] = {}
    while True:
        line = sys.stdin.buffer.readline()
        if line == b"":
            return None
        if line in (b"\r\n", b"\n"):
            break
        key, sep, value = line.decode("ascii", errors="replace").partition(":")
        if sep:
            headers[key.strip().lower()] = value.strip()

    length_text = headers.get("content-length")
    if not length_text:
        raise BridgeError("missing Content-Length")
    body = sys.stdin.buffer.read(int(length_text))
    if not body:
        return None
    return json.loads(body.decode("utf-8"))


def _write_frame(payload: dict[str, Any]) -> None:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    sys.stdout.buffer.write(f"Content-Length: {len(data)}\r\n\r\n".encode("ascii"))
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def _safe_api_path(path: str) -> str:
    if not isinstance(path, str) or not path.startswith("/api/"):
        raise BridgeError("path 必须是 /api/ 开头的本地后端路径")
    if "://" in path or "\r" in path or "\n" in path or path.startswith("//"):
        raise BridgeError("path 只能是本地 API 相对路径，不能包含 URL 或换行")
    return path


def _timeout(value: Any, default: int = 30) -> int:
    try:
        number = int(value)
    except Exception:
        return default
    return max(1, min(number, 86400))


def _parse_http_body(raw: bytes) -> Any:
    text = raw.decode("utf-8", errors="replace")
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _http_json(
    method: str,
    path: str,
    *,
    query: dict[str, Any] | None = None,
    body: Any = None,
    timeout: int = 30,
) -> Any:
    path = _safe_api_path(path)
    url = BASE_URL + path
    if query:
        clean_query = {key: value for key, value in query.items() if value is not None and value != ""}
        if clean_query:
            url += "?" + urllib.parse.urlencode(clean_query, doseq=True)

    data = None
    headers = {"User-Agent": f"{SERVER_NAME}/{SERVER_VERSION}"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"

    request = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            status = response.status
    except urllib.error.HTTPError as exc:
        parsed = _parse_http_body(exc.read())
        raise BridgeError(f"HTTP {exc.code}: {json.dumps(parsed, ensure_ascii=False)}") from exc
    except urllib.error.URLError as exc:
        raise BridgeError(f"无法连接 HXY 后端 {BASE_URL}：{exc.reason}") from exc

    return {"status_code": status, "data": _parse_http_body(raw)}


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def _object(desc: str) -> dict[str, Any]:
    return {"type": "object", "description": desc, "additionalProperties": True}


def _string(desc: str, default: str | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "string", "description": desc}
    if default is not None:
        schema["default"] = default
    return schema


def _integer(desc: str, default: int | None = None, minimum: int | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "integer", "description": desc}
    if default is not None:
        schema["default"] = default
    if minimum is not None:
        schema["minimum"] = minimum
    return schema


def _boolean(desc: str, default: bool | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "boolean", "description": desc}
    if default is not None:
        schema["default"] = default
    return schema


TOOLS: list[dict[str, Any]] = [
    {"name": "hxy_health", "description": "检查 HXY 后端是否在线。", "inputSchema": _schema({})},
    {
        "name": "hxy_list_tools",
        "description": "列出软件内置分类与任务卡，可按 category 过滤。",
        "inputSchema": _schema({"category": _string("分类 ID，可留空。")}),
    },
    {
        "name": "hxy_api_get",
        "description": "调用 HXY 本地后端 GET 接口。path 只能是 /api/ 开头的相对路径。",
        "inputSchema": _schema(
            {
                "path": _string("例如 /api/disk/aim/status。"),
                "query": _object("查询参数。"),
                "timeout_seconds": _integer("超时秒数。", 30, 1),
            },
            ["path"],
        ),
    },
    {
        "name": "hxy_api_post",
        "description": "调用 HXY 本地后端 POST 接口。path 只能是 /api/ 开头的相对路径。",
        "inputSchema": _schema(
            {
                "path": _string("例如 /api/files/search。"),
                "body": _object("JSON 请求体。"),
                "timeout_seconds": _integer("超时秒数。", 30, 1),
            },
            ["path"],
        ),
    },
    {
        "name": "hxy_file_search",
        "description": "调用全局搜索，支持文件名关键字、扩展名、大小和深度过滤。",
        "inputSchema": _schema(
            {
                "root_path": _string("搜索范围，__ALL_DRIVES__ 表示整台电脑。", "__ALL_DRIVES__"),
                "query": _string("搜索关键字。", ""),
                "extensions": _string("扩展名过滤，例如 jpg,png,pdf。", ""),
                "include_files": _boolean("包含文件。", True),
                "include_dirs": _boolean("包含文件夹。", True),
                "case_sensitive": _boolean("区分大小写。", False),
                "max_results": _integer("最大结果数。", 500, 1),
                "max_depth": _integer("扫描深度，0 表示不限。", 0, 0),
                "min_size": _integer("最小大小字节。", 0, 0),
                "max_size": _integer("最大大小字节，0 表示不限。", 0, 0),
            },
        ),
    },
    {"name": "hxy_aim_status", "description": "查看 Arsenal Image Mounter 状态。", "inputSchema": _schema({})},
    {
        "name": "hxy_aim_mount",
        "description": "使用 Arsenal Image Mounter 挂载磁盘镜像。",
        "inputSchema": _schema(
            {
                "image_path": _string("磁盘镜像路径。"),
                "read_only": _boolean("只读挂载。", True),
                "fake_signature": _boolean("使用 fake signature。", True),
                "stage_to_local": _boolean("先缓存到本地。", False),
                "timeout_seconds": _integer("超时秒数。", 1800, 1),
            },
            ["image_path"],
        ),
    },
    {
        "name": "hxy_aim_dismount",
        "description": "卸载 AIM 挂载的磁盘镜像。",
        "inputSchema": _schema(
            {
                "image_path": _string("镜像路径，可留空。", ""),
                "device_path": _string("设备路径，可留空。", ""),
                "strategy": _string("卸载策略。", "aim"),
                "timeout_seconds": _integer("超时秒数。", 300, 1),
            },
        ),
    },
    {"name": "hxy_cleanup", "description": "触发软件清理逻辑，尝试释放 AIM、聊天服务等运行时进程。", "inputSchema": _schema({})},
]


def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    args = args or {}
    try:
        if name == "hxy_health":
            return _tool_result(_http_json("GET", "/api/health"))
        if name == "hxy_list_tools":
            return _tool_result(_http_json("GET", "/api/tools", query={"category": args.get("category")}))
        if name == "hxy_api_get":
            return _tool_result(_http_json("GET", str(args.get("path", "")), query=args.get("query") or {}, timeout=_timeout(args.get("timeout_seconds"), 30)))
        if name == "hxy_api_post":
            return _tool_result(_http_json("POST", str(args.get("path", "")), body=args.get("body") or {}, timeout=_timeout(args.get("timeout_seconds"), 30)))
        if name == "hxy_file_search":
            body = {
                "root_path": args.get("root_path", "__ALL_DRIVES__"),
                "query": args.get("query", ""),
                "extensions": args.get("extensions", ""),
                "include_files": args.get("include_files", True),
                "include_dirs": args.get("include_dirs", True),
                "case_sensitive": args.get("case_sensitive", False),
                "max_results": args.get("max_results", 500),
                "max_depth": args.get("max_depth", 0),
                "min_size": args.get("min_size", 0),
                "max_size": args.get("max_size", 0),
            }
            return _tool_result(_http_json("POST", "/api/files/search", body=body, timeout=120))
        if name == "hxy_aim_status":
            return _tool_result(_http_json("GET", "/api/disk/aim/status"))
        if name == "hxy_aim_mount":
            return _tool_result(_http_json("POST", "/api/disk/aim/mount", body=args, timeout=_timeout(args.get("timeout_seconds"), 1800)))
        if name == "hxy_aim_dismount":
            return _tool_result(_http_json("POST", "/api/disk/aim/dismount", body=args, timeout=_timeout(args.get("timeout_seconds"), 300)))
        if name == "hxy_cleanup":
            return _tool_result(_http_json("POST", "/api/system/cleanup", body={}, timeout=600))
        return _tool_result({"error": f"未知工具：{name}"}, True)
    except Exception as exc:
        return _tool_result({"error": str(exc), "tool": name, "base_url": BASE_URL}, True)


def _resource_list() -> dict[str, Any]:
    return {
        "resources": [
            {"uri": "hxy://status", "name": "HXY backend status", "description": "HXY 后端健康状态。", "mimeType": "application/json"},
            {"uri": "hxy://tools", "name": "HXY tool catalog", "description": "HXY 软件任务卡目录。", "mimeType": "application/json"},
        ]
    }


def _resource_read(uri: str) -> dict[str, Any]:
    if uri == "hxy://status":
        data = _http_json("GET", "/api/health")
    elif uri == "hxy://tools":
        data = _http_json("GET", "/api/tools")
    else:
        raise BridgeError(f"未知资源：{uri}")
    return {"contents": [{"uri": uri, "mimeType": "application/json", "text": _json_text(data)}]}


def _prompt_list() -> dict[str, Any]:
    return {
        "prompts": [
            {
                "name": "hxy-forensics-operator",
                "description": "指导 AI 作为 HXY 工具箱取证助手使用内置工具。",
                "arguments": [{"name": "goal", "description": "本次分析目标。", "required": False}],
            }
        ]
    }


def _prompt_get(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name != "hxy-forensics-operator":
        raise BridgeError(f"未知 prompt：{name}")
    goal = (args or {}).get("goal") or "协助用户完成取证与工具箱操作。"
    text = (
        "你是 HXY MCP服务的外部取证助手。优先使用 HXY MCP 工具调用软件内置能力，"
        "包括 AIM 磁盘挂载和全局搜索。"
        "对磁盘镜像保持只读优先；进行挂载、卸载、扫描或长任务前说明目标和输出。"
        "遇到后端未启动、权限不足或工具缺失时，给出明确下一步。"
        f"当前目标：{goal}"
    )
    return {"description": "HXY 工具箱取证助手设定", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}


def _handle(request: dict[str, Any]) -> dict[str, Any] | None:
    method = request.get("method")
    request_id = request.get("id")
    params = request.get("params") or {}

    if request_id is None:
        return None

    try:
        if method == "initialize":
            result = {
                "protocolVersion": params.get("protocolVersion") or "2024-11-05",
                "capabilities": {"tools": {"listChanged": False}, "resources": {}, "prompts": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION, "websiteUrl": "https://github.com/hxyz486/Forensic-Tool/tree/v1.0.0"},
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            result = _call_tool(str(params.get("name", "")), params.get("arguments") or {})
        elif method == "resources/list":
            result = _resource_list()
        elif method == "resources/read":
            result = _resource_read(str(params.get("uri", "")))
        elif method == "prompts/list":
            result = _prompt_list()
        elif method == "prompts/get":
            result = _prompt_get(str(params.get("name", "")), params.get("arguments") or {})
        else:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": f"method not found: {method}"}}
        return {"jsonrpc": "2.0", "id": request_id, "result": result}
    except Exception as exc:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32603, "message": str(exc)}}


def handle_jsonrpc_payload(payload: Any) -> Any | None:
    """Handle one MCP JSON-RPC payload for stdio and HTTP transports."""
    if isinstance(payload, list):
        if not payload:
            return _invalid_request(None)
        responses = [response for item in payload for response in [_handle(item) if isinstance(item, dict) else _invalid_request(None)] if response is not None]
        return responses or None
    if isinstance(payload, dict):
        return _handle(payload)
    return _invalid_request(None)


def _invalid_request(request_id: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32600, "message": "invalid JSON-RPC request"}}


def main() -> int:
    while True:
        try:
            request = _read_frame()
            if request is None:
                return 0
            response = handle_jsonrpc_payload(request)
            if response is not None:
                _write_frame(response)
        except Exception:
            print(traceback.format_exc(), file=sys.stderr)
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
