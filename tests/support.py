import sqlite3
import tempfile
from contextlib import contextmanager
import unittest
from pathlib import Path

from replayloom.app import apply
from replayloom.db import SCHEMA, Store


def clip(key, offset, frames=16, store='blob'):
    return {'key': key, 'offset': offset, 'frames': frames, 'store': store}


class MemoryDesk:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript(SCHEMA)

    @contextmanager
    def connect(self, write=False):
        self.db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        with self.db:
            yield self.db


class DeskCase(unittest.TestCase):
    def setUp(self):
        self.store = MemoryDesk()
        self.addCleanup(self.store.db.close)

    def use_disk(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, 'desk.sqlite')
        self.store = Store(self.path)

    def invoke(self, method, **packet):
        return apply(self.store, method, packet)

    def open(self, size=2, profile='dialogue', epoch=2, cycle='training'):
        return self.invoke('open', cycle=cycle, size=size, profile=profile, epoch=epoch)

    def ingest(self, worker='right', items=None, cycle='training'):
        if items is None:
            items = [clip('B', 16), clip('A', 0), clip('C', 32), clip('D', 48)]
        return self.invoke('ingest', cycle=cycle, worker=worker, clips=items)

    def sealed(self, size=2):
        self.open(size=size)
        self.ingest()
        return self.invoke('seal', cycle='training')

    def claim(self, ordinal=0, request='entry', trainer='worker'):
        return self.invoke('claim', cycle='training', request=request, ordinal=ordinal, trainer=trainer)

    def pickup(self, receipt):
        request = {key: receipt[key] for key in ('cycle', 'trainer', 'request', 'receipt')}
        return self.invoke('pickup', **request)

    def withdraw(self, key, reason='integrity'):
        return self.invoke('withdraw', cycle='training', key=key, reason=reason)
