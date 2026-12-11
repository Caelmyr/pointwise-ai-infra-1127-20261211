from replayloom.contracts import DeskError
from support import DeskCase


class TestCustody(DeskCase):
    def test_withdrawal_retry_keeps_first_reason(self):
        self.sealed()
        self.assertTrue(self.withdraw('B')['created'])
        self.assertFalse(self.withdraw('B')['created'])
        with self.assertRaisesRegex(DeskError, 'reason conflicts'):
            self.withdraw('B', 'operator')
        panel = self.invoke('availability', cycle='training')
        self.assertEqual(panel['reasons'], [{'frames': 16, 'items': 1, 'reason': 'integrity'}])
        self.assertEqual(panel['counts'], {'sealed': 4, 'available': 3, 'withdrawn': 1})

    def test_held_lead_cannot_be_withdrawn(self):
        self.sealed()
        hold = self.claim(0)
        with self.assertRaisesRegex(DeskError, 'open lead'):
            self.withdraw('A')
        availability = self.invoke('availability', cycle='training')
        self.assertTrue(availability['entries'][0]['available'])
        self.assertEqual(self.pickup(hold)['state'], 'ready')

    def test_settled_reads_survive_later_withdrawal(self):
        self.sealed()
        hold = self.claim(0)
        first = self.pickup(hold)
        change = self.withdraw('B')
        self.assertEqual(change['settled_requests'], ['entry'])
        second = self.pickup(hold)
        self.assertEqual(first, second)
        self.assertEqual(second['state'], 'ready')

    def test_available_segments_break_at_unavailable_range(self):
        self.sealed()
        self.withdraw('B')
        panel = self.invoke('availability', cycle='training', only_available=True)
        self.assertEqual([item['key'] for item in panel['entries']], ['A', 'C', 'D'])
        self.assertEqual([(row['start'], row['stop']) for row in panel['segments']], [(0, 16), (32, 64)])
        self.assertEqual(panel['stores'][0]['withdrawn_frames'], 16)

    def test_store_window_accounts_withdrawal_and_unregistered_tail(self):
        self.sealed()
        self.withdraw('B')
        panel = self.invoke('availability', cycle='training', store='blob', window={'start': 20, 'stop': 69})
        self.assertEqual(panel['window_totals'], {'start': 20, 'stop': 69, 'available': 32,
                                                 'withdrawn': 12, 'unregistered': 5})
        self.assertEqual(panel['window_exposure'][0]['key'], 'B')
        with self.assertRaisesRegex(DeskError, 'needs a store'):
            self.invoke('availability', cycle='training', window={'start': 0, 'stop': 4})
