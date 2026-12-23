"""Run the existing HXY backend as a local child of the Tauri app."""

import asyncio
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sys
import threading

import uvicorn


def write_json(path, data):
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(data), encoding='utf-8')
    temporary.replace(path)


def open_listener(profile):
    try:
        previous = json.loads(profile.read_text(encoding='utf-8'))
        port = int(previous['port'])
        token = previous['token']
        if not 1024 <= port <= 65535 or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
            raise ValueError('Invalid desktop backend profile')
    except (OSError, ValueError, KeyError, TypeError):
        port, token = 0, secrets.token_urlsafe(32)

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        listener.bind(('127.0.0.1', port))
    except OSError:
        listener.bind(('127.0.0.1', 0))
    port = listener.getsockname()[1]
    listener.set_inheritable(False)
    write_json(profile, {'port': port, 'token': token})
    return listener, port, token


class DesktopGateway:
    def __init__(self, app, port, token):
        self.app = app
        self.host = f'127.0.0.1:{port}'.encode()
        self.prefix = '/' + token
        self.origins = {
            b'http://' + self.host,
            b'http://tauri.localhost', b'https://tauri.localhost', b'tauri://localhost',
            b'http://127.0.0.1:1420',
        }

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            await self.app(scope, receive, send)
            return

        headers = dict(scope['headers'])
        path = scope['path']
        token, _, suffix = path.lstrip('/').partition('/')
        valid = (
            bool(suffix) and path.startswith(self.prefix + '/')
            and headers.get(b'host') == self.host
            and (b'origin' not in headers or headers[b'origin'] in self.origins)
        )
        if not valid:
            if scope['type'] == 'websocket':
                await send({'type': 'websocket.close', 'code': 1008})
            else:
                await send({'type': 'http.response.start', 'status': 404, 'headers': []})
                await send({'type': 'http.response.body', 'body': b'Not Found'})
            return

        forwarded = dict(scope, path='/' + suffix, root_path=self.prefix)
        if 'raw_path' in scope:
            forwarded['raw_path'] = scope['raw_path'][len(token) + 1:]

        async def send_with_policy(message):
            if message['type'] == 'http.response.start':
                message = dict(message, headers=[*message.get('headers', []), (b'referrer-policy', b'no-referrer')])
            await send(message)

        await self.app(forwarded, receive, send_with_policy)


def parent_pipe():
    # Keep the lifetime signal private to the watcher. CLI tools should receive EOF on stdin.
    descriptor = sys.stdin.fileno()
    pipe = os.fdopen(os.dup(descriptor), 'rb')
    try:
        with open(os.devnull, 'rb') as empty:
            os.dup2(empty.fileno(), descriptor)
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            import msvcrt

            set_handle = ctypes.WinDLL('kernel32', use_last_error=True).SetStdHandle
            set_handle.argtypes = (wintypes.DWORD, wintypes.HANDLE)
            set_handle.restype = wintypes.BOOL
            if not set_handle(0xFFFFFFF6, msvcrt.get_osfhandle(descriptor)):
                raise ctypes.WinError(ctypes.get_last_error())
    except Exception:
        pipe.close()
        raise
    return pipe


async def serve(listener, port, token, ready):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    os.environ['HXY_MCP_BASE_URL'] = f'http://127.0.0.1:{port}/{token}'
    from backend.app.main import app

    gateway = DesktopGateway(app, port, token)
    server = uvicorn.Server(uvicorn.Config(gateway, access_log=False, timeout_graceful_shutdown=3))

    def watch_parent(pipe):
        with pipe:
            pipe.read(1)
        server.should_exit = True

    threading.Thread(target=watch_parent, args=(parent_pipe(),), daemon=True).start()
    task = asyncio.create_task(server.serve(sockets=[listener]))
    while not server.started and not task.done():
        await asyncio.sleep(0.03)
    if server.started and not server.should_exit:
        write_json(ready, {'base_url': os.environ['HXY_MCP_BASE_URL']})
    await task


if __name__ == '__main__':
    ready_path, profile_path = map(Path, sys.argv[1:])
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    sock, bound_port, session_token = open_listener(profile_path)
    with sock:
        asyncio.run(serve(sock, bound_port, session_token, ready_path))
