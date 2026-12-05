import json
from http.client import RemoteDisconnected

from tests.support import RadioRig, scenario


def expect(status, response):
    if response[0] != status:
        raise RuntimeError(f'expected HTTP {status}, received {response!r}')
    return response[1]


def main():
    rig = RadioRig()
    try:
        edition = expect(201, rig.programme())
        expect(201, rig.programme([8, 10]))
        opening = expect(200, rig.control('POST', '/shows', rig.opening(edition['edition_id'])))
        before = expect(200, rig.listen('Q1'))
        permit = expect(200, rig.change())
        proxy = rig.proxies['B']
        proxy.arm('/desk/apply', 'lose')
        try:
            rig.apply(permit)
        except RemoteDisconnected:
            first = expect(200, proxy.take_lost())
        else:
            raise RuntimeError('demo delivery did not lose its reply')
        waiting = expect(202, rig.reconcile())
        expect(409, rig.finish())
        after = expect(200, rig.listen('Q2'))
        rig.restart_desk('B')
        replay = expect(200, rig.apply(permit))
        expect(200, rig.reconcile(replay))
        closed = expect(200, rig.finish())
        rig.restart_control()
        if expect(200, rig.finish()) != closed:
            raise RuntimeError('the reopened show returned a different report number')
        report = expect(200, rig.control('GET', '/reports/' + closed['report_id']))
        expected = {'routes': [['B', 'A', 'S'], ['B', 'S']], 'samples': [[9, 6], [9, 6]],
                    'confirmed_before_receipt': 'A'}
        actual = {'routes': [before['path'], after['path']], 'samples': [before['samples'], after['samples']],
                  'confirmed_before_receipt': waiting['confirmed_inputs']['B']}
        handoff = {'same_receipt': first == replay, 'edition_id': report['opening']['edition_id'],
                   'receipt': report['changes'] == [first], 'probes': report['probes'] == [before, after]}
        expected_handoff = {'same_receipt': True, 'edition_id': edition['edition_id'],
                            'receipt': True, 'probes': True}
        if opening['clock'] != {'start': 0, 'stop': 3} or expected != actual or handoff != expected_handoff:
            raise RuntimeError(f'demo business assertions failed: {actual!r}, {handoff!r}')
        scenario('v3.pending_actual', {'beats': [4, 9, 6], 'window': [1, 3], 'change': 'B to S'},
                 expected, actual, expected_handoff, handoff,
                 ['monitor/routes.py', 'monitor/samples.py', 'desk/change.py', 'show/closing.py'],
                 'Follow the before and after input pointers and count beats 1 and 2 of the first edition.')
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    finally:
        rig.close()


if __name__ == '__main__':
    main()
