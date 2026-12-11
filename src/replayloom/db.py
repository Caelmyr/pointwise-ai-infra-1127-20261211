"""SQLite boundary with one transaction per public command."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS cycles (
    cycle TEXT PRIMARY KEY,
    size INTEGER NOT NULL CHECK (size > 0),
    epoch INTEGER NOT NULL CHECK (epoch >= 0),
    profile TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS parts (
    cycle TEXT NOT NULL REFERENCES cycles(cycle),
    worker TEXT NOT NULL,
    digest TEXT NOT NULL,
    PRIMARY KEY (cycle, worker)
);
CREATE TABLE IF NOT EXISTS clips (
    cycle TEXT NOT NULL,
    worker TEXT NOT NULL,
    key TEXT NOT NULL,
    store TEXT NOT NULL,
    offset INTEGER NOT NULL CHECK (offset >= 0),
    frames INTEGER NOT NULL CHECK (frames > 0),
    PRIMARY KEY (cycle, key),
    FOREIGN KEY (cycle, worker) REFERENCES parts(cycle, worker)
);
CREATE INDEX IF NOT EXISTS clips_by_worker ON clips (cycle, worker);
CREATE INDEX IF NOT EXISTS clips_by_store ON clips (cycle, store, offset);
CREATE TABLE IF NOT EXISTS seals (
    cycle TEXT PRIMARY KEY REFERENCES cycles(cycle),
    descriptor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS withdrawals (
    cycle TEXT NOT NULL REFERENCES seals(cycle),
    key TEXT NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY (cycle, key),
    FOREIGN KEY (cycle, key) REFERENCES clips(cycle, key)
);
CREATE TABLE IF NOT EXISTS reservations (
    cycle TEXT NOT NULL REFERENCES seals(cycle),
    request TEXT NOT NULL,
    trainer TEXT NOT NULL,
    ordinal TEXT NOT NULL,
    lead TEXT NOT NULL,
    keys TEXT NOT NULL,
    seal TEXT NOT NULL,
    PRIMARY KEY (cycle, request),
    FOREIGN KEY (cycle, lead) REFERENCES clips(cycle, key)
);
CREATE INDEX IF NOT EXISTS reservations_by_trainer ON reservations (cycle, trainer, request);
CREATE INDEX IF NOT EXISTS reservations_by_ordinal ON reservations (cycle, ordinal);
CREATE TABLE IF NOT EXISTS deliveries (
    cycle TEXT NOT NULL,
    request TEXT NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (cycle, request),
    FOREIGN KEY (cycle, request) REFERENCES reservations(cycle, request)
);
"""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        with self.connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
            if db.in_transaction:
                db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()
