from dataclasses import dataclass


@dataclass(frozen=True)
class LiveRoute:
    path: list[str]
    hops: list[dict]


class RouteUnavailable(LookupError):
    pass


def trace_live_route(show_id, desk, desks, source, read_line):
    path = [desk]
    hops = []
    visited = set()
    while desk != source:
        if desk not in desks or desk in visited:
            raise RouteUnavailable('actual route cannot be traced to the source')
        visited.add(desk)
        reading = read_line(desk, show_id)
        if (not isinstance(reading, dict) or reading.get('desk') != desk
                or reading.get('show_id') != show_id):
            raise RouteUnavailable(f'actual line is unavailable at {desk}')
        upstream = reading.get('input')
        sequence = reading.get('sequence')
        if not isinstance(upstream, str) or type(sequence) is not int or sequence < 0:
            raise RouteUnavailable(f'actual line reading is incomplete at {desk}')
        hops.append({'desk': desk, 'input': upstream, 'sequence': sequence})
        path.append(upstream)
        desk = upstream
    return LiveRoute(path, hops)
