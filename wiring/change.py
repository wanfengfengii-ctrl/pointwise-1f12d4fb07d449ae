import hmac
import json
from typing import TypedDict

from wiring.connectors import require_registered_input
from wiring.topology import validate_topology


class OrdinaryPermit(TypedDict):
    kind: str
    show_id: str
    change_id: str
    desk: str
    prior_input: str
    input: str
    signature: str


class OrdinaryChangeConflict(ValueError):
    pass


def sign_fields(fields, key):
    message = json.dumps(fields, sort_keys=True, separators=(',', ':')).encode('ascii')
    return hmac.digest(key, message, 'sha256').hex()


def checked_signature(record, key):
    signature = record.get('signature')
    if not isinstance(signature, str) or not signature.isascii():
        return False
    fields = {name: value for name, value in record.items() if name != 'signature'}
    return hmac.compare_digest(signature, sign_fields(fields, key))


def verify_ordinary_permit(permit, key):
    if not isinstance(permit, dict) or set(permit) != set(OrdinaryPermit.__annotations__):
        return False
    if any(not isinstance(value, str) or not value.strip() for value in permit.values()):
        return False
    return permit['kind'] == 'ordinary-permit' and checked_signature(permit, key)


def authorize_change(db, ledger, session, change_id, desk, upstream, key_for):
    if session is None or session['status'] != 'open':
        raise OrdinaryChangeConflict('show is not open')
    show_id = session['opening']['show_id']
    pending = ledger.read_pending(db, show_id)
    if pending is not None:
        if (pending['change_id'], pending['desk'], pending['input']) == (change_id, desk, upstream):
            return pending
        raise OrdinaryChangeConflict('an ordinary change is still awaiting reconciliation')
    if ledger.read_reconciled(db, show_id, change_id) is not None:
        raise OrdinaryChangeConflict('change_id has already been reconciled')

    registry = ledger.read_registry(db, show_id)
    require_registered_input(registry, desk, upstream)
    inputs = ledger.read_inputs(db, show_id)
    prior_input = inputs[desk]
    inputs[desk] = upstream
    validate_topology(registry, inputs)
    fields = {
        'kind': 'ordinary-permit', 'show_id': show_id, 'change_id': change_id,
        'desk': desk, 'prior_input': prior_input, 'input': upstream,
    }
    permit = OrdinaryPermit(**fields, signature=sign_fields(fields, key_for(desk)))
    ledger.reserve_change(db, permit)
    return permit
