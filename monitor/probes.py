from monitor.routes import RouteUnavailable, trace_live_route
from monitor.samples import read_samples
from wiring.topology import SOURCE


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
        routes = trace_live_route(show_id, desk, desks, SOURCE, read_line)
    except RouteUnavailable as exc:
        return {'status': 'pending', 'probe_id': probe_id, 'reason': str(exc)}

    result = {
        'status': 'recorded', 'show_id': show_id, 'probe_id': probe_id, 'desk': desk,
        'start': window.start, 'stop': window.stop, 'edition_id': window.edition_id,
        'samples': window.samples,
    }
    if len(routes) == 1:
        result['path'] = routes[0].path
        result['hops'] = routes[0].hops
    else:
        result['routes'] = [
            {'path': route.path, 'hops': route.hops} for route in routes
        ]
    archive.save(db, result)
    return result
