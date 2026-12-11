"""Seal material and a read-only page over the weighted ticket space.

The seal publishes a *compact* directory.  Apart from the immutable clip
table it stores exactly one integer: the total ticket count.  Every other
number needed to serve a ticket is derived on demand from the ordered weight
vector with a symmetric-polynomial recurrence.  A lookup therefore costs
``O(population * group_size)`` big-integer operations and no per-ticket rows,
so a single ticket that names 10^12 replicas is as cheap as one that names a
single replica.
"""

from ..contracts import fingerprint, require
from .models import (
    compound_count, compound_prefix_interval, compound_ticket_widths, locate_weighted,
    rank_weighted, tail_tables, weight_of,
)


#: Compact directory: the seal stores the ordered clip table plus one total.
#: Ticket-to-group resolution is arithmetic over the weight vector; no row per
#: group and no row per replica is ever materialised.
DIRECTORY_LAYOUT = 'compact'
DIRECTORY_VERSION = 2


def _keys_weights(body):
    entries = body['entries']
    return (tuple(entry['key'] for entry in entries),
            tuple(weight_of(entry) for entry in entries))


def descriptor(config, clips):
    keys = tuple(clip.key for clip in clips)
    weights = tuple(weight_of(clip) for clip in clips)
    require(len(keys) >= config.size, 'not enough candidates to seal', 409)
    body = {'cycle': config.cycle, 'size': config.size, 'epoch': config.epoch,
            'profile': config.profile, 'population': len(keys),
            'total': str(compound_count(weights, config.size)),
            'entries': [clip.wire() for clip in clips]}
    return body | {'digest': fingerprint(body)}


def public_seal(body):
    public = {key: value for key, value in body.items() if key != 'entries'}
    public['directory'] = DIRECTORY_LAYOUT
    public['directory_version'] = DIRECTORY_VERSION
    return public


def selection(body, ordinal):
    keys, weights = _keys_weights(body)
    group, _ = locate_weighted(keys, weights, body['size'], ordinal)[:2]
    return group


def ticket_detail(body, ordinal):
    """Keys, owning group segment and 0-based replica offset for one ticket."""
    keys, weights = _keys_weights(body)
    group, replicas, first, width = locate_weighted(keys, weights, body['size'], ordinal)
    return {
        'keys': group,
        'replicas': replicas,
        'group_first': str(first),
        'group_stop': str(first + width),
        'replica_offset': str(ordinal - first),
        'group_width': str(width),
        'replica_total': str(width),
    }


def page(body, start, limit):
    total = int(body['total'])
    require(0 <= start <= total, 'page start outside ticket space')
    end = min(total, start + limit)
    keys, weights = _keys_weights(body)
    tails = tail_tables(weights, body['size'])
    entries = []
    for rank in range(start, end):
        group, replicas, first, width = locate_weighted(keys, weights, body['size'], rank, tails)
        entries.append({
            'ordinal': str(rank),
            'keys': group,
            'replicas': replicas,
            'group_first': str(first),
            'group_stop': str(first + width),
            'replica_offset': str(rank - first),
        })
    return {'seal': body['digest'], 'total': body['total'], 'entries': entries,
            'next': str(end) if end < total else None,
            'lead_intervals': list(compound_ticket_widths(keys, weights, body['size'],
                                                          start, end, tails))}


def select_entries(body, keys):
    index = {clip['key']: clip for clip in body['entries']}
    require(all(key in index for key in keys), 'seal does not contain requested clip', 409)
    return [index[key] for key in keys]


def reverse_lookup(body, group, replicas=None):
    keys, weights = _keys_weights(body)
    require(len(group) == body['size'], 'wrong number of keys in group')
    require(tuple(sorted(set(group))) == tuple(group), 'group must contain ordered distinct keys')
    if replicas is None:
        replicas = (0,) * len(group)
    require(isinstance(replicas, (list, tuple)) and len(replicas) == len(group),
            'replica vector must match the group size')
    for replica in replicas:
        require(type(replica) is int and replica >= 0, 'replica offsets must be nonnegative integers')
    tails = tail_tables(weights, body['size'])
    ordinal = rank_weighted(keys, weights, tuple(group), tuple(replicas), tails)
    index_of = {key: position for position, key in enumerate(keys)}
    width = 1
    for key in group:
        width *= weights[index_of[key]]
    first = ordinal - _replica_offset(group, tuple(replicas), index_of, weights)
    return {
        'keys': list(group),
        'replicas': list(replicas),
        'ordinal': str(ordinal),
        'group_first': str(first),
        'group_stop': str(first + width),
        'replica_offset': str(ordinal - first),
        'group_width': str(width),
        'total': body['total'],
        'seal': body['digest'],
    }


def _replica_offset(group, replicas, index_of, weights):
    offset = 0
    for step, key in enumerate(group):
        suffix = 1
        for later in group[step + 1:]:
            suffix *= weights[index_of[later]]
        offset += replicas[step] * suffix
    return offset


def describe_prefix(body, prefix, replicas=None):
    keys, weights = _keys_weights(body)
    prefix = tuple(prefix)
    start, stop = compound_prefix_interval(keys, weights, body['size'], prefix)
    if replicas is not None:
        require(len(replicas) == len(prefix), 'replica vector must match the prefix')
        tails = tail_tables(weights, body['size'])
        ordinal = rank_weighted(keys, weights, prefix, tuple(replicas), tails)
        require(start <= ordinal < stop, 'replica vector outside the prefix segment')
        index_of = {key: position for position, key in enumerate(keys)}
        width = 1
        for key in prefix:
            width *= weights[index_of[key]]
        first = ordinal - _replica_offset(prefix, tuple(replicas), index_of, weights)
        return {
            'prefix': list(prefix),
            'replicas': list(replicas),
            'first': str(first),
            'stop': str(first + width),
            'groups': '1',
            'ordinal': str(ordinal),
            'seal': body['digest'],
        }
    return {
        'prefix': list(prefix),
        'first': str(start),
        'stop': str(stop),
        'groups': str(stop - start),
        'seal': body['digest'],
    }
