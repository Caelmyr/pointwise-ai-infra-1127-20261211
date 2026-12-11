from replayloom.contracts import DeskError
from replayloom.db import Store
from support import DeskCase


class TestAdmission(DeskCase):
    def test_request_retry_checks_ticket_identity(self):
        self.sealed()
        first = self.claim(0)
        second = self.claim(0)
        self.assertTrue(first['created'])
        self.assertFalse(second['created'])
        self.assertEqual(first['receipt'], second['receipt'])
        self.assertEqual(first['lead']['key'], 'A')
        with self.assertRaisesRegex(DeskError, 'different receipt'):
            self.claim(1)

    def test_trainer_owner_checked_on_recover(self):
        self.use_disk()
        self.sealed()
        first = self.claim(0)
        self.store = Store(self.path)
        with self.assertRaisesRegex(DeskError, 'belongs to another trainer'):
            self.invoke('recover', cycle='training', request=first['request'], trainer='elsewhere')
        recovered = self.invoke('recover', cycle='training', request=first['request'], trainer='worker')
        self.assertEqual(recovered['receipt'], first['receipt'])
        self.assertFalse(recovered['created'])

    def test_open_ticket_with_unavailable_tail_cannot_be_claimed(self):
        self.sealed()
        self.withdraw('B')
        with self.assertRaisesRegex(DeskError, 'unavailable'):
            self.claim(0)
        held = self.claim(1)
        self.assertEqual(held['lead']['key'], 'A')
        examined = self.invoke('trace', cycle='training', ordinal='0')
        self.assertFalse(examined['records'])

    def test_receipt_verification_round_trip_and_mismatch(self):
        self.sealed()
        receipt = self.claim(3)
        query = {'cycle': 'training', 'trainer': 'worker', 'request': 'entry'}
        self.assertTrue(self.invoke('verify', **query, observed=receipt)['valid'])
        altered = receipt | {'ordinal': '4'}
        result = self.invoke('verify', **query, observed=altered)
        self.assertFalse(result['valid'])
        self.assertEqual(result['mismatches'], ['ordinal'])

    def test_queue_cursor_and_live_hold_count(self):
        self.sealed()
        one = self.claim(0, 'one')
        self.claim(4, 'two')
        self.pickup(one)
        queue = self.invoke('queue', cycle='training', trainer='worker', limit=1)
        self.assertEqual(queue['counts']['ready'], 1)
        self.assertEqual(queue['next'], 'one')
        self.assertEqual(queue['held_leads'], [{'lead': 'B', 'requests': 1, 'first_request': 'two'}])
        second = self.invoke('queue', cycle='training', trainer='worker', after=queue['next'])
        self.assertEqual([row['request'] for row in second['rows']], ['two'])
        self.assertIsNone(second['next'])

    def test_queue_excludes_other_trainers_from_paging(self):
        self.sealed()
        self.claim(0, request='m1', trainer='other')
        first = self.claim(1, request='m2')
        table = self.invoke('queue', cycle='training', trainer='worker', after='m1')
        self.assertEqual(table['range'], {'first': 'm2', 'last': 'm2', 'total': 1})
        self.assertEqual(table['rows'][0]['request'], first['request'])
        self.assertEqual(table['held_leads'], [{'lead': 'A', 'requests': 1, 'first_request': 'm2'}])
