from show.report import build_report


class CloseConflict(ValueError):
    pass


def close_show(db, sessions, ledger, probes, reports, show_id, close_id):
    original = reports.find_by_close(db, show_id, close_id)
    if original is not None:
        return {'report_id': original}
    session = sessions.get(db, show_id)
    if session is None or session['status'] != 'open':
        raise CloseConflict('show is not open')
    if ledger.read_pending(db, show_id) is not None:
        raise CloseConflict('an ordinary change is still awaiting reconciliation')
    if ledger.read_active_overlap(db, show_id) is not None:
        raise CloseConflict('an overlap handoff is still awaiting reconciliation')
    snapshot = build_report(close_id, session['opening'], ledger.list_reconciled(db, show_id),
                            probes.list_for_show(db, show_id),
                            ledger.list_overlap_receipts(db, show_id))
    report_id = reports.sign(db, snapshot)
    sessions.mark_closed(db, show_id)
    return {'report_id': report_id}
