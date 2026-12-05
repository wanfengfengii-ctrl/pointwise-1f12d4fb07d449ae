from http.client import RemoteDisconnected

from tests.support import RadioCase, scenario


class OperationTests(RadioCase):
    def test_listen_after_change(self):
        opening = self.open_show()
        before = self.expect(200, self.rig.listen('Q1'))
        receipt = self.expect(200, self.rig.apply(self.permit()))
        settled = self.expect(200, self.rig.reconcile(receipt))
        after = self.expect(200, self.rig.listen('Q2'))
        self.assertEqual(before['edition_id'], opening['edition_id'])
        self.assertEqual(after['edition_id'], opening['edition_id'])
        expected = {'first': ['B', 'A', 'S'], 'second': ['B', 'S'], 'samples': [[9, 6], [9, 6]]}
        actual = {'first': before['path'], 'second': after['path'],
                  'samples': [before['samples'], after['samples']]}
        self.assertEqual(actual, expected)
        self.assertEqual(settled['confirmed_inputs'], {'A': 'S', 'B': 'S'})
        scenario('v3', {'beats': [4, 9, 6], 'window': [1, 3], 'B': ['A', 'S']}, expected,
                 actual, {'A': 'S', 'B': 'S'}, settled['confirmed_inputs'],
                 ['monitor/routes.py', 'monitor/samples.py', 'desk/change.py', 'wiring/reconcile.py'],
                 'Follow B to A to S before the landing and B to S afterwards. Read beats 1 and 2 by index.')

    def test_pending_actual(self):
        opening = self.open_show()
        permit = self.permit()
        before = self.expect(200, self.rig.listen('Q1'))
        proxy = self.rig.proxies['B']
        proxy.arm('/desk/apply', 'lose')
        with self.assertRaises(RemoteDisconnected):
            self.rig.apply(permit)
        receipt = self.expect(200, proxy.take_lost())
        after = self.expect(200, self.rig.listen('Q2'))
        status = self.expect(200, self.rig.control('GET', '/shows/X'))
        self.assertEqual(status['confirmed_inputs']['B'], 'A')
        self.assertEqual(status['pending'], permit)
        self.assertEqual(before['path'], ['B', 'A', 'S'])
        self.assertEqual(after['path'], ['B', 'S'])
        self.assertEqual(after['hops'], [{'desk': 'B', 'input': 'S', 'sequence': receipt['sequence']}])
        for probe in (before, after):
            self.assertEqual(probe['edition_id'], opening['edition_id'])
            self.assertEqual(probe['samples'], [9, 6])

    def test_provenance(self):
        self.open_show()
        first = self.expect(200, self.rig.listen('Q1'))
        self.assertEqual(first['hops'], [{'desk': 'B', 'input': 'A', 'sequence': 0},
                                        {'desk': 'A', 'input': 'S', 'sequence': 0}])
        receipt = self.expect(200, self.rig.apply(self.permit()))
        second = self.expect(200, self.rig.listen('Q2'))
        line = self.expect(200, self.rig.line('B'))
        self.assertEqual(receipt['sequence'], 1)
        self.assertEqual(second['hops'], [{'desk': 'B', 'input': 'S', 'sequence': 1}])
        self.assertEqual(second['hops'][0], {field: line[field] for field in ('desk', 'input', 'sequence')})

    def test_route_unavailable(self):
        self.open_show()
        proxy = self.rig.proxies['A']
        proxy.arm('/desk/line?show_id=X', 'hold')
        waiting = self.expect(202, self.rig.listen('Q'))
        self.assertEqual(waiting['status'], 'pending')
        self.expect(200, proxy.deliver())
        recovered = self.expect(200, self.rig.listen('Q'))
        self.assertEqual(recovered['path'], ['B', 'A', 'S'])
        self.assertEqual(recovered['samples'], [9, 6])
        self.assertEqual(self.expect(200, self.rig.listen('Q')), recovered)
        report = self.expect(200, self.rig.finish())
        saved = self.expect(200, self.rig.control('GET', '/reports/' + report['report_id']))
        self.assertEqual(saved['probes'], [recovered])

    def test_probe_replay(self):
        self.open_show()
        first = self.expect(200, self.rig.listen('Q1'))
        receipt = self.expect(200, self.rig.apply(self.permit()))
        self.expect(200, self.rig.reconcile(receipt))
        second = self.expect(200, self.rig.listen('Q2'))
        self.assertEqual(first['path'], ['B', 'A', 'S'])
        self.assertEqual(second['path'], ['B', 'S'])
        self.assertEqual(self.expect(200, self.rig.listen('Q1')), first)
        self.expect(409, self.rig.listen('Q1', start=0))

    def test_change_cycle(self):
        self.open_show()
        self.expect(409, self.rig.change(desk='A', upstream='B'))
        state = self.expect(200, self.rig.control('GET', '/shows/X'))
        self.assertIsNone(state['pending'])
        self.assertEqual(state['confirmed_inputs'], {'A': 'S', 'B': 'A'})
        self.assertEqual(self.expect(200, self.rig.line('A'))['sequence'], 0)

    def test_wrong_desk(self):
        self.open_show()
        permit = self.permit()
        self.expect(409, self.rig.apply(permit, desk='A'))
        for desk, upstream in (('A', 'S'), ('B', 'A')):
            self.assertEqual(self.expect(200, self.rig.line(desk))['input'], upstream)
            self.assertEqual(self.expect(200, self.rig.line(desk))['sequence'], 0)
            self.expect(404, self.rig.receipt(desk, 'K'))

    def test_parameter_binding(self):
        self.open_show(inputs_edition := 'same-prior', self.programme())
        permit = self.permit(show_id=inputs_edition)
        self.expect(409, self.rig.apply(permit, show_id='elsewhere'))
        self.expect(409, self.rig.apply({**permit, 'input': 'A'}))
        self.assertEqual(self.expect(200, self.rig.line('B', inputs_edition)),
                         {'show_id': inputs_edition, 'desk': 'B', 'input': 'A', 'sequence': 0})
        self.expect(404, self.rig.receipt('B', 'K', inputs_edition))
        receipt = self.expect(200, self.rig.apply(permit))
        self.expect(409, self.rig.apply({**permit, 'input': 'A'}))
        self.assertEqual(self.expect(200, self.rig.receipt('B', 'K', inputs_edition)), receipt)
        self.assertEqual(self.expect(200, self.rig.line('B', inputs_edition))['sequence'], 1)

    def test_apply_replay(self):
        self.open_show()
        permit = self.permit()
        proxy = self.rig.proxies['B']
        proxy.arm('/desk/apply', 'lose')
        with self.assertRaises(RemoteDisconnected):
            self.rig.apply(permit)
        first = self.expect(200, proxy.take_lost())
        self.assertEqual(self.expect(202, self.rig.reconcile())['change_id'], 'K')
        self.rig.restart_desk('B')
        replay = self.expect(200, self.rig.apply(permit))
        self.assertEqual(replay, first)
        self.assertEqual(replay['sequence'], 1)
        settled = self.expect(200, self.rig.reconcile(replay))
        self.assertEqual(settled['confirmed_inputs'], {'A': 'S', 'B': 'S'})
        scenario('v5', {'show_id': 'X', 'change_id': 'K', 'delivery': 'commit then lose reply'},
                 {'same_receipt': True, 'sequence': 1},
                 {'same_receipt': first == replay, 'sequence': replay['sequence']},
                 {'A': 'S', 'B': 'S'}, settled['confirmed_inputs'],
                 ['desk/store.py', 'desk/change.py', 'desk/receipts.py', 'wiring/reconcile.py'],
                 'K is the first B landing. Its replay returns the receipt captured before the connection was closed.')

    def test_no_receipt(self):
        self.open_show()
        permit = self.permit()
        proxy = self.rig.proxies['B']
        proxy.arm('/desk/apply', 'hold')
        with self.assertRaises(RemoteDisconnected):
            self.rig.apply(permit)
        self.expect(404, self.rig.receipt('B', 'K'))
        self.assertEqual(self.expect(200, self.rig.line('B'))['input'], 'A')
        expected = {'status': 'pending', 'change_id': 'K', 'confirmed_inputs': {'A': 'S', 'B': 'A'}}
        self.assertEqual(self.expect(202, self.rig.reconcile()), expected)
        self.expect(200, proxy.deliver())
        self.assertEqual(self.expect(200, self.rig.line('B'))['input'], 'S')
        self.assertEqual(self.expect(202, self.rig.reconcile()), expected)

    def test_replay_identity(self):
        self.open_show()
        permit = self.permit()
        receipt = self.expect(200, self.rig.apply(permit))
        self.rig.restart_desk('B')
        self.assertEqual(self.expect(200, self.rig.apply(permit)), receipt)
        self.assertEqual(self.expect(200, self.rig.receipt('B', 'K')), receipt)
        self.assertEqual(self.expect(200, self.rig.line('B'))['sequence'], receipt['sequence'])
        self.expect(200, self.rig.reconcile(receipt))
        next_permit = self.permit(upstream='A', change_id='K2')
        next_receipt = self.expect(200, self.rig.apply(next_permit))
        self.assertEqual(next_receipt['sequence'], receipt['sequence'] + 1)
        self.assertEqual(self.expect(200, self.rig.apply(permit)), receipt)
        self.assertEqual(self.expect(200, self.rig.line('B'))['input'], 'A')

    def test_receipt_match(self):
        edition = self.programme()
        self.open_show('X', edition)
        self.open_show('Y', edition)
        this_permit = self.permit()
        other = self.expect(200, self.rig.apply(self.permit(show_id='Y')))
        self.expect(409, self.rig.reconcile(other))
        state = self.expect(200, self.rig.control('GET', '/shows/X'))
        self.assertEqual(state['pending'], this_permit)
        self.assertEqual(state['confirmed_inputs']['B'], 'A')
        receipt = self.expect(200, self.rig.apply(this_permit))
        settled = self.expect(200, self.rig.reconcile(receipt))
        self.assertEqual(self.expect(200, self.rig.reconcile(receipt)), settled)
        report = self.expect(200, self.rig.finish())
        body = self.expect(200, self.rig.control('GET', '/reports/' + report['report_id']))
        self.assertEqual(body['changes'], [receipt])

    def test_invalid_window(self):
        self.open_show()
        self.expect(422, self.rig.listen(start=2, stop=4))
        self.assertEqual(self.expect(200, self.rig.listen())['samples'], [9, 6])

    def test_bounds(self):
        self.open_show()
        for start, stop in ((-1, 1), (1, 1), (3, 2), (2, 4), (0.0, 1), (0, True), (None, 2)):
            with self.subTest(start=start, stop=stop):
                self.expect(422, self.rig.listen('limits', start, stop))
        self.assertEqual(self.expect(200, self.rig.listen('limits', 0, 1))['samples'], [4])
        self.assertEqual(self.expect(200, self.rig.listen('full', 0, 3))['samples'], [4, 9, 6])


class BranchOperationTests(RadioCase):
    sample = 'branches'

    def test_single_pending(self):
        opening = self.open_show()
        permit = self.permit(desk='B', upstream='C')
        self.expect(409, self.rig.change(desk='A', upstream='C', change_id='independent'))
        state = self.expect(200, self.rig.control('GET', '/shows/X'))
        self.assertEqual(state['pending'], permit)
        self.assertEqual(state['confirmed_inputs'], opening['inputs'])
        self.assertEqual(self.expect(200, self.rig.change(desk='B', upstream='C')), permit)

    def test_wrong_desk_with_same_prior_input(self):
        self.open_show()
        permit = self.permit(desk='B', upstream='C')
        self.expect(409, self.rig.apply(permit, desk='A'))
        self.expect(409, self.rig.apply({**permit, 'input': 'S'}))
        for desk in ('A', 'B'):
            self.assertEqual(self.expect(200, self.rig.line(desk)),
                             {'show_id': 'X', 'desk': desk, 'input': 'S', 'sequence': 0})
            self.expect(404, self.rig.receipt(desk, 'K'))
        receipt = self.expect(200, self.rig.apply(permit))
        self.assertEqual(receipt['input'], 'C')
        self.assertEqual(self.expect(200, self.rig.listen())['path'], ['B', 'C', 'S'])
