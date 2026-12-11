"""Cycle lookups and immutable configuration storage."""

import json

from ..contracts import require
from .models import Cycle, policy


def find(db, key):
    row = db.execute('SELECT * FROM cycles WHERE cycle=?', (key,)).fetchone()
    require(row is not None, 'cycle does not exist', 404)
    return Cycle(**dict(row))


def get_seal(db, key):
    row = db.execute('SELECT descriptor FROM seals WHERE cycle=?', (key,)).fetchone()
    return None if row is None else json.loads(row['descriptor'])


def stage(db, request):
    policy(request.profile)
    current = db.execute('SELECT * FROM cycles WHERE cycle=?', (request.cycle,)).fetchone()
    if current is not None:
        require(dict(current) == request.wire(), 'cycle configuration is immutable', 409)
        return False
    db.execute(
        'INSERT INTO cycles (cycle,size,epoch,profile) VALUES (:cycle,:size,:epoch,:profile)',
        request.wire(),
    )
    return True


def list_cycles(db, profile=None, earliest=0):
    rows = db.execute('''
        SELECT c.*, s.cycle IS NOT NULL AS sealed FROM cycles c
        LEFT JOIN seals s ON s.cycle=c.cycle
        WHERE c.epoch >= ? AND (? IS NULL OR c.profile = ?)
        ORDER BY c.epoch DESC, c.cycle
    ''', (earliest, profile, profile))
    return [dict(row) for row in rows]


def require_open(db, key):
    cycle = find(db, key)
    require(get_seal(db, key) is None, 'cycle is already sealed', 409)
    return cycle


def require_sealed(db, key):
    cycle = find(db, key)
    seal = get_seal(db, key)
    require(seal is not None, 'seal the cycle first', 409)
    return cycle, seal


def summarize_cycles(db, profile, earliest):
    report = db.execute('''
        SELECT c.profile, count(*) AS cycles, min(c.epoch) AS first_epoch,
        max(c.epoch) AS last_epoch, count(s.cycle) AS sealed
        FROM cycles c LEFT JOIN seals s ON c.cycle=s.cycle
        WHERE c.epoch >= :earliest AND (:profile IS NULL OR c.profile = :profile)
        GROUP BY c.profile ORDER BY c.profile
    ''', {'profile': profile, 'earliest': earliest})
    result = []
    for row in report:
        data = dict(row)
        data['collecting'] = data['cycles'] - data['sealed']
        result.append(data)
    return result


def cycle_progress(db, key):
    row = db.execute('''
        SELECT count(key) AS count, coalesce(max(frames),0) AS largest,
        coalesce(min(frames),0) AS smallest, count(DISTINCT store) AS stores
        FROM clips WHERE cycle=?
    ''', (key,)).fetchone()
    capacity = 48
    return {
        'slots_remaining': capacity - row['count'],
        'largest_clip': row['largest'],
        'smallest_clip': row['smallest'],
        'stores': row['stores'],
    }
