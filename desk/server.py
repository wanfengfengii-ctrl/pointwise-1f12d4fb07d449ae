import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from desk.change import ApplyConflict, apply_ordinary_change
from desk.install import InstallConflict, install_show
from desk.line import LineUnavailable, read_actual_line
from desk.overlap import OverlapApplyConflict, apply_overlap_step
from desk.receipts import find_receipt
from desk.store import DeskStore


class HttpProblem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def required_text(body, field):
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{field} must be a nonempty string')
    return value


class JsonRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.handle_json('GET')

    def do_POST(self):
        self.handle_json('POST')

    def handle_json(self, method):
        try:
            body = {}
            if method == 'POST':
                length = int(self.headers.get('Content-Length', '0'))
                if length <= 0:
                    raise ValueError('a JSON object is required')
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError('body must be a JSON object')
            status, result = self.dispatch(method, urlsplit(self.path), body)
        except HttpProblem as exc:
            status, result = exc.status, {'error': str(exc)}
        except ValueError as exc:
            status, result = 422, {'error': str(exc)}
        data = json.dumps(result).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def log_message(self, format, *args):
        pass


class LoopbackServer(ThreadingHTTPServer):
    def __init__(self, port, handler, state):
        self.state = state
        super().__init__(('127.0.0.1', port), handler)


def run_server(server):
    with server:
        print(json.dumps({'port': server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


class DeskRequestHandler(JsonRequestHandler):
    def dispatch(self, method, url, body):
        store, key = self.server.state
        try:
            if method == 'POST' and url.path == '/desk/install':
                return 200, install_show(store, body, key)
            if method == 'POST' and url.path == '/desk/apply':
                show_id = required_text(body, 'show_id')
                desk = required_text(body, 'desk')
                return 200, apply_ordinary_change(store, show_id, desk, body.get('permit'), key)
            if method == 'POST' and url.path == '/desk/overlap':
                show_id = required_text(body, 'show_id')
                desk = required_text(body, 'desk')
                step = body.get('step')
                if not isinstance(step, str) or not step.strip():
                    raise HttpProblem(422, 'step must be a nonempty string')
                return 200, apply_overlap_step(
                    store, show_id, desk, body.get('permit'), step, key,
                )
            if method == 'GET' and url.path in ('/desk/line', '/desk/receipts'):
                query = {field: values[0] for field, values in parse_qs(url.query).items()}
                show_id = required_text(query, 'show_id')
                if url.path == '/desk/line':
                    return 200, read_actual_line(store, show_id)
                receipt = find_receipt(store, show_id, required_text(query, 'change_id'))
                if receipt is None:
                    raise HttpProblem(404, 'unknown receipt')
                return 200, receipt
        except (ApplyConflict, InstallConflict, OverlapApplyConflict) as exc:
            raise HttpProblem(409, str(exc)) from exc
        except LineUnavailable as exc:
            raise HttpProblem(404, str(exc)) from exc
        raise HttpProblem(404, 'unknown desk endpoint')


def serve_desk(path, desk, key, port=0):
    store = DeskStore(path, desk)
    store.initialize()
    return LoopbackServer(port, DeskRequestHandler, (store, key))


def main():
    parser = argparse.ArgumentParser(description='Run one return-feed desk')
    parser.add_argument('--db', required=True)
    parser.add_argument('--desk', required=True)
    parser.add_argument('--key', required=True, help='hexadecimal desk key')
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    try:
        key = bytes.fromhex(args.key)
        if not key or not args.desk.strip() or args.desk == 'S':
            raise ValueError('a desk distinct from S and a nonempty key are required')
        server = serve_desk(args.db, args.desk, key, args.port)
    except ValueError as exc:
        parser.error(str(exc))
    run_server(server)


if __name__ == '__main__':
    main()
