from replayloom.contracts import DeskError
from support import DeskCase, clip


class TestCatalog(DeskCase):
    def test_cycle_reopen_same_configuration(self):
        opened = self.open()
        repeated = self.open()
        self.assertTrue(opened['created'])
        self.assertFalse(repeated['created'])
        self.assertEqual(opened['configuration'], repeated['configuration'])
        self.assertEqual(repeated['frame_policy']['alignment'], 8)

    def test_size_cannot_change_after_collection(self):
        self.open()
        self.ingest()
        with self.assertRaisesRegex(DeskError, 'immutable'):
            self.open(size=3)
        current = self.invoke('describe', cycle='training')
        self.assertEqual(current['configuration']['size'], 2)
        self.assertEqual(current['candidates'], 4)

    def test_catalog_filter_and_epoch_order(self):
        self.open(cycle='ambient', profile='ambient', epoch=8)
        self.open(cycle='newer', epoch=11)
        self.open(cycle='older', epoch=3)
        table = self.invoke('browse', profile='dialogue', earliest=3, limit=1)
        self.assertEqual(table['total'], 2)
        self.assertEqual([row['cycle'] for row in table['entries']], ['newer'])
        self.assertEqual(table['profiles'][0]['first_epoch'], 3)
        self.assertEqual(table['profiles'][0]['collecting'], 2)

    def test_reject_unknown_profile_without_cycle(self):
        with self.assertRaisesRegex(DeskError, 'unknown training profile'):
            self.open(profile='wrong')
        result = self.invoke('browse')
        self.assertFalse(result['entries'])
        self.assertEqual(result['total'], 0)

    def test_preseal_shortfall_and_progress(self):
        self.open(size=3)
        self.ingest(items=[clip('A', 0, 16), clip('B', 16, 32)])
        current = self.invoke('describe', cycle='training')
        self.assertEqual(current['missing_for_seal'], 1)
        self.assertEqual(current['frames'], 48)
        self.assertEqual(current['progress']['largest_clip'], 32)
        with self.assertRaisesRegex(DeskError, 'not enough candidates'):
            self.invoke('seal', cycle='training')
        self.assertIsNone(self.invoke('describe', cycle='training')['seal'])

    def test_describe_reads_immutable_seal(self):
        sealed = self.sealed()
        self.withdraw('B')
        current = self.invoke('describe', cycle='training')
        self.assertEqual(current['state'], 'sealed')
        self.assertEqual(current['seal']['digest'], sealed['digest'])
        self.assertEqual(current['sources'][0]['clips'], 4)
        self.assertEqual(current['missing_for_seal'], 0)

    def test_large_epoch_and_limit_values_are_validated(self):
        self.open(epoch=999_999)
        with self.assertRaisesRegex(DeskError, 'earliest'):
            self.invoke('browse', earliest=1_000_000)
        with self.assertRaisesRegex(DeskError, 'limit'):
            self.invoke('browse', limit=0)
        report = self.invoke('browse', earliest=999_999)
        self.assertEqual(report['profiles'][0]['last_epoch'], 999_999)
        self.assertEqual(report['entries'][0]['cycle'], 'training')
