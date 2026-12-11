"""SQLite boundary with one transaction per public command."""

import json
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
    weight INTEGER NOT NULL DEFAULT 1 CHECK (weight >= 1 AND weight <= 1000000000000),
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
    replicas TEXT NOT NULL DEFAULT '[]',
    weights TEXT,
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


def migrate(db):
    """Bring a database created by an older build up to the current schema."""
    columns = {row['name'] for row in db.execute('PRAGMA table_info(clips)')}
    if 'weight' not in columns:
        db.execute('ALTER TABLE clips ADD COLUMN weight INTEGER NOT NULL DEFAULT 1')
    columns = {row['name'] for row in db.execute('PRAGMA table_info(reservations)')}
    if 'replicas' not in columns:
        db.execute("ALTER TABLE reservations ADD COLUMN replicas TEXT NOT NULL DEFAULT '[]'")
        db.execute("UPDATE reservations SET replicas='[]'")
    if 'weights' not in columns:
        db.execute('ALTER TABLE reservations ADD COLUMN weights TEXT')
    # Older rows predate weights; backfill them from the sealed clip table.
    for row in db.execute('SELECT cycle, request, keys, replicas, weights FROM reservations'):
        keys = json.loads(row['keys'])
        if row['weights'] is None:
            weights = []
            for key in keys:
                clip = db.execute('SELECT weight FROM clips WHERE cycle=? AND key=?',
                                  (row['cycle'], key)).fetchone()
                weights.append(1 if clip is None else clip['weight'])
            db.execute('UPDATE reservations SET weights=? WHERE cycle=? AND request=?',
                       (json.dumps(weights), row['cycle'], row['request']))
        replicas = json.loads(row['replicas'])
        if len(replicas) != len(keys):
            # Legacy reservations predate replica vectors and always held the
            # first copy of an equal-weight group.
            db.execute('UPDATE reservations SET replicas=? WHERE cycle=? AND request=?',
                       (json.dumps([0] * len(keys)), row['cycle'], row['request']))


class Store:
    def __init__(self, path):
        self.path = Path(path)
        with self.connect() as db:
            db.executescript(SCHEMA)
            migrate(db)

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
