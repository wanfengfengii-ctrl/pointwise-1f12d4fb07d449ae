from typing import TypedDict

from monitor.routes import RouteUnavailable, trace_live_route
from monitor.samples import read_samples
from wiring.topology import SOURCE


class ProbeResult(TypedDict):
    status: str
    show_id: str
    probe_id: str
    desk: str
    start: int
    stop: int
    edition_id: str
    samples: list[int]
    path: list[str]
    hops: list[dict]


class ProbeConflict(ValueError):
    pass


def listen(db, archive, editions, session, probe_id, desk, start, stop, read_line):
    if session is None or session['opening'] is None:
        raise ProbeConflict('show has no published opening')
    opening = session['opening']
    show_id = opening['show_id']
    window = read_samples(db, editions, opening, start, stop)
    previous = archive.find(db, show_id, probe_id)
    if previous is not None:
        if (previous['desk'], previous['start'], previous['stop']) != (desk, start, stop):
            raise ProbeConflict('probe_id was used with different parameters')
        return previous
    if session['status'] != 'open':
        raise ProbeConflict('show is closed')
    desks = opening['inputs']
    if desk not in desks:
        raise ProbeConflict('desk is not registered for this show')
    try:
        route = trace_live_route(show_id, desk, desks, SOURCE, read_line)
    except RouteUnavailable as exc:
        return {'status': 'pending', 'probe_id': probe_id, 'reason': str(exc)}
    result = ProbeResult(
        status='recorded', show_id=show_id, probe_id=probe_id, desk=desk,
        start=window.start, stop=window.stop, edition_id=window.edition_id,
        samples=window.samples, path=route.path, hops=route.hops,
    )
    archive.save(db, result)
    return result
