"""Deliver a trainer-ready list of binary ranges or a scoped stop record."""

from ..admissions.api import owning
from ..catalog.api import require_sealed
from ..contracts import number, require, shape, token
from ..custody.api import withdrawals
from ..tickets.api import select_entries
from .api import find, publish, recent, verified_ready
from .models import Pickup, blocked, check_source_plan, ready, storage_reads, summary, window_readout


def pickup(db, packet):
    request = Pickup.parse(packet)
    reservation = owning(db, request.cycle, request.request, request.trainer)
    require(reservation.proof() == request.receipt, 'lead receipt mismatch', 409)
    existing = find(db, request.cycle, request.request)
    if existing is not None:
        return existing
    _, seal = require_sealed(db, request.cycle)
    require(seal['digest'] == reservation.seal, 'lead receipt seal mismatch', 409)
    unavailable = withdrawals(db, request.cycle)
    lost = [{'key': key, 'reason': unavailable[key]} for key in reservation.keys if key in unavailable]
    result = blocked(reservation, lost) if lost else ready(reservation, select_entries(seal, reservation.keys))
    publish(db, result)
    return result


def check_manifest(db, packet):
    shape(packet, ('cycle', 'request', 'checksum'))
    cycle, request, checksum = (token(packet[key], key) for key in ('cycle', 'request', 'checksum'))
    manifest = verified_ready(db, cycle, request, checksum)
    require(check_source_plan(manifest['clips'], manifest['source_reads']), 'invalid source read plan', 409)
    spans = [(clip['batch_start'], clip['batch_stop']) for clip in manifest['clips']]
    return {'cycle': cycle, 'request': request, 'checksum': checksum, 'valid': True,
            'spans': spans, 'stores': summary(manifest['clips']), 'frames': manifest['frames']}


def delivery_log(db, packet):
    shape(packet, ('cycle',), ('trainer', 'state', 'limit'))
    cycle = token(packet['cycle'], 'cycle')
    require_sealed(db, cycle)
    trainer = token(packet['trainer'], 'trainer') if 'trainer' in packet else None
    state = packet.get('state')
    require(state in (None, 'ready', 'blocked'), 'invalid delivery state filter')
    limit = number(packet.get('limit', 20), 'limit', 1, 100)
    records = recent(db, cycle, trainer, state, limit)
    return {'cycle': cycle, 'records': records, 'count': len(records)}


def read_window(db, packet):
    shape(packet, ('cycle', 'request', 'checksum', 'start', 'stop'))
    cycle, request, checksum = (token(packet[key], key) for key in ('cycle', 'request', 'checksum'))
    manifest = verified_ready(db, cycle, request, checksum)
    start = number(packet['start'], 'start', 0, manifest['frames'])
    stop = number(packet['stop'], 'stop', start, manifest['frames'])
    rows = window_readout(manifest['clips'], start, stop)
    return {'cycle': cycle, 'request': request, 'start': start, 'stop': stop, 'slices': rows, 'coverage': sum(row['frames'] for row in rows),
            'source_reads': storage_reads(rows)}
