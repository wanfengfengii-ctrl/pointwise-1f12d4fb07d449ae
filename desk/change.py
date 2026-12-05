from desk.receipts import make_receipt
from wiring.change import verify_ordinary_permit


class ApplyConflict(ValueError):
    pass


def apply_ordinary_change(store, show_id, desk, permit, key):
    if not verify_ordinary_permit(permit, key):
        raise ApplyConflict('invalid ordinary permit')
    if permit['desk'] != desk or desk != store.desk or permit['show_id'] != show_id:
        raise ApplyConflict('permit is for a different desk or show')

    with store.transaction() as db:
        previous = store.find_receipt(db, show_id, permit['change_id'])
        if previous is not None:
            original, receipt = previous
            if original != permit:
                raise ApplyConflict('change_id was used with a different permit')
            return receipt

        current = store.read_line(db, show_id)
        if current is None or current[0] != permit['prior_input']:
            raise ApplyConflict('desk does not have the prior input named by the permit')
        if current[2] is not None:
            raise ApplyConflict('desk is holding an overlap dual line and cannot take an ordinary change')
        sequence = store.append_landing(db, permit)
        receipt = make_receipt(permit, sequence, key)
        store.insert_receipt(db, permit, receipt)
        return receipt
