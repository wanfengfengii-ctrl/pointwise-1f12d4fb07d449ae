import json
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from collections import deque
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

from show.server import request_json


ROOT = Path(__file__).resolve().parents[1]


class ServiceProcess:
    def __init__(self, module, arguments):
        self.child = subprocess.Popen(
            [sys.executable, '-B', '-m', module, *arguments], cwd=ROOT,
            stdout=subprocess.PIPE, text=True, encoding='utf-8',
        )
        ready = queue.Queue()
        reader = threading.Thread(target=lambda: ready.put(self.child.stdout.readline()), daemon=True)
        reader.start()
        try:
            line = ready.get(timeout=15)
            self.port = json.loads(line)['port']
            self.url = f'http://127.0.0.1:{self.port}'
        except (queue.Empty, ValueError, KeyError) as exc:
            self.stop()
            raise RuntimeError(f'{module} did not announce its loopback port') from exc

    def stop(self):
        if self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait(timeout=5)
        self.child.stdout.close()


class ProxyHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.forward()

    def do_POST(self):
        self.forward()

    def forward(self):
        size = int(self.headers.get('Content-Length', '0'))
        body = json.loads(self.rfile.read(size)) if size else None
        proxy = self.server.proxy
        delivery = (self.command, self.path, body)
        action = proxy.consume(self.path, delivery)
        if action == 'hold':
            self.close_connection = True
            return
        response = request_json(proxy.target, *delivery)
        if action == 'lose':
            with proxy.lock:
                proxy.lost.append(response)
            self.close_connection = True
            return
        status, result = response
        wire = json.dumps(result).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(wire)))
        self.end_headers()
        self.wfile.write(wire)

    def log_message(self, format, *args):
        pass


class DeliveryProxy:
    def __init__(self, target):
        self.target = target
        self.lock = threading.Lock()
        self.rules = deque()
        self.held = deque()
        self.lost = deque()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), ProxyHandler)
        self.server.proxy = self
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def arm(self, path, action):
        if action not in ('hold', 'lose'):
            raise ValueError('unknown delivery action')
        with self.lock:
            self.rules.append((path, action))

    def consume(self, path, delivery):
        with self.lock:
            if not self.rules or self.rules[0][0] != path:
                return None
            _, action = self.rules.popleft()
            if action == 'hold':
                self.held.append(delivery)
            return action

    def deliver(self):
        with self.lock:
            delivery = self.held.popleft()
        return request_json(self.target, *delivery)

    def take_lost(self):
        with self.lock:
            return self.lost.popleft()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


class RadioRig:
    def __init__(self, sample='chain'):
        self.sample = json.loads((ROOT / 'examples' / f'{sample}.json').read_text(encoding='utf-8'))
        self.stack = ExitStack()
        try:
            self.directory = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
            self.keys = {desk: (bytes([index]) * 32).hex()
                         for index, desk in enumerate(self.sample['connections'], 1)}
            self.desks = {}
            self.proxies = {}
            for desk in self.keys:
                self.desks[desk] = self.start_desk(desk)
                proxy = DeliveryProxy(self.desks[desk].url)
                self.stack.callback(proxy.stop)
                self.proxies[desk] = proxy
            self.configuration = self.directory / 'desks.json'
            self.configuration.write_text(json.dumps({
                desk: {'url': proxy.url, 'key': self.keys[desk]}
                for desk, proxy in self.proxies.items()
            }), encoding='utf-8')
            self.control_process = self.start_control()
        except BaseException:
            self.stack.close()
            raise

    def start(self, module, arguments):
        service = ServiceProcess(module, arguments)
        self.stack.callback(service.stop)
        return service

    def start_desk(self, desk):
        return self.start('desk.server', [
            '--db', str(self.directory / f'{desk}.sqlite'), '--desk', desk, '--key', self.keys[desk],
        ])

    def start_control(self):
        return self.start('show.server', [
            '--db', str(self.directory / 'control.sqlite'), '--desks', str(self.configuration),
        ])

    def restart_desk(self, desk):
        self.desks[desk].stop()
        self.desks[desk] = self.start_desk(desk)
        self.proxies[desk].target = self.desks[desk].url

    def restart_control(self):
        self.control_process.stop()
        self.control_process = self.start_control()

    def close(self):
        self.stack.close()

    def control(self, method, target, body=None):
        return request_json(self.control_process.url, method, target, body)

    def desk(self, desk, method, target, body=None):
        return request_json(self.proxies[desk].url, method, target, body)

    def line(self, desk, show_id='X'):
        return self.desk(desk, 'GET', '/desk/line?' + urlencode({'show_id': show_id}))

    def receipt(self, desk, change_id, show_id='X'):
        query = urlencode({'show_id': show_id, 'change_id': change_id})
        return self.desk(desk, 'GET', '/desk/receipts?' + query)

    def programme(self, beats=None):
        if beats is None:
            beats = self.sample['beats']
        return self.control('POST', '/programs', {'program_id': self.sample['program_id'], 'beats': beats})

    def opening(self, edition_id, show_id='X', inputs=None):
        return {'show_id': show_id, 'edition_id': edition_id,
                'connections': self.sample['connections'],
                'inputs': self.sample['inputs'] if inputs is None else inputs}

    def change(self, desk='B', upstream='S', change_id='K', show_id='X'):
        return self.control('POST', '/changes', {
            'show_id': show_id, 'change_id': change_id, 'desk': desk, 'input': upstream,
        })

    def apply(self, permit, desk=None, show_id=None):
        desk = permit['desk'] if desk is None else desk
        show_id = permit['show_id'] if show_id is None else show_id
        return self.desk(desk, 'POST', '/desk/apply', {'show_id': show_id, 'desk': desk, 'permit': permit})

    def reconcile(self, receipt=None, show_id='X'):
        return self.control('POST', '/reconcile', {'show_id': show_id, 'receipt': receipt})

    def listen(self, probe_id='Q', start=1, stop=3, desk='B', show_id='X'):
        return self.control('POST', '/listen', {'show_id': show_id, 'probe_id': probe_id,
                                                'desk': desk, 'start': start, 'stop': stop})

    def finish(self, show_id='X', close_id='end'):
        return self.control('POST', '/close', {'show_id': show_id, 'close_id': close_id})


def scenario(case_id, given, expected, actual, downstream_expected, downstream_actual, paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': given, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': paths, 'oracle': oracle,
    }, ensure_ascii=False, sort_keys=True), flush=True)


class RadioCase(unittest.TestCase):
    sample = 'chain'

    def setUp(self):
        self.rig = RadioRig(self.sample)
        self.addCleanup(self.rig.close)

    def expect(self, status, response):
        self.assertEqual(response[0], status, response[1])
        return response[1]

    def programme(self):
        return self.expect(201, self.rig.programme())['edition_id']

    def open_show(self, show_id='X', edition_id=None):
        request = self.rig.opening(edition_id or self.programme(), show_id)
        return self.expect(200, self.rig.control('POST', '/shows', request))

    def permit(self, **options):
        return self.expect(200, self.rig.change(**options))

    def assert_missing_report(self):
        self.expect(404, self.rig.control('GET', '/reports/report-1'))
