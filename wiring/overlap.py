from typing import TypedDict

from wiring.change import checked_signature, sign_fields
from wiring.connectors import require_registered_input
from wiring.topology import validate_multi_input_topology, validate_topology


class OverlapPermit(TypedDict):
    kind: str
    show_id: str
    overlap_id: str
    desk: str
    old_input: str
    input: str
    signature: str


class OverlapConflict(ValueError):
    pass


def verify_overlap_permit(permit, key):
    if not isinstance(permit, dict) or set(permit) != set(OverlapPermit.__annotations__):
        return False
    if any(not isinstance(value, str) or not value.strip() for value in permit.values()):
        return False
    return permit['kind'] == 'overlap-permit' and checked_signature(permit, key)


def authorize_overlap(db, ledger, session, overlap_id, desk, new_input, key_for):
    if session is None or session['status'] != 'open':
        raise OverlapConflict('show is not open')
    show_id = session['opening']['show_id']
    if ledger.read_pending(db, show_id) is not None:
        raise OverlapConflict('an ordinary change is still awaiting reconciliation')

    active = ledger.read_active_overlap(db, show_id)
    if active is not None:
        if (active['overlap_id'], active['desk'], active['input']) == (overlap_id, desk, new_input):
            return active
        raise OverlapConflict('this show already holds an overlap permit')
    if ledger.read_overlap_history(db, show_id, overlap_id) is not None:
        raise OverlapConflict('overlap_id has already been used for this show')
    if ledger.has_any_overlap(db, show_id):
        raise OverlapConflict('this show has already consumed its overlap permit')

    registry = ledger.read_registry(db, show_id)
    require_registered_input(registry, desk, new_input)
    inputs = ledger.read_inputs(db, show_id)
    old_input = inputs[desk]
    if old_input == new_input:
        raise OverlapConflict('the overlap new input must differ from the current input')

    dual_inputs = dict(inputs)
    dual_inputs[desk] = [old_input, new_input]
    validate_multi_input_topology(registry, dual_inputs)
    finished_inputs = dict(inputs)
    finished_inputs[desk] = new_input
    validate_topology(registry, finished_inputs)

    fields = {
        'kind': 'overlap-permit', 'show_id': show_id, 'overlap_id': overlap_id,
        'desk': desk, 'old_input': old_input, 'input': new_input,
    }
    permit = OverlapPermit(**fields, signature=sign_fields(fields, key_for(desk)))
    ledger.save_overlap_permit(db, permit)
    return permit
