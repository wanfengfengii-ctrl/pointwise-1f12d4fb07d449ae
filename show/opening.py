from typing import TypedDict

from desk.install import installation_confirmation
from program.clock import make_opening_clock
from wiring.connectors import register_connections
from wiring.topology import validate_topology


class OpeningSlip(TypedDict):
    show_id: str
    edition_id: str
    clock: dict
    inputs: dict
    installations: list[dict]


class OpeningConflict(ValueError):
    pass


def open_show(sessions, editions, ledger, client, show_id, edition_id, connections, inputs):
    registry = register_connections(connections)
    validate_topology(registry, inputs)
    if absent := set(inputs) - client.desk_ids:
        raise OpeningConflict(f'desks are not configured: {sorted(absent)}')
    request = {
        'show_id': show_id, 'edition_id': edition_id, 'connections': registry.to_wire(),
        'inputs': inputs,
    }
    with sessions.transaction() as db:
        existing = sessions.get(db, show_id)
        if existing is not None:
            if existing['request'] != request:
                raise OpeningConflict('show_id was used with different opening details')
            if existing['opening'] is not None:
                return existing['opening']
        edition = editions.read(db, edition_id)
        if edition is None:
            raise OpeningConflict('unknown programme edition')
        if existing is None:
            sessions.stage_opening(db, request)
        clock = make_opening_clock(len(edition.beats))

    confirmations = []
    awaiting = []
    for desk in registry.allowed:
        install = {
            'kind': 'install-request', 'show_id': show_id, 'edition_id': edition_id,
            'desk': desk, 'input': inputs[desk],
        }
        confirmation = client.install(install)
        if confirmation == installation_confirmation(install):
            confirmations.append(confirmation)
        else:
            awaiting.append(desk)

    with sessions.transaction() as db:
        existing = sessions.get(db, show_id)
        if existing['opening'] is not None:
            return existing['opening']
        if awaiting:
            return {'status': 'pending', 'show_id': show_id, 'awaiting': awaiting}
        opening = OpeningSlip(show_id=show_id, edition_id=edition_id, clock=clock.to_wire(),
                              inputs=inputs, installations=confirmations)
        ledger.publish_initial(db, show_id, registry, inputs)
        sessions.publish_opening(db, opening)
        return opening
