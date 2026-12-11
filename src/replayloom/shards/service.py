"""Worker merge checks and inventory receipts."""

from ..catalog.api import find, require_open
from ..catalog.models import policy
from ..contracts import require, shape, token
from .models import Part, group_part_totals, inspect_locations, summarize_extents
from .api import clips_for, partitions, persist, store_owners, worker_digest, worker_summary


MAX_CANDIDATES = 48


def ingest(db, packet):
    part = Part.parse(packet)
    config = find(db, part.cycle)
    digest = part.digest()
    existing = worker_digest(db, part.cycle, part.worker)
    if existing is not None:
        require(digest == existing, 'worker part changes an accepted receipt', 409)
        return _receipt(part, digest, False)
    require_open(db, part.cycle)
    current = clips_for(db, part.cycle)
    require(len(current) + len(part.clips) <= MAX_CANDIDATES, 'cycle candidate limit exceeded')
    frame_policy = policy(config.profile)
    for clip in part.clips:
        frame_policy.inspect(clip)
    coverage = inspect_locations(current, part.clips)
    persist(db, part, digest)
    return _receipt(part, digest, True) | {'affected_stores': [row for row in coverage
                                                           if row['store'] in {c.store for c in part.clips}]}


def _receipt(part, digest, created):
    return {'cycle': part.cycle, 'worker': part.worker, 'digest': digest,
            'created': created, 'items': len(part.clips),
            'frames': sum(clip.frames for clip in part.clips)}


def inspect(db, packet):
    shape(packet, ('cycle',), ('worker', 'store'))
    cycle = token(packet['cycle'], 'cycle')
    find(db, cycle)
    worker = packet.get('worker')
    if worker is not None:
        token(worker, 'worker')
        require(worker_digest(db, cycle, worker) is not None, 'worker does not exist', 404)
    clips = clips_for(db, cycle, worker)
    store = packet.get('store')
    if store is not None:
        token(store, 'store')
        clips = [clip for clip in clips if clip.store == store]
    return {
        'cycle': cycle,
        'clips': [clip.wire() for clip in clips],
        'parts': partitions(db, cycle),
        'stores': summarize_extents(clips),
        'filtered_coverage': group_part_totals(clips),
        'store_owners': None if store is None else store_owners(db, cycle, store),
        'worker_summary': None if worker is None else worker_summary(db, cycle, worker),
    }
