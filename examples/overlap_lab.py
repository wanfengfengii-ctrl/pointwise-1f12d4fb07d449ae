from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from http.client import RemoteDisconnected
import json
from queue import Queue
import sys
from threading import Event, Lock
from urllib.parse import urlsplit

from show.server import request_json
from tests.support import RadioRig


def expect(code, response):
    status, data = response
    assert status == code, (code, response)
    return data


@contextmanager
def hold_line_reply(rig):
    proxy = rig.proxies["A"]
    original = proxy.server.RequestHandlerClass
    received = Queue()
    release = Event()
    claimed = Lock()

    class Gate(original):
        def do_GET(self):
            if urlsplit(self.path).path != "/desk/line" or not claimed.acquire(blocking=False):
                return super().do_GET()
            status, body = request_json(proxy.target, "GET", self.path)
            received.put((status, body))
            assert release.wait(8), "fixture never released the captured read"
            wire = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(wire)))
            self.end_headers()
            try:
                self.wfile.write(wire)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

    proxy.server.RequestHandlerClass = Gate
    try:
        yield received, release
    finally:
        release.set()
        proxy.server.RequestHandlerClass = original


def open_show(rig):
    edition = expect(201, rig.programme())["edition_id"]
    expect(201, rig.programme([20, 30, 40]))
    expect(200, rig.control("POST", "/shows", rig.opening(edition)))


def routes(probe, *paths):
    entries = probe["routes"] if "routes" in probe else [probe]
    assert [entry["path"] for entry in entries] == list(paths), entries
    assert probe["samples"] == [0, -6], probe
    for entry in entries:
        hops = entry["hops"]
        assert [(hop["desk"], hop["input"]) for hop in hops] == list(zip(entry["path"], entry["path"][1:])), entry
        assert all(type(hop["sequence"]) is int for hop in hops), entry
    return [entry["hops"] for entry in entries]


def issue(rig):
    return expect(200, rig.control("POST", "/overlaps", {
        "show_id": "X", "overlap_id": "E", "desk": "A", "input": "C",
    }))


def operate(rig, permit, step, desk="A", show_id="X"):
    return rig.desk(desk, "POST", "/desk/overlap", {
        "show_id": show_id, "desk": desk, "permit": permit, "step": step,
    })


def reissue_after_loss(rig, permit, step, inputs):
    proxy = rig.proxies["A"]
    proxy.arm("/desk/overlap", "lose")
    try:
        operate(rig, permit, step)
    except RemoteDisconnected:
        receipt = expect(200, proxy.take_lost())
    else:
        raise AssertionError("fixture did not lose the reply")
    assert (receipt["show_id"], receipt["overlap_id"], receipt["desk"], receipt["step"], receipt["inputs"]) == (
        "X", "E", "A", step, inputs,
    ), receipt
    rig.restart_desk("A")
    assert expect(200, operate(rig, permit, step)) == receipt
    assert expect(200, rig.line("A"))["sequence"] == receipt["sequence"]
    return receipt


def no_permit(response):
    pending = expect(202, response)
    assert not pending.get("permit") and "signature" not in pending, pending


def baseline():
    with closing(RadioRig("overlap")) as rig:
        open_show(rig)
        expect(409, rig.change("B", "A"))
        with ThreadPoolExecutor(max_workers=1) as executor:
            with hold_line_reply(rig) as (received, release):
                in_flight = executor.submit(rig.listen, "before", desk="A")
                assert expect(200, received.get(timeout=5))["input"] == "B"
                release.set()
                before = expect(200, in_flight.result(timeout=5))
        routes(before, ["A", "B", "S"])
        permit = expect(200, rig.change("A", "C", "switch"))
        expect(200, rig.reconcile(expect(200, rig.apply(permit))))
        after = expect(200, rig.listen("after", desk="A"))
        routes(after, ["A", "C", "S"])
        expect(200, rig.change("B", "A"))
    print("V1_SINGLE_ROUTE_OK A,B,S -> A,C,S; B->A: 409 -> 200; beats=[0,-6]")


def handoff():
    with closing(RadioRig("overlap")) as rig:
        open_show(rig)
        permit = issue(rig)
        assert issue(rig) == permit
        expect(409, operate(rig, permit, "finish"))
        expect(409, operate(rig, permit, "begin", desk="B"))
        expect(409, operate(rig, permit, "begin", show_id="other"))
        rig.control_process.stop()
        begin = reissue_after_loss(rig, permit, "begin", ["B", "C"])
        assert expect(200, rig.line("A"))["inputs"] == ["B", "C"]
        rig.restart_control()
        no_permit(rig.change("B", "A", "K"))
        expect(409, rig.change("C", "A", "cycle"))
        expect(409, rig.change("A", "B", "protected"))
        dual = expect(200, rig.listen("dual", desk="A"))
        left, right = routes(dual, ["A", "B", "S"], ["A", "C", "S"])
        assert left[0]["sequence"] == right[0]["sequence"] == begin["sequence"]
        finish = reissue_after_loss(rig, permit, "finish", ["C"])
        assert finish["sequence"] > begin["sequence"]
        expect(202, rig.reconcile(finish))
        rig.restart_control()
        expect(409, rig.finish())
        no_permit(rig.change("B", "A", "K"))
        routes(expect(200, rig.listen("actual", desk="A")), ["A", "C", "S"])
        expect(200, rig.reconcile(begin))
        ordinary = expect(200, rig.change("B", "A", "K"))
        expect(200, rig.reconcile(expect(200, rig.apply(ordinary))))
        routes(expect(200, rig.listen("after", desk="B")), ["B", "A", "C", "S"])
        closed = expect(200, rig.finish())
        rig.restart_control()
        assert expect(200, rig.finish()) == closed
        assert expect(200, rig.listen("dual", desk="A")) == dual
        report = expect(200, rig.control("GET", "/reports/" + closed["report_id"]))
        assert report["overlap_receipts"] == [begin, finish], report
        assert dual in report["probes"], report


def two_orders():
    with closing(RadioRig("overlap")) as rig:
        open_show(rig)
        permit = issue(rig)
        begin = expect(200, operate(rig, permit, "begin"))
        ordinary = expect(200, rig.change("B", "C"))
        with ThreadPoolExecutor(max_workers=1) as executor:
            with hold_line_reply(rig) as (received, release):
                in_flight = executor.submit(rig.listen, "race", desk="A")
                parked = expect(200, received.get(timeout=5))
                assert parked["inputs"] == ["B", "C"] and parked["sequence"] == begin["sequence"]
                finish = expect(200, operate(rig, permit, "finish"))
                expect(200, rig.apply(ordinary))
                release.set()
                status, result = in_flight.result(timeout=5)
        if status == 202:
            result = expect(200, rig.listen("race", desk="A"))
        else:
            assert status == 200, (status, result)
        if "routes" in result:
            left, right = routes(result, ["A", "B", "S"], ["A", "C", "S"])
            assert left[0]["sequence"] == right[0]["sequence"] == begin["sequence"]
        else:
            (actual,) = routes(result, ["A", "C", "S"])
            assert actual[0]["sequence"] == finish["sequence"]

    with closing(RadioRig("overlap")) as rig:
        open_show(rig)
        permit = issue(rig)
        expect(200, operate(rig, permit, "begin"))
        ordinary = expect(200, rig.change("B", "C"))
        rig.control_process.stop()
        receipt = expect(200, rig.apply(ordinary))
        rig.restart_control()
        probe = expect(200, rig.listen("shared", desk="A"))
        left, right = routes(probe, ["A", "B", "C", "S"], ["A", "C", "S"])
        assert left[-1] == right[-1] and left[1]["sequence"] == receipt["sequence"]
        rig.control_process.stop()
        expect(200, operate(rig, permit, "finish"))


if __name__ == "__main__":
    if sys.argv[1:] == ["--baseline"]:
        baseline()
    elif sys.argv[1:] == ["--feature"]:
        handoff()
        two_orders()
        print("OVERLAP_HANDOFF_AND_COHERENCE_OK")
    else:
        raise SystemExit("usage: python3 -B -m examples.overlap_lab --baseline|--feature")
