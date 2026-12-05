from typing import TypedDict


class ReportSnapshot(TypedDict):
    show_id: str
    close_id: str
    opening: dict
    changes: list[dict]
    probes: list[dict]


def build_report(close_id, opening, changes, probes):
    return ReportSnapshot(show_id=opening['show_id'], close_id=close_id,
                          opening=opening, changes=changes, probes=probes)
