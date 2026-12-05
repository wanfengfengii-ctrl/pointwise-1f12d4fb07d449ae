import argparse
import json
import sqlite3
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from urllib.parse import unquote, urlencode, urlsplit

from desk.server import HttpProblem, JsonRequestHandler, LoopbackServer, required_text, run_server
from monitor.history import ProbeArchive
from monitor.probes import ProbeConflict, listen
from program.edition import EditionStore
from program.ingest import submit_program
from show.closing import CloseConflict, close_show
from show.history import ReportArchive, ReportNotFound
from show.opening import OpeningConflict, open_show
from show.session import ShowSessions
from wiring.change import (
    ChangeDeferred,
    OrdinaryChangeConflict,
    authorize_change,
    sign_fields,
)
from wiring.connectors import InvalidConnection
from wiring.ledger import WiringLedger
from wiring.overlap import OverlapConflict, authorize_overlap
from wiring.reconcile import ReconcileConflict, reconcile_change
from wiring.topology import InvalidTopology


def loopback_address(base_url):
    parts = urlsplit(base_url)
    if (parts.scheme != 'http' or parts.hostname != '127.0.0.1' or not parts.port
            or parts.path not in ('', '/') or parts.query or parts.fragment
            or parts.username is not None or parts.password is not None):
        raise ValueError('desk URL must be http://127.0.0.1 with a port')
    return parts.hostname, parts.port


def request_json(base_url, method, target, body=None):
    host, port = loopback_address(base_url)
    wire = None if body is None else json.dumps(body).encode('utf-8')
    headers = {} if wire is None else {'Content-Type': 'application/json'}
    with closing(HTTPConnection(host, port, timeout=3)) as connection:
        connection.request(method, target, body=wire, headers=headers)
        with connection.getresponse() as response:
            return response.status, json.loads(response.read())


class DeskClient:
    def __init__(self, configuration):
        self.addresses = {}
        self.keys = {}
        for desk, station in configuration.items():
            address = station['url']
            loopback_address(address)
            key = bytes.fromhex(station['key'])
            if not key:
                raise ValueError('desk key cannot be empty')
            self.addresses[desk] = address
            self.keys[desk] = key

    @property
    def desk_ids(self):
        return self.addresses.keys()

    def key_for(self, desk):
        return self.keys[desk]

    def _call(self, desk, method, target, body=None):
        try:
            status, result = request_json(self.addresses[desk], method, target, body)
        except (OSError, HTTPException, ValueError):
            return None
        return result if status == 200 else None

    def install(self, request):
        desk = request['desk']
        body = {**request, 'signature': sign_fields(request, self.key_for(desk))}
        return self._call(desk, 'POST', '/desk/install', body)

    def read_line(self, desk, show_id):
        query = urlencode({'show_id': show_id})
        return self._call(desk, 'GET', f'/desk/line?{query}')


class ControlState:
    def __init__(self, path, configuration):
        self.sessions = ShowSessions(path)
        self.editions = EditionStore()
        self.ledger = WiringLedger()
        self.probes = ProbeArchive()
        self.reports = ReportArchive()
        self.desks = DeskClient(configuration)
        with closing(sqlite3.connect(path, timeout=10)) as db, db:
            self.sessions.initialize(db)
            self.editions.initialize(db)
            self.ledger.initialize(db)
            self.probes.initialize(db)
            self.reports.initialize(db)


class ControlRequestHandler(JsonRequestHandler):
    def dispatch(self, method, url, body):
        state = self.server.state
        try:
            if method == 'GET':
                return self.read_record(state, url.path)
            if url.path == '/shows':
                result = open_show(
                    state.sessions, state.editions, state.ledger, state.desks,
                    required_text(body, 'show_id'), required_text(body, 'edition_id'),
                    body.get('connections'), body.get('inputs'),
                )
                return (202 if result.get('status') == 'pending' else 200), result
            with state.sessions.transaction() as db:
                return self.write_record(db, state, url.path, body)
        except (InvalidConnection, InvalidTopology, OpeningConflict, OrdinaryChangeConflict,
                ReconcileConflict, ProbeConflict, CloseConflict, OverlapConflict) as exc:
            raise HttpProblem(409, str(exc)) from exc
        except ChangeDeferred as exc:
            return 202, {'status': 'pending', 'reason': str(exc)}
        except ReportNotFound as exc:
            raise HttpProblem(404, str(exc)) from exc

    def read_record(self, state, path):
        with state.sessions.transaction(write=False) as db:
            if path.startswith('/reports/'):
                return 200, state.reports.read(db, unquote(path[len('/reports/'):]))
            if path.startswith('/shows/'):
                show_id = unquote(path[len('/shows/'):])
                session = state.sessions.get(db, show_id)
                if session is None:
                    raise HttpProblem(404, 'unknown show')
                published = session['opening'] is not None
                return 200, {
                    'status': session['status'], 'opening': session['opening'],
                    'confirmed_inputs': state.ledger.read_inputs(db, show_id) if published else None,
                    'pending': state.ledger.read_pending(db, show_id) if published else None,
                    'overlap': state.ledger.read_active_overlap(db, show_id) if published else None,
                }
        raise HttpProblem(404, 'unknown control endpoint')

    def write_record(self, db, state, path, body):
        if path == '/programs':
            return 201, submit_program(db, state.editions, body.get('program_id'), body.get('beats'))
        if path not in ('/changes', '/overlaps', '/reconcile', '/listen', '/close'):
            raise HttpProblem(404, 'unknown control endpoint')
        show_id = required_text(body, 'show_id')
        if path == '/close':
            return 200, close_show(db, state.sessions, state.ledger, state.probes, state.reports,
                                   show_id, required_text(body, 'close_id'))
        session = state.sessions.get(db, show_id)
        if path == '/overlaps':
            return 200, authorize_overlap(
                db, state.ledger, session, required_text(body, 'overlap_id'),
                required_text(body, 'desk'), required_text(body, 'input'), state.desks.key_for,
            )
        if path == '/changes':
            return 200, authorize_change(
                db, state.ledger, session, required_text(body, 'change_id'),
                required_text(body, 'desk'), required_text(body, 'input'), state.desks.key_for,
            )
        if path == '/reconcile':
            result = reconcile_change(db, state.ledger, session, body.get('receipt'), state.desks.key_for)
        else:
            result = listen(db, state.probes, state.editions, session, required_text(body, 'probe_id'),
                            required_text(body, 'desk'), body.get('start'), body.get('stop'),
                            state.desks.read_line)
        return (202 if result['status'] == 'pending' else 200), result


def serve_control(path, configuration, port=0):
    return LoopbackServer(port, ControlRequestHandler, ControlState(path, configuration))


def main():
    parser = argparse.ArgumentParser(description='Run the return-feed control service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--desks', required=True, help='desk configuration JSON file')
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    try:
        configuration = json.loads(Path(args.desks).read_text(encoding='utf-8'))
        server = serve_control(args.db, configuration, args.port)
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    run_server(server)


if __name__ == '__main__':
    main()
