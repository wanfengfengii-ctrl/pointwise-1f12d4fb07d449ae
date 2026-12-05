import json

from desk.overlap_receipts import make_overlap_receipt
from wiring.overlap import verify_overlap_permit


class OverlapApplyConflict(ValueError):
    pass


def apply_overlap_step(store, show_id, desk, permit, step, key):
    if step not in ('begin', 'finish'):
        raise OverlapApplyConflict('step must be begin or finish')
    if not verify_overlap_permit(permit, key):
        raise OverlapApplyConflict('invalid overlap permit')
    if permit['desk'] != desk or desk != store.desk or permit['show_id'] != show_id:
        raise OverlapApplyConflict('permit is for a different desk or show')

    with store.transaction() as db:
        existing = store.get_overlap_step(db, show_id, permit['overlap_id'], step)
        if existing is not None:
            return existing

        line = store.read_line(db, show_id)
        if line is None:
            raise OverlapApplyConflict('show is not installed at this desk')
        actual_input, _, dual_input = line
        operation = store.get_overlap(db, show_id)

        if step == 'begin':
            if operation is not None:
                raise OverlapApplyConflict('an overlap is already in progress at this desk')
            if actual_input != permit['old_input'] or dual_input is not None:
                raise OverlapApplyConflict('desk does not hold the old input named by the permit')
            store.create_overlap(db, permit)
            inputs = [permit['old_input'], permit['input']]
        else:
            if operation is None or operation['permit'] != permit:
                raise OverlapApplyConflict('the overlap begin step has not been executed')
            if actual_input != permit['old_input'] or dual_input != permit['input']:
                raise OverlapApplyConflict('the desk is not holding the overlap dual line')
            inputs = [permit['input']]

        sequence = store.append_overlap_step(
            db, show_id, permit['overlap_id'], step, inputs, None,
        )
        receipt = make_overlap_receipt(permit, step, inputs, sequence, key)
        db.execute(
            'UPDATE overlap_steps SET receipt = ? WHERE show_id = ? AND overlap_id = ? AND step = ?',
            (json.dumps(receipt), show_id, permit['overlap_id'], step),
        )
        if step == 'finish':
            store.delete_overlap(db, show_id)
        return receipt
