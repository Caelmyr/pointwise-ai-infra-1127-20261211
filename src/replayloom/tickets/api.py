"""Seal material and a read-only page over the ticket space."""

from ..contracts import fingerprint, require
from .models import group_at, group_count, prefix_interval, rank_for, ticket_widths


def descriptor(config, clips):
    keys = tuple(clip.key for clip in clips)
    require(len(keys) >= config.size, 'not enough candidates to seal', 409)
    body = {'cycle': config.cycle, 'size': config.size, 'epoch': config.epoch,
            'profile': config.profile, 'population': len(keys),
            'total': str(group_count(len(keys), config.size)),
            'entries': [clip.wire() for clip in clips]}
    return body | {'digest': fingerprint(body)}


def public_seal(body):
    return {key: value for key, value in body.items() if key != 'entries'}


def selection(body, ordinal):
    keys = [entry['key'] for entry in body['entries']]
    return group_at(keys, body['size'], ordinal)


def page(body, start, limit):
    total = int(body['total'])
    require(0 <= start <= total, 'page start outside ticket space')
    end = min(total, start + limit)
    entries = [{'ordinal': str(rank), 'keys': selection(body, rank)}
               for rank in range(start, end)]
    return {'seal': body['digest'], 'total': body['total'], 'entries': entries,
            'next': str(end) if end < total else None,
            'lead_intervals': list(ticket_widths([item['key'] for item in body['entries']],
                                                body['size'], start, end))}


def select_entries(body, keys):
    index = {clip['key']: clip for clip in body['entries']}
    require(all(key in index for key in keys), 'seal does not contain requested clip', 409)
    return [index[key] for key in keys]


def reverse_lookup(body, group):
    keys = [entry['key'] for entry in body['entries']]
    require(len(group) == body['size'], 'wrong number of keys in group')
    ordinal = rank_for(keys, group)
    require(selection(body, ordinal) == tuple(group), 'group outside seal')
    return {
        'keys': group,
        'ordinal': str(ordinal),
        'total': body['total'],
        'seal': body['digest'],
    }


def describe_prefix(body, prefix):
    keys = [entry['key'] for entry in body['entries']]
    start, stop = prefix_interval(keys, body['size'], prefix)
    return {
        'prefix': prefix,
        'first': str(start),
        'stop': str(stop),
        'groups': str(stop - start),
        'seal': body['digest'],
    }
