from desk.receipts import verify_receipt


class ReconcileConflict(ValueError):
    pass


def reconcile_change(db, ledger, session, receipt, key_for):
    if session is None or session['opening'] is None:
        raise ReconcileConflict('show has no published opening')
    show_id = session['opening']['show_id']
    pending = ledger.read_pending(db, show_id)
    if receipt is None:
        return {
            'status': 'pending' if pending else 'idle',
            'change_id': pending['change_id'] if pending else None,
            'confirmed_inputs': ledger.read_inputs(db, show_id),
        }

    registry = ledger.read_registry(db, show_id)
    desk = receipt.get('desk') if isinstance(receipt, dict) else None
    if not isinstance(desk, str) or desk not in registry.allowed:
        raise ReconcileConflict('receipt desk is not registered for this show')
    if not verify_receipt(receipt, key_for(desk)) or receipt['show_id'] != show_id:
        raise ReconcileConflict('receipt is invalid or belongs to a different show')

    existing = ledger.read_reconciled(db, show_id, receipt['change_id'])
    if existing is not None:
        if existing['receipt'] != receipt:
            raise ReconcileConflict('a different receipt is already reconciled for this change')
        return existing
    fields = ('change_id', 'desk', 'prior_input', 'input')
    if pending is None or any(receipt[field] != pending[field] for field in fields):
        raise ReconcileConflict('receipt does not match the pending permit')
    return ledger.settle_change(db, show_id, receipt)
