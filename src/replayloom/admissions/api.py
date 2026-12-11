"""Persistence for lead assignment and subsequent reconnect."""

import json

from ..contracts import encode, require
from .models import Request, Reservation


def read(db, cycle, request):
    row = db.execute('SELECT * FROM reservations WHERE cycle=? AND request=?',
                     (cycle, request)).fetchone()
    if row is None:
        return None
    identity = Request(row['cycle'], row['request'], row['trainer'], int(row['ordinal']))
    keys = tuple(json.loads(row['keys']))
    weights = tuple(json.loads(row['weights'])) if row['weights'] is not None else _weights_from_seal(db, cycle, keys)
    replicas = tuple(json.loads(row['replicas'])) if row['replicas'] else (0,) * len(keys)
    return Reservation(identity, keys, replicas, weights, row['seal'])


def _weights_from_seal(db, cycle, keys):
    row = db.execute('SELECT descriptor FROM seals WHERE cycle=?', (cycle,)).fetchone()
    if row is None:
        return (1,) * len(keys)
    entries = {entry['key']: entry for entry in json.loads(row['descriptor'])['entries']}
    return tuple(entries.get(key, {}).get('weight', 1) for key in keys)


def save(db, reservation):
    identity = reservation.request.identity()
    db.execute('''
        INSERT INTO reservations (cycle,request,trainer,ordinal,lead,keys,replicas,weights,seal)
        VALUES (:cycle,:request,:trainer,:ordinal,:lead,:keys,:replicas,:weights,:seal)
    ''', identity | {'lead': reservation.lead, 'keys': encode(reservation.keys),
                     'replicas': encode(reservation.replicas),
                     'weights': encode(reservation.weights),
                     'seal': reservation.seal})


def for_trainer(db, cycle, trainer, after, limit):
    rows = db.execute('''
        SELECT r.request,r.ordinal,r.lead,d.record FROM reservations r
        LEFT JOIN deliveries d USING(cycle,request)
        WHERE r.cycle=? AND r.trainer=? AND r.request > ?
        ORDER BY r.request LIMIT ?
    ''', (cycle, trainer, after, limit))
    result = []
    for row in rows:
        delivery = row['record']
        result.append({'request': row['request'], 'ordinal': row['ordinal'], 'lead': row['lead'],
                       'state': 'holding' if delivery is None else json.loads(delivery)['state']})
    return result


def owning(db, cycle, request, trainer):
    existing = read(db, cycle, request)
    require(existing is not None, 'unknown request', 404)
    require(existing.request.trainer == trainer, 'request belongs to another trainer', 403)
    return existing


def waiting_for_leads(db, cycle, trainer):
    rows = db.execute('''
        SELECT r.lead,count(*) AS requests,min(r.request) AS first_request
        FROM reservations r LEFT JOIN deliveries d USING(cycle,request)
        WHERE r.cycle=? AND r.trainer=? AND d.record IS NULL
        GROUP BY r.lead ORDER BY r.lead
    ''', (cycle, trainer))
    return [dict(row) for row in rows]


def queue_range(db, cycle, trainer):
    row = db.execute('''
        SELECT min(request) AS first,max(request) AS last,count(*) AS total
        FROM reservations WHERE cycle=? AND trainer=?
    ''', (cycle, trainer)).fetchone()
    return dict(row)
