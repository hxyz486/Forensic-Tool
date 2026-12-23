"""
Standalone local-only WebSocket chat server using FastAPI + uvicorn.

Usage:
    # Run directly:
    python chat_server.py

    # Start programmatically:
    from chat_server import start_chat_server
    thread = start_chat_server()
    # ... do other work ...
    # Server runs on ws://127.0.0.1:8765/ws

Protocol:
    Client connects to /ws, then sends:
        {"type": "join", "username": "Alice"}
    Server replies with full history:
        {"type": "history", "messages": [...]}
    Client sends chat messages:
        {"type": "message", "text": "Hello!"}
    Server broadcasts to all connected clients:
        {"id": "...", "username": "Alice", "text": "Hello!", "type": "message", "timestamp": 1700000000}
    System messages (join/leave) have username "系统" and type "system".
"""

import asyncio
import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, WebSocket
from fastapi.websockets import WebSocketDisconnect

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
DB_DIR = Path(value) / "chat" / "group" if (value := os.environ.get("HXY_DESKTOP_DATA")) else Path(__file__).resolve().parent.parent / "database"
DB_PATH = DB_DIR / "chat.db"


def _init_db() -> None:
    """Create database directory and messages table if not exists."""
    DB_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(DB_PATH), timeout=5) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id          TEXT PRIMARY KEY,
                username    TEXT NOT NULL,
                text        TEXT NOT NULL,
                type        TEXT NOT NULL DEFAULT 'message',
                timestamp   INTEGER NOT NULL
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_timestamp ON messages(timestamp DESC)"
        )
        conn.commit()


def _load_history(limit: int = 200) -> list[dict]:
    """Load most recent messages from database (chronological order)."""
    if not DB_PATH.exists():
        return []
    with sqlite3.connect(str(DB_PATH), timeout=5) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM messages ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]


def _save_message_to_db(msg: dict) -> None:
    """Persist a single message to the database."""
    with sqlite3.connect(str(DB_PATH), timeout=5) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            "INSERT OR REPLACE INTO messages (id, username, text, type, timestamp) "
            "VALUES (?, ?, ?, ?, ?)",
            (msg["id"], msg["username"], msg["text"], msg["type"], msg["timestamp"]),
        )
        conn.commit()


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MAX_USERNAME_LENGTH = 30
MAX_MESSAGE_LENGTH = 2000
MAX_HISTORY = 200

# ---------------------------------------------------------------------------
# Server data (in-memory)
# ---------------------------------------------------------------------------
_init_db()
connected_clients: dict[str, WebSocket] = {}
message_history: list[dict] = _load_history(MAX_HISTORY)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _make_message(username: str, text: str, msg_type: str) -> dict:
    """Create a standard message dict."""
    return {
        "id": uuid.uuid4().hex[:12],
        "username": username,
        "text": text,
        "type": msg_type,
        "timestamp": int(time.time()),
    }


def _add_to_history(msg: dict) -> None:
    """Push message to history, trimming to max size, and persist to DB."""
    message_history.append(msg)
    if len(message_history) > MAX_HISTORY:
        del message_history[: len(message_history) - MAX_HISTORY]
    _save_message_to_db(msg)


async def _broadcast(msg: dict) -> None:
    """Send message to every connected client; purge dead ones."""
    dead_clients: list[str] = []
    payload = json.dumps(msg, ensure_ascii=False)
    for client_id, ws in connected_clients.items():
        try:
            await ws.send_text(payload)
        except Exception:
            dead_clients.append(client_id)
    for dead_id in dead_clients:
        connected_clients.pop(dead_id, None)


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
app = FastAPI()


@app.websocket("/ws")
async def ws_chat(ws: WebSocket) -> None:
    await ws.accept()
    client_id = uuid.uuid4().hex[:12]
    connected_clients[client_id] = ws
    username: Optional[str] = None

    try:
        while True:
            raw = await ws.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue  # silently ignore malformed JSON

            msg_type = data.get("type", "")

            # ---- JOIN ------------------------------------------------------
            if msg_type == "join" and username is None:
                raw_username = str(data.get("username", "")).strip()
                username = (
                    raw_username[:MAX_USERNAME_LENGTH]
                    if raw_username
                    else f"用户{client_id[-4:]}"
                )
                # Send history
                await ws.send_text(
                    json.dumps({"type": "history", "messages": message_history}, ensure_ascii=False)
                )
                # Broadcast system join
                sys_msg = _make_message("系统", f"{username} 加入了聊天", "system")
                _add_to_history(sys_msg)
                await _broadcast(sys_msg)

            # ---- MESSAGE ---------------------------------------------------
            elif msg_type == "message" and username is not None:
                text = str(data.get("text", ""))[:MAX_MESSAGE_LENGTH]
                if not text.strip():
                    continue
                chat_msg = _make_message(username, text, "message")
                _add_to_history(chat_msg)
                await _broadcast(chat_msg)

    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        # Cleanup on disconnect
        connected_clients.pop(client_id, None)
        if username:
            leave_msg = _make_message("系统", f"{username} 离开了聊天", "system")
            _add_to_history(leave_msg)
            await _broadcast(leave_msg)


# ---------------------------------------------------------------------------
# Programmatic start (import-friendly)
# ---------------------------------------------------------------------------
def start_chat_server() -> threading.Thread:
    """Start the chat server in a background thread.

    Returns the daemon thread so the caller can join if needed.
    Equivalent Uvicorn command:
        uvicorn chat_server:app --host 127.0.0.1 --port 8765
    """
    import uvicorn

    thread = threading.Thread(
        target=uvicorn.run,
        args=(app,),
        kwargs={"host": "0.0.0.0", "port": 8765, "log_level": "info"},
        daemon=True,
    )
    thread.start()
    return thread


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import atexit
    import os
    import signal
    import subprocess
    import sys
    import uvicorn

    # Kill any orphan process occupying port 8765
    if sys.platform == "win32":
        try:
            result = subprocess.run(
                ["netstat", "-ano"],
                capture_output=True, text=True, timeout=5,
            )
            for line in result.stdout.splitlines():
                if ":8765" in line and "LISTENING" in line:
                    parts = line.strip().split()
                    pid = parts[-1]
                    subprocess.run(["taskkill", "/F", "/PID", pid],
                                   capture_output=True)
                    print(f"已清理旧进程 (PID {pid})")
                    break
        except Exception:
            pass

    def _cleanup():
        print("\n正在关闭服务器...")

    atexit.register(_cleanup)
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    uvicorn.run(app, host="0.0.0.0", port=8765, log_level="info")
