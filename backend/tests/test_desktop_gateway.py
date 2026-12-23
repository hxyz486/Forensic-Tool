import unittest

from fastapi import FastAPI, Request, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from scripts.desktop_backend import DesktopGateway


class DesktopGatewayTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()

        @app.get('/api/probe')
        async def probe(request: Request):
            return {'path': request.url.path, 'query': request.query_params.get('value')}

        @app.websocket('/ws/probe/{value}')
        async def window_socket(socket: WebSocket, value: str):
            await socket.accept()
            await socket.send_text(value)

        gateway = DesktopGateway(app, 14271, 'test-token')
        self.client = TestClient(gateway, base_url='http://127.0.0.1:14271')

    def test_http_routes_require_the_prefix_and_a_local_origin(self):
        url = '/test-token/api/probe?value=one%20two'
        response = self.client.get(url, headers={'Origin': 'http://tauri.localhost'})
        self.assertEqual(response.json(), {'path': '/api/probe', 'query': 'one two'})
        self.assertEqual(response.headers['referrer-policy'], 'no-referrer')
        self.assertEqual(self.client.get('/api/probe').status_code, 404)
        self.assertEqual(self.client.get(url, headers={'Origin': 'https://example.test'}).status_code, 404)
        self.assertEqual(self.client.get(url, headers={'Host': 'example.test'}).status_code, 404)

    def test_websocket_routes_require_the_prefix_and_preserve_the_path(self):
        headers = {'Host': '127.0.0.1:14271', 'Origin': 'http://tauri.localhost'}
        with self.client.websocket_connect('/test-token/ws/probe/sample', headers=headers) as websocket:
            self.assertEqual(websocket.receive_text(), 'sample')
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect('/ws/probe/sample', headers=headers):
                pass
