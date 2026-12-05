from wiring.connectors import ConnectionRegistry, PROGRAMME_SOURCE, require_registered_input


SOURCE = PROGRAMME_SOURCE


class InvalidTopology(ValueError):
    pass


def validate_topology(registry: ConnectionRegistry, inputs):
    if not isinstance(inputs, dict) or set(inputs) != set(registry.allowed):
        raise InvalidTopology('provide exactly one input for every registered desk')
    for desk, upstream in inputs.items():
        require_registered_input(registry, desk, upstream)

    edges = normalize_inputs(inputs)
    _walk_for_loops(edges)


def normalize_inputs(inputs):
    """Return desk -> tuple of upstreams, accepting a single input or a pair."""
    edges = {}
    for desk, value in inputs.items():
        if isinstance(value, str):
            edges[desk] = (value,)
        elif isinstance(value, (tuple, list)) and value and all(
                isinstance(upstream, str) for upstream in value):
            edges[desk] = tuple(value)
        else:
            raise InvalidTopology('each desk must name one or more upstream inputs')
    return edges


def _walk_for_loops(edges):
    # Each stack item is one independent walk carrying its own path. A desk
    # revisited on the same walk is a feedback loop; a desk reached by two
    # separate walks (forked dual inputs) is a harmless shared downstream.
    stack = [(desk, (desk,)) for desk in edges]
    while stack:
        current, path = stack.pop()
        for upstream in edges[current]:
            if upstream == SOURCE:
                continue
            if upstream in path:
                raise InvalidTopology(f'feedback loop reached from {upstream}')
            stack.append((upstream, path + (upstream,)))


def _walk_dual_for_loops(edges, dual_desk):
    # The dual desk forks two independent receive branches. Walk each branch
    # carrying its full path. Reaching the source ends a walk safely. Any
    # return to the dual desk, or any other desk repeated on one walk, is a
    # feedback loop while both inputs are held. Whether such a loop opens once
    # the old line is cut is decided by a separate single-input validation.
    for root_input in edges[dual_desk]:
        if root_input == SOURCE:
            continue
        stack = [(root_input, (root_input,))]
        while stack:
            current, path = stack.pop()
            for upstream in edges[current]:
                if upstream == SOURCE:
                    continue
                if upstream == dual_desk or upstream in path:
                    raise InvalidTopology(f'feedback loop reached from {upstream}')
                stack.append((upstream, path + (upstream,)))


def validate_multi_input_topology(registry: ConnectionRegistry, inputs):
    """Validate a wiring where one desk may keep two live inputs at once.

    Every branch of every desk must reach the programme source without a
    feedback loop. The dual desk's two inputs are independent receive
    branches; converging back onto the dual desk across branches is allowed,
    but any other same-branch feedback loop is rejected.
    """
    if not isinstance(inputs, dict) or set(inputs) != set(registry.allowed):
        raise InvalidTopology('provide exactly one input for every registered desk')
    edges = normalize_inputs(inputs)
    for desk, upstreams in edges.items():
        for upstream in upstreams:
            require_registered_input(registry, desk, upstream)

    dual_desks = [desk for desk, upstreams in edges.items() if len(upstreams) > 1]
    if not dual_desks:
        _walk_for_loops(edges)
        return
    if len(dual_desks) > 1:
        raise InvalidTopology('at most one desk may hold a dual input at a time')
    _walk_dual_for_loops(edges, dual_desks[0])
