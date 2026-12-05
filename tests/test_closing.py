from http.client import RemoteDisconnected

from tests.support import RadioCase, scenario


class ClosingTests(RadioCase):
    def test_pending_blocks_close(self):
        self.open_show()
        self.permit()
        self.expect(409, self.rig.finish())
        self.assert_missing_report()
        self.assertEqual(self.expect(200, self.rig.listen())['path'], ['B', 'A', 'S'])

    def test_applied_unreconciled(self):
        self.open_show()
        permit = self.permit()
        proxy = self.rig.proxies['B']
        proxy.arm('/desk/apply', 'hold')
        with self.assertRaises(RemoteDisconnected):
            self.rig.apply(permit)
        self.expect(409, self.rig.finish())
        self.assert_missing_report()
        self.assertEqual(self.expect(200, self.rig.listen('before'))['path'], ['B', 'A', 'S'])
        self.expect(200, proxy.deliver())
        proxy.arm('/desk/apply', 'lose')
        with self.assertRaises(RemoteDisconnected):
            self.rig.apply(permit)
        self.expect(200, proxy.take_lost())
        self.expect(409, self.rig.finish())
        self.assert_missing_report()
        self.assertEqual(self.expect(200, self.rig.listen('after'))['path'], ['B', 'S'])
        self.assertEqual(self.expect(200, self.rig.control('GET', '/shows/X'))['status'], 'open')

    def test_close_after_reconcile(self):
        self.open_show()
        permit = self.permit()
        proxy = self.rig.proxies['B']
        proxy.arm('/desk/apply', 'lose')
        with self.assertRaises(RemoteDisconnected):
            self.rig.apply(permit)
        self.expect(200, proxy.take_lost())
        self.expect(409, self.rig.finish())
        receipt = self.expect(200, self.rig.apply(permit))
        self.expect(200, self.rig.reconcile(receipt))
        report = self.expect(200, self.rig.finish())
        body = self.expect(200, self.rig.control('GET', '/reports/' + report['report_id']))
        self.assertEqual(body['changes'], [receipt])
        self.assertEqual(self.expect(200, self.rig.finish()), report)
        self.expect(409, self.rig.finish(close_id='another'))
        self.expect(409, self.rig.change(upstream='A', change_id='late'))

    def test_reload_report(self):
        opening = self.open_show()
        before = self.expect(200, self.rig.listen('Q1'))
        receipt = self.expect(200, self.rig.apply(self.permit()))
        self.expect(200, self.rig.reconcile(receipt))
        after = self.expect(200, self.rig.listen('Q2'))
        closed = self.expect(200, self.rig.finish())
        path = '/reports/' + closed['report_id']
        original = self.expect(200, self.rig.control('GET', path))
        edited = self.expect(201, self.rig.programme([8, 10]))
        self.assertNotEqual(edited['edition_id'], opening['edition_id'])
        self.rig.desks['A'].stop()
        self.rig.desks['B'].stop()
        self.rig.restart_control()
        self.assertEqual(self.expect(200, self.rig.finish()), closed)
        restored = self.expect(200, self.rig.control('GET', path))
        self.assertEqual(restored, original)
        self.assertEqual(restored['opening'], opening)
        self.assertEqual(restored['changes'], [receipt])
        self.assertEqual(restored['probes'], [before, after])
        self.assertEqual([point['samples'] for point in restored['probes']], [[9, 6], [9, 6]])
        routes = [point['path'] for point in restored['probes']]
        self.assertEqual(routes, [['B', 'A', 'S'], ['B', 'S']])
        scenario('v8', {'programme_editions': [[4, 9, 6], [8, 10]], 'desks_offline': ['A', 'B']},
                 {'same_report': True, 'same_edition': True},
                 {'same_report': original == restored,
                  'same_edition': restored['opening']['edition_id'] == opening['edition_id']},
                 [['B', 'A', 'S'], ['B', 'S']], routes,
                 ['show/closing.py', 'show/history.py', 'show/session.py', 'monitor/history.py'],
                 'Check the frozen before/after paths by hand and compare the recovered report with the one read before restart.')

    def test_unknown_report(self):
        self.expect(404, self.rig.control('GET', '/reports/unknown'))

    def test_snapshot(self):
        opening = self.open_show()
        first = self.expect(200, self.rig.listen('Q2'))
        one = self.expect(200, self.rig.apply(self.permit(change_id='K2')))
        self.expect(200, self.rig.reconcile(one))
        second = self.expect(200, self.rig.listen('Q1'))
        two = self.expect(200, self.rig.apply(self.permit(upstream='A', change_id='K1')))
        self.expect(200, self.rig.reconcile(two))
        closed = self.expect(200, self.rig.finish())
        self.expect(201, self.rig.programme([8, 10]))
        self.rig.restart_control()
        self.assertEqual(self.expect(200, self.rig.finish()), closed)
        report = self.expect(200, self.rig.control('GET', '/reports/' + closed['report_id']))
        self.assertEqual(report['opening'], opening)
        self.assertEqual(report['changes'], [one, two])
        self.assertEqual(report['probes'], [first, second])
        self.assertEqual([probe['path'] for probe in report['probes']], [['B', 'A', 'S'], ['B', 'S']])
        self.assertEqual(self.expect(200, self.rig.listen('Q2')), first)
