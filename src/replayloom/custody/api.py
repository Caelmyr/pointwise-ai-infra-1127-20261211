"""Monotonic availability ledger scoped to a sealed cycle."""

import json

from ..contracts import require


def withdrawals(db, cycle):
    rows = db.execute('SELECT key,reason FROM withdrawals WHERE cycle=? ORDER BY key', (cycle,))
    return {row['key']: row['reason'] for row in rows}


def record(db, request):
    existing = db.execute('SELECT reason FROM withdrawals WHERE cycle=? AND key=?',
                          (request.cycle, request.key)).fetchone()
    if existing is not None:
        require(existing['reason'] == request.reason, 'withdrawal reason conflicts with ledger', 409)
        return False
    db.execute('INSERT INTO withdrawals VALUES (:cycle,:key,:reason)', request.wire())
    return True


def commitments(db, cycle, key):
    reserved = []
    settled = []
    rows = db.execute('''
        SELECT r.request,r.lead,r.keys,d.record FROM reservations r
        LEFT JOIN deliveries d USING(cycle,request)
        WHERE r.cycle=? ORDER BY r.request
    ''', (cycle,))
    for row in rows:
        if key not in json.loads(row['keys']):
            continue
        if row['record'] is not None:
            record_data = json.loads(row['record'])
            if record_data['state'] == 'ready':
                settled.append(row['request'])
        elif key == row['lead']:
            reserved.append(row['request'])
    return reserved, settled


def snapshot_counts(db, cycle):
    row = db.execute('''
        SELECT count(c.key) AS sealed, count(w.key) AS withdrawn
        FROM clips c LEFT JOIN withdrawals w USING(cycle,key)
        WHERE c.cycle=?
    ''', (cycle,)).fetchone()
    return {'sealed': row['sealed'], 'withdrawn': row['withdrawn'],
            'available': row['sealed'] - row['withdrawn']}
