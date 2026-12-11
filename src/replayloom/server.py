"""JSON operations for worker and trainer clients."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .app import COMMANDS, apply
from .contracts import DeskError, encode, require


MAX_BODY_BYTES = 262_144


def content_length(headers):
    header = headers.get('Content-Length')
    require(header is not None, 'content length required', 411)
    require(header.isascii() and header.isdecimal() and len(header) <= 9,
            'invalid content length', 400)
    length = int(header)
    require(0 < length <= MAX_BODY_BYTES, 'invalid body length', 413)
    return length


def make_server(store, host, port):
    class DeskHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def reply(self, status, payload):
            body = encode(payload).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == '/healthz':
                with store.connect() as db:
                    db.execute('SELECT 1').fetchone()
                self.reply(200, {'status': 'ok'})
            elif path in ('/routes', '/v1/commands'):
                self.reply(200, {'commands': sorted(COMMANDS)})
            else:
                self.reply(404, {'error': 'invalid path'})

        def do_POST(self):
            try:
                path = urlsplit(self.path).path
                require(path.startswith('/v1/'), 'invalid path', 404)
                operation = path.removeprefix('/v1/')
                require(operation in COMMANDS, 'unknown desk operation', 404)
                content_type = self.headers.get_content_type()
                require(content_type == 'application/json', 'expected JSON body', 415)
                length = content_length(self.headers)
                raw = self.rfile.read(length)
                require(len(raw) == length, 'incomplete request body')
                packet = json.loads(raw)
                self.reply(200, apply(store, operation, packet))
            except DeskError as exc:
                self.reply(exc.status, {'error': str(exc)})
            except (UnicodeError, ValueError):
                self.reply(400, {'error': 'malformed JSON request'})

    return ThreadingHTTPServer((host, port), DeskHandler)


def listen(store, host, port):
    with make_server(store, host, port) as server:
        print(f'ready {server.server_port}', flush=True)
        try:
            server.serve_forever(poll_interval=0.05)
        except KeyboardInterrupt:
            pass
