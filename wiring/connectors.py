from dataclasses import dataclass


PROGRAMME_SOURCE = 'S'


class InvalidConnection(ValueError):
    pass


@dataclass(frozen=True)
class ConnectionRegistry:
    allowed: dict[str, tuple[str, ...]]

    def to_wire(self):
        return {desk: list(inputs) for desk, inputs in self.allowed.items()}


def register_connections(connections):
    if not isinstance(connections, dict) or not connections:
        raise InvalidConnection('connections must register at least one desk')
    if any(not isinstance(desk, str) or not desk.strip() or desk == PROGRAMME_SOURCE
           for desk in connections):
        raise InvalidConnection('each desk must have a nonempty name distinct from S')
    endpoints = set(connections) | {PROGRAMME_SOURCE}
    allowed = {}
    for desk, inputs in sorted(connections.items()):
        if not isinstance(inputs, list) or not inputs:
            raise InvalidConnection(f'{desk} must have at least one registered input')
        for upstream in inputs:
            if not isinstance(upstream, str) or upstream not in endpoints or upstream == desk:
                raise InvalidConnection(f'{desk} has an invalid input endpoint')
        if len(inputs) != len(set(inputs)):
            raise InvalidConnection(f'{desk} has a duplicate input registration')
        allowed[desk] = tuple(sorted(inputs))
    return ConnectionRegistry(allowed)


def require_registered_input(registry: ConnectionRegistry, desk, upstream):
    if not isinstance(desk, str) or desk not in registry.allowed:
        raise InvalidConnection('desk is not registered for this show')
    if not isinstance(upstream, str) or upstream not in registry.allowed[desk]:
        raise InvalidConnection(f'input is not registered for {desk}')
