from typing import TypedDict


class LineReading(TypedDict):
    show_id: str
    desk: str
    input: str
    sequence: int


class LineUnavailable(LookupError):
    pass


def read_actual_line(store, show_id):
    with store.transaction(write=False) as db:
        line = store.read_line(db, show_id)
        if line is None:
            raise LineUnavailable('show is not installed at this desk')
        upstream, sequence = line
        return LineReading(show_id=show_id, desk=store.desk, input=upstream, sequence=sequence)
