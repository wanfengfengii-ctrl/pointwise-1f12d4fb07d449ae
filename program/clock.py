from dataclasses import dataclass


@dataclass(frozen=True)
class OpeningClock:
    start: int
    stop: int

    def to_wire(self):
        return {'start': self.start, 'stop': self.stop}


def make_opening_clock(beat_count):
    if type(beat_count) is not int or beat_count <= 0:
        raise ValueError('a programme edition must contain at least one beat')
    return OpeningClock(start=0, stop=beat_count)
