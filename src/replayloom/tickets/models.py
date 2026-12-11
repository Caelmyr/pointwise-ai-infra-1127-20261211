"""Compact ordinals for fixed-size groups of distinct eligible clips."""

import re
from math import comb

from ..contracts import require


def parse_ordinal(value):
    if type(value) is int:
        require(0 <= value < 10**128, 'ordinal must be a nonnegative ticket number')
        return value
    require(isinstance(value, str) and re.fullmatch(r'0|[1-9][0-9]{0,127}', value),
            'ordinal must be a canonical decimal')
    return int(value)


def group_count(n, size):
    return comb(n, size) if 0 <= size <= n else 0


def group_at(keys, size, ordinal):
    require(0 <= ordinal < group_count(len(keys), size), 'ticket outside population')
    selection = []
    cursor = 0
    while size:
        available = len(keys) - cursor
        span = group_count(available - 1, size - 1)
        if ordinal < span:
            selection.append(keys[cursor])
            size -= 1
        else:
            ordinal -= span
        cursor += 1
    return tuple(selection)


def rank_for(keys, group):
    require(tuple(sorted(set(group))) == tuple(group), 'group must contain ordered distinct keys')
    offsets = {key: index for index, key in enumerate(keys)}
    cursor, ordinal = 0, 0
    for index, key in enumerate(group):
        require(key in offsets, 'group contains an unknown key')
        remaining = len(group) - index - 1
        while cursor < offsets[key]:
            ordinal += group_count(len(keys) - cursor - 1, remaining)
            cursor += 1
        cursor += 1
    return ordinal


def lead_intervals(keys, size):
    start = 0
    for index, key in enumerate(keys):
        suffixes = group_count(len(keys) - index - 1, size - 1)
        if not suffixes:
            break
        yield key, start, start + suffixes
        start += suffixes


def ticket_widths(keys, size, start, end):
    for key, first, stop in lead_intervals(keys, size):
        if stop <= start:
            continue
        if first >= end:
            break
        yield {
            'lead': key,
            'first': str(first),
            'stop': str(stop),
            'page_first': str(max(first, start)),
            'page_stop': str(min(stop, end)),
        }


def prefix_interval(keys, size, prefix):
    require(len(prefix) <= size, 'prefix exceeds group size')
    rank_for(keys, prefix)
    if not prefix:
        return 0, group_count(len(keys), size)
    cursor = 0
    start = 0
    for index, target in enumerate(prefix):
        remaining = size - index - 1
        while keys[cursor] != target:
            start += group_count(len(keys) - cursor - 1, remaining)
            cursor += 1
        cursor += 1
    remain = group_count(len(keys) - cursor, size - len(prefix))
    require(remain > 0, 'prefix cannot form a complete group')
    return start, start + remain
