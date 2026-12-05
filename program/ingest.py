from program.edition import EditionStore


class InvalidProgram(ValueError):
    pass


def submit_program(db, editions: EditionStore, program_id, beats):
    if not isinstance(program_id, str) or not program_id.strip():
        raise InvalidProgram('program_id must be a nonempty string')
    if not isinstance(beats, list) or not beats or any(type(beat) is not int for beat in beats):
        raise InvalidProgram('beats must be a nonempty array of integers')
    edition = editions.freeze(db, program_id, beats)
    return {'edition_id': edition.edition_id, 'beat_count': len(edition.beats)}
