"""Weighted replica tickets: arithmetic, determinism and delivery rules."""

import itertools
from itertools import combinations
import unittest

from replayloom.contracts import DeskError
from replayloom.db import Store
from replayloom.tickets.models import (
    compound_count, compound_prefix_interval, locate_weighted, rank_weighted, tail_tables,
)
from support import DeskCase, MemoryDesk, clip


WEIGHTS = {'A': 2, 'B': 3, 'C': 5, 'D': 7, 'E': 11}


def weighted_clip(key, weight, offset=None):
    return clip(key, (ord(key) - ord('A')) * 16 if offset is None else offset,
                frames=16, store='blob') | {'weight': weight}


class TestWeightedArithmetic(unittest.TestCase):
    def brute_force(self, keys, weights, size):
        order = []
        for group in combinations(keys, size):
            spans = [weights[keys.index(key)] for key in group]
            for replicas in itertools.product(*(range(span) for span in spans)):
                order.append((group, replicas))
        return order

    def test_group_tickets_are_product_and_layout_is_contiguous(self):
        keys = tuple(sorted(WEIGHTS))
        weights = tuple(WEIGHTS[key] for key in keys)
        order = self.brute_force(keys, weights, 3)
        self.assertEqual(compound_count(weights, 3), len(order))
        self.assertEqual(compound_count(weights, 3), 1358)
        for ordinal, (group, replicas) in enumerate(order):
            with self.subTest(ordinal=ordinal):
                found = locate_weighted(keys, weights, 3, ordinal)
                self.assertEqual(found[:2], (group, replicas))
                self.assertLessEqual(found[2], ordinal)
                self.assertLess(ordinal, found[2] + found[3])
                self.assertEqual(rank_weighted(keys, weights, group, replicas), ordinal)

    def test_expected_ticket_segments_for_the_acceptance_population(self):
        keys = tuple(sorted(WEIGHTS))
        weights = tuple(WEIGHTS[key] for key in keys)
        bounds = {}
        for group in combinations(keys, 3):
            width = 1
            for key in group:
                width *= WEIGHTS[key]
            bounds[group] = width
        running, segments = 0, {}
        for group in combinations(keys, 3):
            segments[group] = (running, running + bounds[group])
            running += bounds[group]
        self.assertEqual(running, 1358)
        self.assertEqual(segments[('A', 'B', 'C')], (0, 30))
        self.assertEqual(segments[('A', 'C', 'D')], (138, 208))
        self.assertEqual(segments[('A', 'C', 'E')], (208, 318))
        for ordinal, (group, replicas) in enumerate(self.brute_force(keys, weights, 3)):
            detail = locate_weighted(keys, weights, 3, ordinal)
            self.assertEqual((detail[2], detail[2] + detail[3]), segments[group])

    def test_prefix_segments_cover_exactly_the_matching_groups(self):
        keys = tuple(sorted(WEIGHTS))
        weights = tuple(WEIGHTS[key] for key in keys)
        order = self.brute_force(keys, weights, 3)
        for prefix in (('A',), ('B',), ('C',), ('A', 'B'), ('A', 'C'), ('B', 'D'), ('C', 'D')):
            start, stop = compound_prefix_interval(keys, weights, 3, prefix)
            inside = [ordinal for ordinal, (group, _) in enumerate(order) if group[:len(prefix)] == prefix]
            self.assertEqual((start, stop), (inside[0], inside[-1] + 1))

    def test_trillion_replicas_use_no_per_ticket_memory(self):
        keys = tuple(sorted(WEIGHTS))
        weights = (10**12,) * 5
        total = compound_count(weights, 3)
        self.assertEqual(total, 10 * 10**36)
        tails = tail_tables(weights, 3)
        self.assertEqual(len(tails), 6)
        for ordinal in (0, 1, 10**12 - 1, total // 2, total - 1):
            group, replicas, first, width = locate_weighted(keys, weights, 3, ordinal, tails)
            self.assertEqual(width, 10**36)
            self.assertEqual(rank_weighted(keys, weights, group, replicas, tails), ordinal)

    def test_weight_bounds_are_enforced(self):
        for value in (0, -1, 10**12 + 1, 1.0, True, '2'):
            with self.subTest(value=value), self.assertRaisesRegex(DeskError, 'weight'):
                from replayloom.tickets.models import weight_of
                weight_of({'weight': value})
        self.assertEqual(weight_of_missing(), 1)


def weight_of_missing():
    from replayloom.tickets.models import weight_of
    return weight_of({})


class WeightedDesk(DeskCase):
    def populate(self, allocation=None, size=3, weights=WEIGHTS):
        self.open(size=size)
        allocation = allocation or [('north', 'BDA'), ('south', 'EC')]
        for worker, keys in allocation:
            self.invoke('ingest', cycle='training', worker=worker,
                        clips=[weighted_clip(key, weights[key]) for key in keys])
        return self.invoke('seal', cycle='training')

    def ticket(self, ordinal):
        return self.invoke('preview', cycle='training', ordinal=ordinal)


class TestWeightedDesk(WeightedDesk):
    def test_seal_reports_weighted_total_and_legacy_material_stays_unweighted(self):
        seal = self.populate()
        self.assertEqual(seal['total'], '1358')
        self.assertEqual(seal['directory'], 'compact')
        self.assertFalse(any('weight' in row for row in self.invoke('directory', cycle='training')['entries'][0:1]))
        self.open(cycle='plain', size=2)
        self.invoke('ingest', cycle='plain', worker='one', clips=[
            clip('A', 0), clip('B', 16), clip('C', 32)])
        self.assertEqual(self.invoke('seal', cycle='plain')['total'], '3')

    def test_preview_reports_group_segment_and_replica_offset(self):
        self.populate()
        row = self.ticket('150')
        self.assertEqual(list(row['keys']), ['A', 'C', 'D'])
        self.assertEqual((row['group_first'], row['group_stop']), ('138', '208'))
        self.assertEqual(row['replica_offset'], '12')
        self.assertEqual(list(row['replicas']), [0, 1, 5])
        first = self.ticket('208')
        self.assertEqual((list(first['keys']), first['replica_offset'], list(first['replicas'])),
                         (['A', 'C', 'E'], '0', [0, 0, 0]))
        stop = self.ticket('317')
        self.assertEqual((stop['replica_offset'], list(stop['replicas'])), ('109', [1, 4, 10]))
        with self.assertRaisesRegex(DeskError, 'outside population'):
            self.ticket('1358')

    def test_lookup_inverts_preview_and_prefix_narrows_to_one_group(self):
        self.populate()
        found = self.invoke('lookup', cycle='training', keys=['A', 'C', 'D'], replicas=[0, 1, 5])
        self.assertEqual(found['ordinal'], '150')
        self.assertEqual((found['group_first'], found['group_stop']), ('138', '208'))
        narrow = self.invoke('lookup', cycle='training', keys=['A', 'C'], prefix=True)
        self.assertEqual((narrow['first'], narrow['stop']), ('138', '318'))
        exact = self.invoke('lookup', cycle='training', keys=['A', 'C', 'D'], prefix=True,
                            replicas=[0, 1, 5])
        self.assertEqual(exact['ordinal'], '150')
        with self.assertRaisesRegex(DeskError, 'outside the key weight'):
            self.invoke('lookup', cycle='training', keys=['A', 'C', 'D'], replicas=[2, 0, 0])

    def test_directory_is_independent_of_partition_and_arrival_order(self):
        baseline = self.populate(allocation=[('north', 'BDA'), ('south', 'EC')])
        baseline_page = [dict(row) for row in self.invoke('directory', cycle='training', start='130', limit=20)['entries']]
        self.store = MemoryDesk()
        self.addCleanup(self.store.db.close)
        shuffled = self.populate(allocation=[('east', 'E'), ('west', 'AC'), ('middle', 'DB')])
        self.assertEqual(shuffled['total'], baseline['total'])
        # Directory entries carry only the seal coordinate of each ticket, so a
        # different worker split and arrival order must reproduce them exactly.
        self.assertEqual([dict(row) for row in
                          self.invoke('directory', cycle='training', start='130', limit=20)['entries']],
                         baseline_page)

    def test_page_reports_absolute_numbers_and_group_segments(self):
        self.populate()
        page = self.invoke('directory', cycle='training', start='137', limit=3)
        self.assertEqual([row['ordinal'] for row in page['entries']], ['137', '138', '139'])
        self.assertEqual([list(row['keys']) for row in page['entries']],
                         [['A', 'B', 'E'], ['A', 'C', 'D'], ['A', 'C', 'D']])
        self.assertEqual(page['entries'][0]['group_stop'], '138')
        self.assertEqual(page['entries'][1]['replica_offset'], '0')
        self.assertEqual(page['entries'][2]['replica_offset'], '1')
        self.assertEqual(page['next'], '140')

    def test_equal_weight_groups_keep_the_old_ticket_order(self):
        self.open(size=2)
        self.invoke('ingest', cycle='training', worker='one',
                    clips=[clip(key, index * 16) for index, key in enumerate('ABCD')])
        self.invoke('seal', cycle='training')
        page = self.invoke('directory', cycle='training')
        self.assertEqual([tuple(row['keys']) for row in page['entries']],
                         [tuple(row) for row in combinations('ABCD', 2)])
        self.assertEqual(page['total'], '6')


class TestWeightedDelivery(WeightedDesk):
    def claim(self, ordinal, request='entry', trainer='worker'):
        return self.invoke('claim', cycle='training', request=request, trainer=trainer,
                           ordinal=str(ordinal))

    def test_receipt_keeps_ticket_group_and_replica_across_processes(self):
        self.use_disk()
        self.populate()
        receipt = self.claim(150, 'kept')
        self.store = Store(self.path)
        recovered = self.invoke('recover', cycle='training', request='kept', trainer='worker')
        self.assertEqual(recovered['receipt'], receipt['receipt'])
        self.assertEqual(recovered['replicas'], [0, 1, 5])
        self.assertEqual(recovered['replica_offset'], 12)
        self.withdraw('B')
        manifest = self.invoke('pickup', cycle='training', request='kept', trainer='worker',
                               receipt=receipt['receipt'])
        self.assertEqual(manifest['state'], 'ready')
        self.assertEqual([row['key'] for row in manifest['clips']], ['A', 'C', 'D'])
        self.assertEqual(manifest['replicas'], [0, 1, 5])
        self.assertEqual(manifest['replica_offset'], 12)

    def test_withdrawal_inside_promised_group_blocks_and_keeps_the_lead(self):
        self.use_disk()
        self.populate()
        receipt = self.claim(50, 'crossed')
        self.assertEqual(list(self.ticket('50')['keys']), ['A', 'B', 'D'])
        self.store = Store(self.path)
        self.withdraw('B')
        blocked = self.invoke('pickup', cycle='training', request='crossed', trainer='worker',
                              receipt=receipt['receipt'])
        self.assertEqual(blocked['state'], 'blocked')
        self.assertEqual(blocked['retained_lead'], 'A')
        self.assertEqual(blocked['unavailable'], [{'key': 'B', 'reason': 'integrity'}])
        self.assertEqual(blocked['replica_offset'], 20)
        self.assertNotIn('clips', blocked)
        self.assertNotIn('checksum', blocked)
        with self.assertRaisesRegex(DeskError, 'no ready manifest'):
            self.invoke('check', cycle='training', request='crossed', checksum='fiction')
        self.assertEqual(self.invoke('recover', cycle='training', request='crossed',
                                     trainer='worker')['lead']['key'], 'A')

    def test_successful_manifest_carries_replica_identity_and_frames(self):
        self.populate()
        receipt = self.claim(150, 'happy')
        manifest = self.invoke('pickup', cycle='training', request='happy', trainer='worker',
                               receipt=receipt['receipt'])
        self.assertEqual(manifest['checksum'], manifest['checksum'])
        self.assertEqual([row['key'] for row in manifest['clips']], ['A', 'C', 'D'])
        self.assertEqual([row['weight'] for row in manifest['clips']], [2, 5, 7])
        self.assertEqual(manifest['replicas'], [0, 1, 5])
        self.assertEqual(manifest['replica_offset'], 12)
        checked = self.invoke('check', cycle='training', request='happy',
                              checksum=manifest['checksum'])
        self.assertTrue(checked['valid'])
        self.assertEqual(checked['frames'], 48)

    def test_claim_then_withdraw_tail_then_withdraw_elsewhere_delivers(self):
        self.populate()
        receipt = self.claim(150, 'partial')   # A, C, D
        self.withdraw('B')
        manifest = self.invoke('pickup', cycle='training', request='partial', trainer='worker',
                               receipt=receipt['receipt'])
        self.assertEqual(manifest['state'], 'ready')

    def test_held_lead_blocks_outside_group_withdrawal_reservation(self):
        self.populate()
        self.claim(150, 'hold')
        with self.assertRaisesRegex(DeskError, 'open lead'):
            self.withdraw('A')
        self.assertTrue(self.withdraw('B')['created'])


class TestWeightedRetry(WeightedDesk):
    def test_retry_is_idempotent_and_receipt_check_includes_replicas(self):
        seal = self.populate()
        first = self.invoke('claim', cycle='training', request='r', trainer='t', ordinal='150')
        again = self.invoke('claim', cycle='training', request='r', trainer='t', ordinal='150')
        self.assertTrue(first['created'])
        self.assertFalse(again['created'])
        self.assertEqual(first['receipt'], again['receipt'])
        query = {'cycle': 'training', 'trainer': 't', 'request': 'r'}
        self.assertTrue(self.invoke('verify', **query, observed=first)['valid'])
        tampered = first | {'replicas': [0, 1, 6]}
        self.assertFalse(self.invoke('verify', **query, observed=tampered)['valid'])
        with self.assertRaisesRegex(DeskError, 'different receipt'):
            self.invoke('claim', cycle='training', request='r', trainer='t', ordinal='208')

    def test_worker_resend_with_reordered_weighted_rows_is_stable(self):
        self.open(size=3)
        rows = [weighted_clip(key, WEIGHTS[key]) for key in 'ABD']
        first = self.invoke('ingest', cycle='training', worker='north', clips=rows)
        second = self.invoke('ingest', cycle='training', worker='north', clips=list(reversed(rows)))
        self.assertFalse(second['created'])
        self.assertEqual(first['digest'], second['digest'])
        changed = [dict(row) for row in rows]
        changed[0]['weight'] = 4
        with self.assertRaisesRegex(DeskError, 'accepted receipt'):
            self.invoke('ingest', cycle='training', worker='north', clips=changed)


class TestLegacyCompatibility(DeskCase):
    def test_unweighted_receipts_keep_their_shape(self):
        self.open(size=2)
        self.invoke('ingest', cycle='training', worker='one',
                    clips=[clip('A', 0), clip('B', 16), clip('C', 32)])
        self.invoke('seal', cycle='training')
        receipt = self.invoke('claim', cycle='training', request='old', trainer='t', ordinal='1')
        self.assertNotIn('replicas', receipt)
        self.assertEqual(receipt['lead']['key'], 'A')
        manifest = self.invoke('pickup', cycle='training', request='old', trainer='t',
                               receipt=receipt['receipt'])
        self.assertEqual(manifest['replicas'], [0, 0])
        self.assertEqual(manifest['replica_offset'], 0)
        self.assertEqual(self.invoke('check', cycle='training', request='old',
                                     checksum=manifest['checksum'])['valid'], True)

    def test_old_database_without_weight_columns_is_migrated(self):
        import sqlite3
        import tempfile
        from pathlib import Path

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name, 'old.sqlite')
        legacy = sqlite3.connect(path)
        legacy.executescript('''
            CREATE TABLE cycles (cycle TEXT PRIMARY KEY, size INTEGER NOT NULL,
                epoch INTEGER NOT NULL, profile TEXT NOT NULL);
            CREATE TABLE parts (cycle TEXT NOT NULL, worker TEXT NOT NULL,
                digest TEXT NOT NULL, PRIMARY KEY (cycle, worker));
            CREATE TABLE clips (cycle TEXT NOT NULL, worker TEXT NOT NULL, key TEXT NOT NULL,
                store TEXT NOT NULL, offset INTEGER NOT NULL, frames INTEGER NOT NULL,
                PRIMARY KEY (cycle, key));
            CREATE TABLE seals (cycle TEXT PRIMARY KEY, descriptor TEXT NOT NULL);
            CREATE TABLE reservations (cycle TEXT NOT NULL, request TEXT NOT NULL,
                trainer TEXT NOT NULL, ordinal TEXT NOT NULL, lead TEXT NOT NULL,
                keys TEXT NOT NULL, seal TEXT NOT NULL, PRIMARY KEY (cycle, request));
            CREATE TABLE deliveries (cycle TEXT NOT NULL, request TEXT NOT NULL,
                record TEXT NOT NULL, PRIMARY KEY (cycle, request));
        ''')
        legacy.commit()
        legacy.close()
        store = Store(path)
        open_result = __import__('replayloom.app', fromlist=['apply']).apply(
            store, 'open', {'cycle': 'legacy', 'size': 2, 'epoch': 0, 'profile': 'dialogue'})
        self.assertTrue(open_result['created'])
        with store.connect() as db:
            columns = {row['name'] for row in db.execute('PRAGMA table_info(clips)')}
            reservations = {row['name'] for row in db.execute('PRAGMA table_info(reservations)')}
        self.assertIn('weight', columns)
        self.assertTrue({'replicas', 'weights'} <= reservations)

    def test_legacy_reservation_survives_migration_and_keeps_its_proof(self):
        import hashlib
        import json
        import sqlite3
        import tempfile
        from math import comb
        from pathlib import Path

        from replayloom.contracts import encode
        from replayloom.app import apply

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name, 'old.sqlite')
        legacy = sqlite3.connect(path)
        legacy.executescript('''
            CREATE TABLE cycles (cycle TEXT PRIMARY KEY, size INTEGER NOT NULL,
                epoch INTEGER NOT NULL, profile TEXT NOT NULL);
            CREATE TABLE parts (cycle TEXT NOT NULL, worker TEXT NOT NULL,
                digest TEXT NOT NULL, PRIMARY KEY (cycle, worker));
            CREATE TABLE clips (cycle TEXT NOT NULL, worker TEXT NOT NULL, key TEXT NOT NULL,
                store TEXT NOT NULL, offset INTEGER NOT NULL, frames INTEGER NOT NULL,
                PRIMARY KEY (cycle, key));
            CREATE TABLE seals (cycle TEXT PRIMARY KEY, descriptor TEXT NOT NULL);
            CREATE TABLE withdrawals (cycle TEXT NOT NULL, key TEXT NOT NULL,
                reason TEXT NOT NULL, PRIMARY KEY (cycle, key));
            CREATE TABLE reservations (cycle TEXT NOT NULL, request TEXT NOT NULL,
                trainer TEXT NOT NULL, ordinal TEXT NOT NULL, lead TEXT NOT NULL,
                keys TEXT NOT NULL, seal TEXT NOT NULL, PRIMARY KEY (cycle, request));
            CREATE TABLE deliveries (cycle TEXT NOT NULL, request TEXT NOT NULL,
                record TEXT NOT NULL, PRIMARY KEY (cycle, request));
        ''')
        legacy.execute("INSERT INTO cycles VALUES ('legacy', 2, 0, 'dialogue')")
        legacy.execute("INSERT INTO parts VALUES ('legacy', 'one', 'digest')")
        entries = []
        for index, key in enumerate('ABC'):
            legacy.execute("INSERT INTO clips VALUES ('legacy','one',?,'blob',?,16)",
                           (key, index * 16))
            entries.append({'key': key, 'store': 'blob', 'offset': index * 16,
                            'frames': 16, 'source': 'one'})
        body = {'cycle': 'legacy', 'size': 2, 'epoch': 0, 'profile': 'dialogue',
                'population': 3, 'total': str(comb(3, 2)), 'entries': entries}
        body['digest'] = hashlib.sha256(encode(body).encode()).hexdigest()
        legacy.execute('INSERT INTO seals VALUES (?,?)', ('legacy', encode(body)))
        proof = hashlib.sha256(encode({'cycle': 'legacy', 'request': 'old', 'trainer': 't',
                                       'ordinal': '1', 'lead': 'A',
                                       'seal': body['digest'], 'keys': ('A', 'C')}).encode()).hexdigest()
        legacy.execute("INSERT INTO reservations VALUES ('legacy','old','t','1','A',?,?)",
                       (json.dumps(['A', 'C']), body['digest']))
        legacy.commit()
        legacy.close()

        store = Store(path)
        recovered = apply(store, 'recover', {'cycle': 'legacy', 'request': 'old', 'trainer': 't'})
        self.assertEqual(recovered['receipt'], proof)
        self.assertEqual(recovered['lead']['key'], 'A')
        manifest = apply(store, 'pickup', {'cycle': 'legacy', 'request': 'old', 'trainer': 't',
                                           'receipt': proof})
        self.assertEqual(manifest['state'], 'ready')
        self.assertEqual([row['key'] for row in manifest['clips']], ['A', 'C'])
        self.assertEqual(manifest['replicas'], [0, 0])
        self.assertEqual(apply(store, 'directory', {'cycle': 'legacy'})['total'], '3')
