from itertools import combinations
from random import Random
import unittest

from replayloom.contracts import DeskError
from replayloom.tickets.models import group_at, rank_for
from support import DeskCase


class TestTicket(DeskCase):
    def test_partition_merge_has_global_group_order(self):
        body = self.sealed()
        result = self.invoke('directory', cycle='training')
        self.assertEqual(body['total'], '6')
        self.assertEqual([tuple(row['keys']) for row in result['entries']],
                         list(combinations('ABCD', 2)))
        self.assertIsNone(result['next'])

    def test_page_preserves_absolute_ticket_numbers(self):
        self.sealed()
        result = self.invoke('directory', cycle='training', start='2', limit=2)
        self.assertEqual([row['ordinal'] for row in result['entries']], ['2', '3'])
        self.assertEqual(result['next'], '4')
        self.assertEqual([row['lead'] for row in result['lead_intervals']], ['A', 'B'])
        self.assertEqual(result['lead_intervals'][0]['page_first'], '2')

    def test_end_of_population_is_exclusive(self):
        self.sealed()
        with self.assertRaisesRegex(DeskError, 'outside population'):
            self.invoke('preview', cycle='training', ordinal='6')
        page = self.invoke('directory', cycle='training', start='6')
        self.assertEqual(page['entries'], [])
        self.assertIsNone(page['next'])
        self.assertEqual(page['lead_intervals'], [])

    def test_lookup_and_prefix_match(self):
        self.sealed()
        row = self.invoke('lookup', cycle='training', keys=['B', 'D'])
        prefix = self.invoke('lookup', cycle='training', keys=['B'], prefix=True)
        self.assertEqual(row['ordinal'], '4')
        self.assertEqual((prefix['first'], prefix['stop']), ('3', '5'))
        with self.assertRaisesRegex(DeskError, 'cannot form'):
            self.invoke('lookup', cycle='training', keys=['D'], prefix=True)

    def test_rejects_nonnumeric_and_noncanonical_ticket(self):
        self.sealed()
        for value in ('00', '1.0', '+1', True, -1, '9' * 129):
            with self.subTest(value=value), self.assertRaisesRegex(DeskError, 'ordinal'):
                self.invoke('preview', cycle='training', ordinal=value)
        self.assertEqual(tuple(self.invoke('preview', cycle='training', ordinal=0)['keys']), ('A', 'B'))


class TestRankFuzz(unittest.TestCase):
    def test_random_combinatorial_ranks_match_small_exhaustive_reference(self):
        rng = Random(1622)
        for _ in range(120):
            n = rng.randrange(1, 11)
            k = rng.randrange(1, n + 1)
            keys = sorted(rng.sample(list('ABCDEFGHIJKLMNO'), n))
            reference = list(combinations(keys, k))
            for rank in (0, rng.randrange(len(reference)), len(reference) - 1):
                with self.subTest(n=n, k=k, rank=rank):
                    self.assertEqual(group_at(keys, k, rank), reference[rank])
                    self.assertEqual(rank_for(keys, reference[rank]), rank)


class TestDirectoryFault(DeskCase):
    def populate(self, allocation):
        from support import clip

        self.open(size=3)
        for worker, keys in allocation:
            self.ingest(worker=worker, items=[clip(key, (ord(key) - ord('A')) * 16) for key in keys])
        self.invoke('seal', cycle='training')
        return [tuple(row['keys']) for row in self.invoke('directory', cycle='training')['entries']]

    def test_population_ticket_order_is_worker_partition_independent(self):
        allocation = [('north', 'EBC'), ('south', 'DA')]
        split = self.populate(allocation)
        from support import MemoryDesk

        self.store = MemoryDesk()
        self.addCleanup(self.store.db.close)
        grouped = self.populate([('whole', 'CDEAB')])
        self.assertEqual(split, grouped)
        self.assertEqual(split, list(combinations('ABCDE', 3)))
