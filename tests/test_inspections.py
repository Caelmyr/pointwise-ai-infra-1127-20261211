from replayloom.contracts import DeskError, encode, fingerprint
from support import DeskCase, clip


class TestInspection(DeskCase):
    def test_account_distinguishes_seal_and_availability(self):
        self.open()
        self.ingest(worker='one', items=[clip('A', 0), clip('B', 16)])
        self.ingest(worker='two', items=[clip('C', 32, 32)])
        self.invoke('seal', cycle='training')
        self.withdraw('B')
        self.pickup(self.claim(1))
        report = self.invoke('account', cycle='training')
        self.assertEqual(report['totals'], {'available_frames': 48, 'withdrawn_frames': 16,
                                            'sealed_frames': 64})
        self.assertEqual([row['consumed_frames'] for row in report['usage']], [16, 32])
        self.assertTrue(all(report['checks'].values()))

    def test_reconcile_known_receipt_before_and_after_pickup(self):
        self.sealed()
        held = self.claim(0)
        report = self.invoke('reconcile', cycle='training', request='entry')
        self.assertEqual(report['records'][0]['state'], 'holding')
        self.assertTrue(report['consistent'])
        self.withdraw('B')
        self.pickup(held)
        report = self.invoke('reconcile', cycle='training', request='entry')
        self.assertEqual(report['records'][0]['state'], 'blocked')
        self.assertTrue(report['consistent'])

    def test_reconcile_audit_does_not_trust_self_consistent_checksum(self):
        self.sealed()
        manifest = self.pickup(self.claim(0))
        manifest['clips'][0]['key'] = 'C'
        del manifest['checksum']
        digest = fingerprint(manifest)
        with self.store.connect(write=True) as db:
            db.execute('UPDATE deliveries SET record=?', (encode(manifest | {'checksum': digest}),))
        report = self.invoke('reconcile', cycle='training', request='entry')
        self.assertFalse(report['consistent'])
        self.assertEqual(report['records'][0]['problems'], ['manifest_order'])

    def test_trace_keeps_requests_for_exact_ticket(self):
        self.sealed()
        self.claim('2', 'one')
        self.claim(1, 'two')
        self.pickup(self.claim(2, 'three', trainer='other'))
        history = self.invoke('trace', cycle='training', ordinal='2')
        self.assertEqual([row['request'] for row in history['records']], ['one', 'three'])
        self.assertEqual(history['summary']['trainers'], ['other', 'worker'])
        self.assertEqual(history['summary']['states'], {'holding': 1, 'ready': 1, 'blocked': 0})

    def test_empty_reconciliation_distinguishes_missing_request(self):
        self.sealed()
        all_rows = self.invoke('reconcile', cycle='training')
        self.assertEqual(all_rows['records'], [])
        self.assertTrue(all_rows['consistent'])
        with self.assertRaisesRegex(DeskError, 'not found'):
            self.invoke('reconcile', cycle='training', request='missing')

    def test_checks_show_corruption_of_seal_inventory_independent_of_delivery(self):
        self.sealed()
        with self.store.connect(write=True) as db:
            db.execute("UPDATE clips SET frames=24 WHERE key='C'")
        report = self.invoke('account', cycle='training')
        self.assertFalse(report['checks']['inventory_matches_seal'])
        self.assertFalse(report['checks']['availability_balanced'])
        self.assertTrue(report['checks']['population_matches_seal'])
