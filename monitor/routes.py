from dataclasses import dataclass, field


@dataclass(frozen=True)
class LiveRoute:
    path: list[str]
    hops: list[dict]


@dataclass
class _Branch:
    path: list
    hops: list
    seen: set = field(default_factory=set)


class RouteUnavailable(LookupError):
    pass


def _read_upstream(read_line, desk, show_id, readings):
    if desk in readings:
        return readings[desk]
    reading = read_line(desk, show_id)
    if (not isinstance(reading, dict) or reading.get('desk') != desk
            or reading.get('show_id') != show_id):
        raise RouteUnavailable(f'actual line is unavailable at {desk}')
    sequence = reading.get('sequence')
    if type(sequence) is not int or sequence < 0:
        raise RouteUnavailable(f'actual line reading is incomplete at {desk}')
    if 'inputs' in reading:
        inputs = reading['inputs']
        if not isinstance(inputs, list) or not inputs or len(inputs) > 2 or any(
                not isinstance(value, str) for value in inputs):
            raise RouteUnavailable(f'actual line reading is incomplete at {desk}')
        upstreams = tuple(inputs)
    else:
        upstream = reading.get('input')
        if not isinstance(upstream, str):
            raise RouteUnavailable(f'actual line reading is incomplete at {desk}')
        upstreams = (upstream,)
    readings[desk] = (upstreams, sequence)
    return readings[desk]


def _collect_routes(show_id, start, desks, source, read_line, readings):
    branches = [_Branch(path=[start], hops=[], seen=set())]
    completed = []
    while branches:
        branch = branches.pop()
        current = branch.path[-1]
        if current == source:
            completed.append(LiveRoute(path=branch.path, hops=branch.hops))
            continue
        if current not in desks or current in branch.seen:
            raise RouteUnavailable('actual route cannot be traced to the source')
        branch.seen.add(current)
        upstreams, sequence = _read_upstream(read_line, current, show_id, readings)
        for upstream in upstreams:
            hop = {'desk': current, 'input': upstream, 'sequence': sequence}
            branches.append(_Branch(path=branch.path + [upstream],
                                    hops=branch.hops + [hop], seen=set(branch.seen)))
    completed.sort(key=lambda route: route.path)
    return completed


def trace_live_route(show_id, desk, desks, source, read_line):
    readings = {}
    routes = _collect_routes(show_id, desk, desks, source, read_line, readings)
    # Second pass: every desk touched by the trace must report the identical
    # reading, so the route set witnesses one coherent point in time.
    rechecked = {}
    _collect_routes(show_id, desk, desks, source, read_line, rechecked)
    if rechecked != readings:
        raise RouteUnavailable('the actual lines changed while the route was being witnessed')
    return routes
