from dataclasses import dataclass

from program.clock import OpeningClock
from program.window import slice_beats


@dataclass(frozen=True)
class SampleWindow:
    edition_id: str
    start: int
    stop: int
    samples: list[int]


def read_samples(db, editions, opening, start, stop):
    edition = editions.read(db, opening['edition_id'])
    clock = OpeningClock(**opening['clock'])
    samples = slice_beats(edition.beats, clock, start, stop)
    return SampleWindow(edition.edition_id, start, stop, samples)
