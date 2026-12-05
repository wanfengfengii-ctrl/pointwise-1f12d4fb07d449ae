from wiring.connectors import ConnectionRegistry, PROGRAMME_SOURCE, require_registered_input


SOURCE = PROGRAMME_SOURCE


class InvalidTopology(ValueError):
    pass


def validate_topology(registry: ConnectionRegistry, inputs):
    if not isinstance(inputs, dict) or set(inputs) != set(registry.allowed):
        raise InvalidTopology('provide exactly one input for every registered desk')
    for desk, upstream in inputs.items():
        require_registered_input(registry, desk, upstream)

    reachable = {SOURCE}
    for desk in inputs:
        trail = set()
        upstream = desk
        while upstream not in reachable:
            if upstream in trail:
                raise InvalidTopology(f'feedback loop reached from {desk}')
            trail.add(upstream)
            upstream = inputs[upstream]
        reachable.update(trail)
