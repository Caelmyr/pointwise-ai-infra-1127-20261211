"""Delivery records are taken once and survive retries."""

import json

from ..contracts import encode, require
from .models import manifest_checksum, validate_layout


def find(db, cycle, request):
    row = db.execute('SELECT record FROM deliveries WHERE cycle=? AND request=?',
                     (cycle, request)).fetchone()
    return None if row is None else json.loads(row['record'])


def publish(db, packet):
    db.execute('INSERT INTO deliveries VALUES (?,?,?)',
               (packet['cycle'], packet['request'], encode(packet)))


def verified_ready(db, cycle, request, checksum):
    existing = find(db, cycle, request)
    require(existing is not None and existing['state'] == 'ready', 'no ready manifest', 404)
    require(existing['checksum'] == checksum == manifest_checksum(existing), 'manifest checksum mismatch', 409)
    require(validate_layout(existing['clips'], existing['frames']), 'manifest frame bounds mismatch', 409)
    return existing


def recent(db, cycle, trainer, state, limit):
    rows = db.execute('''
        SELECT d.record FROM deliveries d JOIN reservations r USING(cycle,request)
        WHERE r.cycle=? AND (? IS NULL OR r.trainer=?) ORDER BY d.rowid DESC
    ''', (cycle, trainer, trainer))
    reports = []
    for row in rows:
        record = json.loads(row['record'])
        if state is None or record['state'] == state:
            reports.append(record)
        if len(reports) == limit:
            break
    return reports
