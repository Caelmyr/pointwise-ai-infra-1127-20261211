"""Administrative withdrawal and availability report."""

from ..catalog.api import require_sealed
from ..contracts import require, shape, token
from .models import Withdrawal, annotate, available_segments, check_window, exposure_totals, range_exposure, reason_rollup, source_rollup, withdrawal_impact
from .api import commitments, record, snapshot_counts, withdrawals


def withdraw(db, packet):
    request = Withdrawal.parse(packet)
    _, seal = require_sealed(db, request.cycle)
    require(any(entry['key'] == request.key for entry in seal['entries']),
            'unknown clip in sealed cycle', 404)
    reserved, settled = commitments(db, request.cycle, request.key)
    require(not reserved, 'a trainer holds an open lead receipt for this clip', 409)
    created = record(db, request)
    return request.wire() | {'created': created, 'sealed_population': seal['population'],
                             'settled_requests': settled, 'counts': snapshot_counts(db, request.cycle),
                             'impact': withdrawal_impact(seal, withdrawals(db, request.cycle))}


def availability(db, packet):
    shape(packet, ('cycle',), ('store', 'only_available', 'window'))
    key = token(packet['cycle'], 'cycle')
    _, seal = require_sealed(db, key)
    only_available = packet.get('only_available', False)
    require(type(only_available) is bool, 'only_available must be a boolean')
    store = packet.get('store')
    if store is not None:
        token(store, 'store')
    annotated = annotate(seal['entries'], withdrawals(db, key))
    matching = [item for item in annotated if store is None or item['store'] == store]
    selectable = [item for item in matching if item['available'] or not only_available]
    window = packet.get('window')
    require(window is None or store is not None, 'window needs a store')
    bounds = None if window is None else check_window(window)
    exposure = [] if bounds is None else range_exposure(matching, *bounds)
    return {
        'cycle': key,
        'seal': seal['digest'],
        'entries': selectable,
        'stores': source_rollup(matching),
        'sealed_population': seal['population'],
        'reasons': reason_rollup(matching),
        'window_exposure': exposure,
        'window_totals': exposure_totals(exposure, bounds),
        'segments': available_segments(matching),
        'counts': snapshot_counts(db, key),
    }
