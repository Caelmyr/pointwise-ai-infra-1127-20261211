"""Compact ordinals for weighted, fixed-size groups of distinct clips.

A group is a set of distinct keys.  Every group owns ``prod(weight)`` tickets:
one per choice of a 1-based replica number for each key.  Groups are laid out
in lexicographic key order; inside a group the replica choices are a mixed
radix (the first key's replica is the most significant digit).  Every group
therefore occupies one contiguous half-open ticket segment.

All arithmetic uses Python integers and symmetric-polynomial dynamic
programming, so a seal that names 10^12 replicas costs the same memory and
rows as a seal that names one.
"""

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
    """Number of equal-weight groups; kept for the unweighted reference paths."""
    return comb(n, size) if 0 <= size <= n else 0


# --------------------------------------------------------------------------
# Equal-weight reference implementation (bench, fuzz and legacy descriptors).
# --------------------------------------------------------------------------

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


# --------------------------------------------------------------------------
# Weighted arithmetic.
# --------------------------------------------------------------------------

def weight_of(value):
    """Neutral weight 1 for legacy material, otherwise the declared integer."""
    weight = value.get('weight', 1) if isinstance(value, dict) else getattr(value, 'weight', 1)
    require(type(weight) is int and 1 <= weight <= 10**12, 'weight must be in 1..1000000000000')
    return weight


def compound_count(weights, size):
    """Sum of the products of every ``size``-subset: e_size(weights).

    Computed as coefficients of ``prod(1 + w*x)`` with one big-integer
    accumulator per degree, independent of the number of tickets.
    """
    if size < 0:
        return 0
    coefficients = [0] * (size + 1)
    coefficients[0] = 1
    for weight in weights:
        for degree in range(size, 0, -1):
            coefficients[degree] += coefficients[degree - 1] * weight
    return coefficients[size]


def tail_tables(weights, size):
    """``tails[i][d] = e_d(weights[i:])`` for every suffix, in one sweep.

    ``len(weights) + 1`` rows of ``size + 1`` integers; this is the only
    working set a lookup needs and it is proportional to the population, never
    to the ticket count.
    """
    tails = [[1] + [0] * size]
    for weight in reversed(weights):
        previous = tails[-1]
        row = [1] + [0] * size
        for degree in range(1, size + 1):
            row[degree] = previous[degree] + weight * previous[degree - 1]
        tails.append(row)
    tails.reverse()
    return tuple(tuple(row) for row in tails)


def locate_weighted(keys, weights, size, ordinal, tails=None):
    """Resolve a ticket to ``(group_keys, replicas, group_first, group_width)``.

    ``group_first`` is the first ticket of the owning group; the difference
    between the input ticket and ``group_first`` is the 0-based replica offset
    inside that group.  With a suffix table the search is one sweep of
    ``O(population * group_size)`` big-integer comparisons, independent of how
    many replicas each key declares.
    """
    all_keys, all_weights = list(keys), list(weights)
    if tails is None:
        tails = tail_tables(all_weights, size)
    total = tails[0][size]
    require(0 <= ordinal < total, 'ticket outside population')
    cursor, remaining, first = 0, size, 0
    scale = 1
    chosen = []
    while remaining:
        for index in range(cursor, len(all_keys)):
            # A group owns ``prod(weight)`` tickets.  With ``scale`` already
            # holding the weights of the chosen prefix, every group that puts
            # ``index`` at this position owns ``scale*w[index]*e_{remaining-1}``
            # consecutive tickets, and the groups themselves are in key order.
            block = scale * all_weights[index] * tails[index + 1][remaining - 1]
            if ordinal < block:
                chosen.append((all_keys[index], all_weights[index]))
                scale *= all_weights[index]
                cursor = index + 1
                remaining -= 1
                break
            ordinal -= block
            first += block
        else:  # pragma: no cover - guarded by the range check above
            raise AssertionError('weighted ordinal did not resolve')
    # ``ordinal`` is now the mixed-radix replica offset inside the group; the
    # first key is the most significant digit.
    replicas, remainder = [], ordinal
    for position, (_, weight) in enumerate(chosen):
        suffix = 1
        for _, later in chosen[position + 1:]:
            suffix *= later
        replicas.append(remainder // suffix)
        remainder %= suffix
    require(all(0 <= replica < weight for replica, (_, weight) in zip(replicas, chosen)),
            'ticket replica outside the group weight')
    return (tuple(key for key, _ in chosen), tuple(replicas), first, scale)


def group_at_weighted(keys, weights, size, ordinal):
    """Return ``(keys_tuple, replicas_tuple)`` for a weighted ticket."""
    group, replicas, _, _ = locate_weighted(keys, weights, size, ordinal)
    return group, replicas


def rank_weighted(keys, weights, group, replicas, tails=None):
    """Recover the global ticket number for an ordered keys/replica pair."""
    size = len(group)
    require(tuple(sorted(set(group))) == tuple(group), 'group must contain ordered distinct keys')
    require(len(replicas) == size, 'replica vector must match the group size')
    if tails is None:
        tails = tail_tables(weights, size)
    index_of = {key: index for index, key in enumerate(keys)}
    cursor, rank, remaining = 0, 0, size
    scale = 1
    for step, key in enumerate(group):
        require(key in index_of, 'group contains an unknown key')
        target = index_of[key]
        require(target >= cursor, 'group keys are out of order')
        for skipped in range(cursor, target):
            rank += scale * weights[skipped] * tails[skipped + 1][remaining - 1]
        require(0 <= replicas[step] < weights[target], 'replica offset outside the key weight')
        scale *= weights[target]
        cursor = target + 1
        remaining -= 1
    # ``rank`` so far is the first ticket of the group; add the mixed-radix
    # replica offset (first key most significant).
    offset = 0
    for step, key in enumerate(group):
        suffix = 1
        for later in group[step + 1:]:
            suffix *= weights[index_of[later]]
        offset += replicas[step] * suffix
    return rank + offset


def compound_lead_intervals(keys, weights, size, tails=None):
    if tails is None:
        tails = tail_tables(weights, size)
    start = 0
    for index, key in enumerate(keys):
        width = weights[index] * tails[index + 1][size - 1]
        if not width:
            break
        yield key, start, start + width
        start += width


def compound_ticket_widths(keys, weights, size, start, end, tails=None):
    for key, first, stop in compound_lead_intervals(keys, weights, size, tails):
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


def compound_prefix_interval(keys, weights, size, prefix):
    """Ticket segment covering every group that starts with ``prefix``.

    Groups are in key order, so the prefix selects a contiguous run of group
    blocks; their widths are ``prod(prefix weights) * prod(any suffix weights)``
    for each admissible suffix.
    """
    require(len(prefix) <= size, 'prefix exceeds group size')
    require(tuple(sorted(set(prefix))) == tuple(prefix), 'prefix must contain ordered distinct keys')
    index_of = {key: index for index, key in enumerate(keys)}
    if not prefix:
        return 0, compound_count(weights, size)
    tails = tail_tables(weights, size)
    cursor, start, remaining, scale = 0, 0, size, 1
    for key in prefix:
        require(key in index_of, 'group contains an unknown key')
        target = index_of[key]
        require(target >= cursor, 'group keys are out of order')
        for skipped in range(cursor, target):
            start += scale * weights[skipped] * tails[skipped + 1][remaining - 1]
        scale *= weights[target]
        cursor = target + 1
        remaining -= 1
    if remaining == 0:
        # A complete key group is one replica block; report its segment.
        return start, start + scale
    span = scale * tails[cursor][remaining]
    require(span > 0, 'prefix cannot form a complete group')
    return start, start + span

