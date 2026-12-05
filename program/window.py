from program.clock import OpeningClock


class InvalidBeatWindow(ValueError):
    pass


def validate_window(clock: OpeningClock, start, stop):
    if type(start) is not int or type(stop) is not int:
        raise InvalidBeatWindow('beat boundaries must be integers')
    if not clock.start <= start < stop <= clock.stop:
        raise InvalidBeatWindow('beat window must be nonempty and inside the opening beat range')


def slice_beats(beats, clock: OpeningClock, start, stop):
    validate_window(clock, start, stop)
    return list(beats[start - clock.start:stop - clock.start])
