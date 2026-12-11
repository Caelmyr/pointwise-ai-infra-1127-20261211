"""Seal a merged population and preview individual tickets."""

from ..catalog.api import find, get_seal, require_sealed
from ..contracts import encode, number, require, shape, token
from ..shards.api import clips_for
from .api import describe_prefix, descriptor, page, public_seal, reverse_lookup, ticket_detail
from .api import DIRECTORY_LAYOUT, DIRECTORY_VERSION
from .models import parse_ordinal


def seal_cycle(db, packet):
    shape(packet, ('cycle',))
    key = token(packet['cycle'], 'cycle')
    cycle = find(db, key)
    existing = get_seal(db, key)
    if existing is not None:
        return public_seal(existing) | {'created': False, 'query_cost': _query_cost(existing)}
    body = descriptor(cycle, clips_for(db, key))
    db.execute('INSERT INTO seals VALUES (?,?)', (key, encode(body)))
    return public_seal(body) | {'created': True, 'query_cost': _query_cost(body)}


def _query_cost(body):
    return {
        'directory': DIRECTORY_LAYOUT,
        'directory_version': DIRECTORY_VERSION,
        'lookup_big_int_ops': body['population'] * body['size'],
        'lookup_ticket_rows': 0,
        'lookup_group_rows': 0,
    }

def preview(db, packet):
    shape(packet, ('cycle', 'ordinal'))
    key = token(packet['cycle'], 'cycle')
    _, body = require_sealed(db, key)
    ordinal = parse_ordinal(packet['ordinal'])
    detail = ticket_detail(body, ordinal)
    return {'cycle': key, 'ordinal': str(ordinal), 'keys': detail['keys'],
            'replicas': detail['replicas'],
            'group_first': detail['group_first'], 'group_stop': detail['group_stop'],
            'replica_offset': detail['replica_offset'],
            'total': body['total'], 'seal': body['digest']}


def directory_page(db, packet):
    shape(packet, ('cycle',), ('start', 'limit'))
    key = token(packet['cycle'], 'cycle')
    _, body = require_sealed(db, key)
    start = parse_ordinal(packet.get('start', 0))
    limit = number(packet.get('limit', 20), 'limit', 1, 100)
    return page(body, start, limit)


def lookup(db, packet):
    shape(packet, ('cycle', 'keys'), ('prefix', 'replicas'))
    key = token(packet['cycle'], 'cycle')
    _, body = require_sealed(db, key)
    group = packet['keys']
    require(isinstance(group, list), 'expected an array of keys')
    prefix = packet.get('prefix', False)
    require(type(prefix) is bool, 'prefix must be a boolean')
    for label in group:
        token(label, 'group key')
    replicas = packet.get('replicas')
    if replicas is not None:
        require(isinstance(replicas, list) and len(replicas) == len(group),
                'replica vector must match the key list')
        for replica in replicas:
            require(type(replica) is int and replica >= 0,
                    'replica offsets must be nonnegative integers')
        replicas = tuple(replicas)
    return (describe_prefix(body, group, replicas) if prefix
            else reverse_lookup(body, group, replicas))
