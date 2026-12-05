from http.client import RemoteDisconnected

from tests.support import RadioCase, scenario


class OpeningTests(RadioCase):
    def test_open_chain(self):
        edition = self.programme()
        opening = self.open_show(edition_id=edition)
        self.assertEqual(opening['edition_id'], edition)
        clock = {'start': 0, 'stop': 3}
        self.assertEqual(opening['clock'], clock)
        self.assertEqual(opening['inputs'], {'A': 'S', 'B': 'A'})
        self.assertEqual(self.expect(200, self.rig.line('A'))['input'], 'S')
        self.assertEqual(self.expect(200, self.rig.line('B'))['input'], 'A')
        probe = self.expect(200, self.rig.listen())
        self.assertEqual(probe['path'], ['B', 'A', 'S'])
        self.assertEqual(probe['samples'], [9, 6])
        scenario('v1', {'beats': [4, 9, 6], 'inputs': {'A': 'S', 'B': 'A'}},
                 clock, opening['clock'], {'path': ['B', 'A', 'S'], 'samples': [9, 6]},
                 {key: probe[key] for key in ('path', 'samples')},
                 ['program/clock.py', 'wiring/topology.py', 'show/opening.py', 'monitor/probes.py'],
                 'Three beats give the range [0,3). B follows A to S and beats 1 and 2 are 9 and 6.')

    def test_cycle_rejected(self):
        bad = self.rig.opening(self.programme(), inputs={'A': 'B', 'B': 'A'})
        self.expect(409, self.rig.control('POST', '/shows', bad))
        self.expect(404, self.rig.line('A'))
        self.expect(404, self.rig.line('B'))
        self.expect(404, self.rig.control('GET', '/shows/X'))

    def test_edition(self):
        old = self.programme()
        new = self.expect(201, self.rig.programme([8, 10]))
        self.assertNotEqual(new['edition_id'], old)
        self.assertEqual(new['beat_count'], 2)
        for beats in ([], [2, 4.0], [True], ['4']):
            with self.subTest(beats=beats):
                self.expect(422, self.rig.programme(beats))
        self.expect(422, self.rig.control('POST', '/programs', {'program_id': 'P'}))
        negative = self.expect(201, self.rig.programme([0, -7]))
        opening = self.open_show(edition_id=old)
        self.assertEqual(opening['edition_id'], old)
        self.assertEqual(opening['clock'], {'start': 0, 'stop': 3})
        first = self.expect(200, self.rig.listen(start=0, stop=3))
        self.assertEqual(first['edition_id'], old)
        self.assertEqual(first['samples'], [4, 9, 6])
        self.open_show('Y', negative['edition_id'])
        self.assertEqual(self.expect(200, self.rig.listen(start=0, stop=2, show_id='Y'))['samples'], [0, -7])

    def test_installation(self):
        edition = self.programme()
        opening = self.open_show(edition_id=edition)
        expected = [
            {'kind': 'installation', 'show_id': 'X', 'desk': 'A', 'edition_id': edition,
             'input': 'S', 'sequence': 0},
            {'kind': 'installation', 'show_id': 'X', 'desk': 'B', 'edition_id': edition,
             'input': 'A', 'sequence': 0},
        ]
        self.assertEqual(opening['installations'], expected)
        for desk, upstream in (('A', 'S'), ('B', 'A')):
            self.assertEqual(self.expect(200, self.rig.line(desk)),
                             {'show_id': 'X', 'desk': desk, 'input': upstream, 'sequence': 0})

    def test_install_retry(self):
        request = self.rig.opening(self.programme())
        proxy = self.rig.proxies['B']
        proxy.arm('/desk/install', 'lose')
        pending = self.expect(202, self.rig.control('POST', '/shows', request))
        self.assertEqual(pending['awaiting'], ['B'])
        original = self.expect(200, proxy.take_lost())
        self.assertIsNone(self.expect(200, self.rig.control('GET', '/shows/X'))['opening'])
        installed_line = self.expect(200, self.rig.line('B'))
        self.assertEqual(installed_line['input'], 'A')
        self.assertEqual(installed_line['sequence'], 0)
        self.rig.restart_desk('B')
        self.rig.restart_control()
        opening = self.expect(200, self.rig.control('POST', '/shows', request))
        self.assertEqual(opening['installations'][1], original)
        self.assertEqual(self.expect(200, self.rig.line('B')), installed_line)
        receipt = self.expect(200, self.rig.apply(self.permit()))
        self.assertEqual(receipt['sequence'], 1)
        self.assertEqual(self.expect(200, self.rig.control('POST', '/shows', request)), opening)
        self.assertEqual(self.expect(200, self.rig.line('B'))['input'], 'S')

    def test_registration(self):
        request = self.rig.opening(self.programme(), inputs={'A': 'S', 'B': 'A'})
        request['connections'] = {'A': ['S', 'B'], 'B': ['S']}
        self.expect(409, self.rig.control('POST', '/shows', request))
        self.expect(404, self.rig.line('A'))
        self.expect(404, self.rig.line('B'))
        request['inputs'] = {'A': 'S'}
        self.expect(409, self.rig.control('POST', '/shows', request))
        self.expect(404, self.rig.line('A'))
