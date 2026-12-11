"""Seal a merged population and preview individual tickets."""

from ..catalog.api import find, get_seal, require_sealed
from ..contracts import encode, number, require, shape, token
from ..shards.api import clips_for
from .api import describe_prefix, descriptor, page, public_seal, reverse_lookup, selection
from .models import parse_ordinal


def seal_cycle(db, packet):
    shape(packet, ('cycle',))
    key = token(packet['cycle'], 'cycle')
    cycle = find(db, key)
    existing = get_seal(db, key)
    if existing is not None:
        return public_seal(existing) | {'created': False}
    body = descriptor(cycle, clips_for(db, key))
    db.execute('INSERT INTO seals VALUES (?,?)', (key, encode(body)))
    return public_seal(body) | {'created': True}


def preview(db, packet):
    shape(packet, ('cycle', 'ordinal'))
    key = token(packet['cycle'], 'cycle')
    _, body = require_sealed(db, key)
    ordinal = parse_ordinal(packet['ordinal'])
    return {'cycle': key, 'ordinal': str(ordinal), 'keys': selection(body, ordinal),
            'seal': body['digest']}


def directory_page(db, packet):
    shape(packet, ('cycle',), ('start', 'limit'))
    key = token(packet['cycle'], 'cycle')
    _, body = require_sealed(db, key)
    start = parse_ordinal(packet.get('start', 0))
    limit = number(packet.get('limit', 20), 'limit', 1, 100)
    return page(body, start, limit)


def lookup(db, packet):
    shape(packet, ('cycle', 'keys'), ('prefix',))
    key = token(packet['cycle'], 'cycle')
    _, body = require_sealed(db, key)
    group = packet['keys']
    require(isinstance(group, list), 'expected an array of keys')
    prefix = packet.get('prefix', False)
    require(type(prefix) is bool, 'prefix must be a boolean')
    for label in group:
        token(label, 'group key')
    return describe_prefix(body, group) if prefix else reverse_lookup(body, group)
