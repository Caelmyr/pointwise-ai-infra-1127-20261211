from replayloom.contracts import DeskError, encode
from support import DeskCase


class TestTrainer(DeskCase):
    def test_ready_manifest_covers_real_binary_reads(self):
        self.sealed()
        manifest = self.pickup(self.claim(0))
        self.assertEqual(manifest['frames'], 32)
        self.assertEqual([row['key'] for row in manifest['clips']], ['A', 'B'])
        self.assertEqual(manifest['source_reads'], [{'keys': ['A', 'B'], 'start': 0, 'stop': 32, 'store': 'blob'}])
        checked = self.invoke('check', cycle='training', request='entry', checksum=manifest['checksum'])
        self.assertTrue(checked['valid'])
        self.assertEqual(checked['spans'], [(0, 16), (16, 32)])

    def test_withdrawn_tail_prevents_ready_manifest(self):
        self.sealed()
        receipt = self.claim(0)
        self.withdraw('B')
        blocked = self.pickup(receipt)
        self.assertEqual(blocked['lead'], 'A')
        self.assertEqual(blocked['state'], 'blocked')
        self.assertEqual(blocked['unavailable'], [{'key': 'B', 'reason': 'integrity'}])
        self.assertNotIn('checksum', blocked)
        self.assertNotIn('clips', blocked)
        with self.assertRaisesRegex(DeskError, 'no ready manifest'):
            self.invoke('check', cycle='training', request='entry', checksum='fiction')

    def test_wrong_lead_proof_cannot_pick_up(self):
        self.sealed()
        receipt = self.claim(1)
        with self.assertRaisesRegex(DeskError, 'receipt mismatch'):
            self.pickup(receipt | {'receipt': '0' * 64})
        self.assertEqual(self.pickup(receipt)['state'], 'ready')

    def test_window_cuts_middle_without_reading_unrelated_samples(self):
        self.sealed()
        manifest = self.pickup(self.claim(1))
        window = self.invoke('window', cycle='training', request='entry', checksum=manifest['checksum'],
                             start=12, stop=22)
        self.assertEqual(window['coverage'], 10)
        self.assertEqual([(row['key'], row['offset'], row['frames']) for row in window['slices']],
                         [('A', 12, 4), ('C', 32, 6)])
        self.assertEqual([(row['start'], row['stop']) for row in window['source_reads']], [(12, 16), (32, 38)])

    def test_manifest_rejects_tampered_extent_even_with_original_checksum(self):
        self.sealed()
        manifest = self.pickup(self.claim(0))
        manifest['clips'][1]['batch_start'] += 1
        with self.store.connect(write=True) as db:
            db.execute('UPDATE deliveries SET record=?', (encode(manifest),))
        with self.assertRaisesRegex(DeskError, 'checksum mismatch'):
            self.invoke('check', cycle='training', request='entry', checksum=manifest['checksum'])

    def test_delivery_log_filter_uses_published_state(self):
        self.sealed()
        one = self.claim(0, 'one')
        two = self.claim(1, 'two')
        self.withdraw('B')
        self.pickup(one)
        self.pickup(two)
        table = self.invoke('deliveries', cycle='training', trainer='worker', state='ready')
        self.assertEqual([row['request'] for row in table['records']], ['two'])
        self.assertEqual(table['count'], 1)
