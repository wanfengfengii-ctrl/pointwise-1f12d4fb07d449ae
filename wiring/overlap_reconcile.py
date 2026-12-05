from desk.overlap_receipts import verify_overlap_receipt


class OverlapReconcileConflict(ValueError):
    pass


def reconcile_overlap(db, ledger, session, receipt, key_for):
    if session is None or session['opening'] is None:
        raise OverlapReconcileConflict('show has no published opening')
    show_id = session['opening']['show_id']
    permit = ledger.read_active_overlap(db, show_id)
    if permit is None:
        raise OverlapReconcileConflict('no active overlap for this show')

    desk = receipt.get('desk') if isinstance(receipt, dict) else None
    if not isinstance(desk, str) or desk != permit['desk']:
        raise OverlapReconcileConflict('receipt desk does not match the overlap permit')
    if not verify_overlap_receipt(receipt, key_for(desk)):
        raise OverlapReconcileConflict('receipt is invalid or signed for another desk')
    if (receipt['show_id'] != show_id or receipt['overlap_id'] != permit['overlap_id']
            or receipt['kind'] != 'overlap-receipt'):
        raise OverlapReconcileConflict('receipt does not belong to this overlap')

    expected_inputs = {
        'begin': [permit['old_input'], permit['input']],
        'finish': [permit['input']],
    }[receipt['step']]
    if receipt['inputs'] != expected_inputs:
        raise OverlapReconcileConflict('receipt inputs do not match the overlap permit')

    stored = ledger.read_overlap_step(db, show_id, permit['overlap_id'], receipt['step'])
    if stored is not None:
        if stored != receipt:
            raise OverlapReconcileConflict('a different receipt is already stored for this step')
    else:
        ledger.save_overlap_step(db, receipt)

    begin = ledger.read_overlap_step(db, show_id, permit['overlap_id'], 'begin')
    finish = ledger.read_overlap_step(db, show_id, permit['overlap_id'], 'finish')
    if begin is None or finish is None:
        return {
            'status': 'pending', 'overlap_id': permit['overlap_id'],
            'awaiting': 'finish' if begin is None else 'begin',
        }

    confirmed = ledger.settle_overlap_input(db, show_id, permit['desk'], permit['input'])
    ledger.mark_overlap_settled(db, show_id)
    return {
        'status': 'reconciled', 'overlap_id': permit['overlap_id'],
        'receipts': [begin, finish], 'confirmed_inputs': confirmed,
    }
