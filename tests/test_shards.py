from replayloom.contracts import DeskError
from support import DeskCase, clip


class TestShard(DeskCase):
    def test_worker_resend_with_reordered_rows(self):
        self.open()
        records = [clip('B', 16), clip('A', 0)]
        first = self.ingest(items=records)
        second = self.ingest(items=list(reversed(records)))
        self.assertTrue(first['created'])
        self.assertFalse(second['created'])
        self.assertEqual(first['digest'], second['digest'])
        self.assertEqual(first['affected_stores'][0]['stop'], 32)

    def test_cross_worker_duplicate_rolls_back(self):
        self.open()
        self.ingest(worker='west', items=[clip('B', 0)])
        with self.assertRaisesRegex(DeskError, 'different worker'):
            self.ingest(worker='east', items=[clip('B', 16), clip('A', 32)])
        inventory = self.invoke('inventory', cycle='training')
        self.assertEqual([item['key'] for item in inventory['clips']], ['B'])
        self.assertEqual([row['worker'] for row in inventory['parts']], ['west'])

    def test_cross_worker_overlap_rejected_adjacent_allowed(self):
        self.open()
        self.ingest(worker='one', items=[clip('A', 0, 32)])
        with self.assertRaisesRegex(DeskError, 'overlapping'):
            self.ingest(worker='two', items=[clip('B', 24)])
        self.ingest(worker='two', items=[clip('B', 32)])
        row = self.invoke('inventory', cycle='training', store='blob')
        self.assertEqual([item['start'] for item in row['store_owners']], [0, 32])
        self.assertEqual(row['stores'][0]['unused_frames'], 0)

    def test_frame_profile_checks_alignment(self):
        self.open()
        with self.assertRaisesRegex(DeskError, 'start must align'):
            self.ingest(items=[clip('A', 1)])
        with self.assertRaisesRegex(DeskError, 'end must align'):
            self.ingest(items=[clip('A', 0, 17)])
        self.assertEqual(self.invoke('inventory', cycle='training')['clips'], [])

    def test_forked_worker_rejected_after_seal(self):
        baseline = self.sealed()
        self.assertFalse(self.ingest()['created'])
        with self.assertRaisesRegex(DeskError, 'changes an accepted receipt'):
            self.ingest(items=[clip('A', 0)])
        with self.assertRaisesRegex(DeskError, 'already sealed'):
            self.ingest(worker='other', items=[clip('X', 80)])
        self.assertEqual(self.invoke('seal', cycle='training')['digest'], baseline['digest'])

    def test_store_window_with_gaps_and_filtered_worker(self):
        self.open()
        self.ingest(worker='right', items=[clip('A', 0), clip('C', 48)])
        self.ingest(worker='left', items=[clip('B', 16, store='alternate')])
        row = self.invoke('inventory', cycle='training', worker='right', store='blob')
        self.assertEqual(row['worker_summary']['items'], 2)
        self.assertEqual(row['stores'][0]['unused_frames'], 32)
        self.assertEqual(row['filtered_coverage'][0]['stores'], ['blob'])
