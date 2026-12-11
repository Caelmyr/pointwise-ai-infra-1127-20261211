"""Desk view of a cycle before and after population seal."""

from ..contracts import number, shape, token
from .models import Cycle, CycleInventory, policy, profile_index
from .api import cycle_progress, find, get_seal, list_cycles, stage, summarize_cycles


def open_cycle(db, packet):
    request = Cycle.parse(packet)
    created = stage(db, request)
    return {'configuration': request.wire(), 'created': created,
            'frame_policy': policy(request.profile).wire()}


def describe(db, packet):
    shape(packet, ('cycle',))
    key = token(packet['cycle'], 'cycle')
    cycle = find(db, key)
    frame_policy = policy(cycle.profile)
    seal = get_seal(db, key)
    sources = db.execute('''
        SELECT p.worker, count(c.key) AS clips, coalesce(sum(c.frames),0) AS frames
        FROM parts p LEFT JOIN clips c ON p.cycle=c.cycle AND p.worker=c.worker
        WHERE p.cycle=? GROUP BY p.worker ORDER BY p.worker
    ''', (key,))
    inventory = CycleInventory(tuple(dict(row) for row in sources), cycle.size)
    return {
        'configuration': cycle.wire(),
        'frame_policy': frame_policy.wire(),
        'state': 'collecting' if seal is None else 'sealed',
        'seal': seal,
        **inventory.wire(),
        'progress': cycle_progress(db, key),
    }


def browse(db, packet):
    shape(packet, (), ('profile', 'earliest', 'limit'))
    profile = packet.get('profile')
    if profile is not None:
        policy(token(profile, 'profile'))
    earliest = number(packet.get('earliest', 0), 'earliest', 0, 999_999)
    limit = number(packet.get('limit', 25), 'limit', 1, 100)
    entries = list_cycles(db, profile, earliest)
    return {
        'entries': entries[:limit],
        'total': len(entries),
        'limit': limit,
        'profiles': summarize_cycles(db, profile, earliest),
        'frame_policies': profile_index(),
    }
