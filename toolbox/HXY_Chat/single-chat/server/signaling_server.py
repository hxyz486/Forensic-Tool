"""
WebRTC P2P Chat - Signaling Server + Message Persistence

职责：
1. WebRTC 连接协商阶段的 SDP/ICE 转发（信令）
2. 消息持久化（SQLite）— P2P 直连建立后，客户端将消息副本发至此服务器存储
3. 加入房间时发送历史消息

Usage:
    # 直接运行
    python signaling_server.py

    # 或作为模块导入
    uvicorn signaling_server:app --host 0.0.0.0 --port 8766
"""

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse
from fastapi.websockets import WebSocketDisconnect

app = FastAPI(title="WebRTC Chat Signaling")

# 托管客户端页面 — 通过 http://127.0.0.1:8766 访问，避免 file:// 限制 WebRTC
CLIENT_DIR = Path(__file__).resolve().parent.parent / "client"


@app.get("/")
async def serve_client():
    return FileResponse(str(CLIENT_DIR / "client.html"))

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
DB_DIR = Path(value) / "chat" / "single" if (value := os.environ.get("HXY_DESKTOP_DATA")) else Path(__file__).resolve().parent.parent / "data"
DB_PATH = DB_DIR / "webrtc_chat.db"


def _init_db() -> None:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(DB_PATH), timeout=5) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id          TEXT PRIMARY KEY,
                room_id     TEXT NOT NULL,
                sender      TEXT NOT NULL,
                text        TEXT NOT NULL,
                timestamp   INTEGER NOT NULL
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_room "
            "ON messages(room_id, timestamp DESC)"
        )
        conn.commit()


def _save_message(room_id: str, msg: dict) -> None:
    with sqlite3.connect(str(DB_PATH), timeout=5) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO messages (id, room_id, sender, text, timestamp) "
            "VALUES (?, ?, ?, ?, ?)",
            (msg["id"], room_id, msg["sender"], msg["text"], msg["timestamp"]),
        )
        conn.commit()


def _load_history(room_id: str, limit: int = 200) -> list[dict]:
    if not DB_PATH.exists():
        return []
    with sqlite3.connect(str(DB_PATH), timeout=5) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, sender, text, timestamp FROM messages "
            "WHERE room_id = ? ORDER BY timestamp DESC LIMIT ?",
            (room_id, limit),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]


_init_db()

# ---------------------------------------------------------------------------
# In-memory state
# ---------------------------------------------------------------------------
# rooms: {room_id: [ws_creator, ws_joiner]} — 每个房间最多 2 人
rooms: dict[str, list[WebSocket]] = {}


async def _send(ws: WebSocket, data: dict) -> None:
    """安全地给单个客户端发消息，忽略错误。"""
    try:
        await ws.send_text(json.dumps(data, ensure_ascii=False))
    except Exception:
        pass


async def _broadcast_room(room_id: str, data: dict, exclude: WebSocket | None = None) -> None:
    """给房间内所有（或除 exclude 外）客户端广播。"""
    if room_id not in rooms:
        return
    for ws in rooms[room_id]:
        if ws != exclude:
            await _send(ws, data)


def _room_size(room_id: str) -> int:
    """返回房间内有效连接数，清理断连的 ws。"""
    if room_id not in rooms:
        return 0
    rooms[room_id] = [ws for ws in rooms[room_id] if ws.client_state.name != "DISCONNECTED"]
    return len(rooms[room_id])


@app.websocket("/signal")
async def signal(ws: WebSocket) -> None:
    await ws.accept()
    my_room: str | None = None

    try:
        while True:
            raw = await ws.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue

            msg_type = data.get("type")

            # ---- Create Room ----
            if msg_type == "create":
                # 清理已断开的房间
                stale = [rid for rid in list(rooms) if _room_size(rid) == 0]
                for rid in stale:
                    del rooms[rid]

                room_id = uuid.uuid4().hex[:8]
                rooms[room_id] = [ws]
                my_room = room_id
                await _send(ws, {"type": "created", "room": room_id})
                print(f"[房间] 创建: {room_id}")

            # ---- Join Room ----
            elif msg_type == "join":
                room_id = data.get("room", "").strip()
                if not room_id or room_id not in rooms:
                    await _send(ws, {"type": "error", "text": "房间不存在"})
                    continue
                if _room_size(room_id) >= 2:
                    await _send(ws, {"type": "error", "text": "房间已满"})
                    continue

                rooms[room_id].append(ws)
                my_room = room_id
                await _send(ws, {"type": "joined", "room": room_id})
                # 发送历史消息
                history = _load_history(room_id)
                if history:
                    await _send(ws, {"type": "history", "messages": history})
                # 通知创建者有人加入（触发 offer）
                await _broadcast_room(room_id, {"type": "peer_joined"}, exclude=ws)
                print(f"[房间] 加入: {room_id} ({_room_size(room_id)}人)")

            # ---- WebRTC Signaling Relay ----
            elif msg_type in ("offer", "answer", "ice"):
                if my_room and my_room in rooms:
                    # 转发给房间内另一个人
                    await _broadcast_room(my_room, data, exclude=ws)
                else:
                    await _send(ws, {"type": "error", "text": "不在任何房间中"})

            # ---- Message Persistence ----
            elif msg_type == "store_message" and my_room:
                msg = data.get("message", {})
                if msg.get("text", "").strip():
                    msg.setdefault("id", uuid.uuid4().hex[:12])
                    msg.setdefault("timestamp", int(time.time()))
                    _save_message(my_room, msg)
                    print(f"[消息] 已存储: {msg.get('sender','?')}: {msg.get('text','')[:40]}")

    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        if my_room and my_room in rooms:
            _room_size(my_room)  # 清理断连
            if rooms.get(my_room):
                await _broadcast_room(my_room, {"type": "peer_left"})
            else:
                del rooms[my_room]
                print(f"[房间] 销毁: {my_room}")


if __name__ == "__main__":
    import subprocess
    import sys

    print("=" * 50)
    print("  WebRTC Chat - Signaling Server")
    print("=" * 50)
    print()

    # 清理旧进程
    if sys.platform == "win32":
        try:
            result = subprocess.run(
                ["netstat", "-ano"], capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.splitlines():
                if ":8766" in line and "LISTENING" in line:
                    pid = line.strip().split()[-1]
                    subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)
                    print(f"已清理旧进程 (PID {pid})")
                    break
        except Exception:
            pass

    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8766, log_level="info")
