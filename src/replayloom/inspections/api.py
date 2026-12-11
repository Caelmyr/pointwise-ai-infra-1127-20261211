"""Read protection evidence from the seal and the trainer ledger."""

import json


def evidence(db, cycle, request=None):
    query = '''
        SELECT r.cycle,r.request,r.trainer,r.ordinal,r.lead,r.seal,r.keys,r.replicas,d.record
        FROM reservations r LEFT JOIN deliveries d USING(cycle,request)
        WHERE r.cycle=? AND (? IS NULL OR r.request=?) ORDER BY r.request
    '''
    for row in db.execute(query, (cycle, request, request)):
        item = dict(row)
        record = item.pop('record')
        item['keys'] = json.loads(item['keys'])
        item['replicas'] = json.loads(item['replicas'] or '[]')
        yield item, None if record is None else json.loads(record)


def frame_account(db, cycle):
    rows = db.execute('''
        SELECT c.worker, sum(c.frames) AS sealed_frames,
        sum(CASE WHEN w.key IS NOT NULL THEN c.frames ELSE 0 END) AS withdrawn_frames
        FROM clips c LEFT JOIN withdrawals w USING(cycle,key)
        WHERE c.cycle=? GROUP BY c.worker ORDER BY c.worker
    ''', (cycle,))
    result = []
    for row in rows:
        item = dict(row)
        item['available_frames'] = item['sealed_frames'] - item['withdrawn_frames']
        result.append(item)
    return result


def ticket_claims(db, cycle, ordinal):
    rows = db.execute('''
        SELECT r.request,r.trainer,r.lead,d.record FROM reservations r
        LEFT JOIN deliveries d USING(cycle,request)
        WHERE r.cycle=? AND r.ordinal=? ORDER BY r.request
    ''', (cycle, ordinal))
    result = []
    for row in rows:
        item = dict(row)
        record = item.pop('record')
        item['state'] = 'holding' if record is None else json.loads(record)['state']
        result.append(item)
    return result


def source_usage(db, cycle):
    usage = {}
    for _, record in evidence(db, cycle):
        if record is None or record['state'] != 'ready':
            continue
        for clip in record['clips']:
            label = clip['source']
            entry = usage.setdefault(label, {'worker': label, 'consumed_frames': 0, 'uses': 0})
            entry['consumed_frames'] += clip['frames']
            entry['uses'] += 1
    return [usage[key] for key in sorted(usage)]
