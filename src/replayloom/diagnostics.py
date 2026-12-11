"""Run the desk and ticket invariants with controlled local data."""

from itertools import combinations
from random import Random
from time import perf_counter
import tracemalloc

from .app import apply
from .contracts import require
from .tickets.models import (
    compound_count, group_at, group_count, locate_weighted, rank_for, rank_weighted, tail_tables,
)


def demo(store, cycle):
    def call(operation, **packet):
        return apply(store, operation, {'cycle': cycle, **packet})

    call('open', profile='ambient', epoch=0, size=2)
    call('ingest', worker='desk-left', clips=[
        {'key': 'W', 'store': 'examples', 'offset': 0, 'frames': 16},
        {'key': 'Y', 'store': 'examples', 'offset': 32, 'frames': 16},
    ])
    call('ingest', worker='desk-right', clips=[
        {'key': 'X', 'store': 'examples', 'offset': 16, 'frames': 16},
        {'key': 'Z', 'store': 'examples', 'offset': 48, 'frames': 16},
    ])
    seal = call('seal')
    preview = call('preview', ordinal='1')
    receipt = call('claim', ordinal='1', request='local-demo', trainer='local-trainer')
    record = call('pickup', request='local-demo', trainer='local-trainer', receipt=receipt['receipt'])
    audit = call('reconcile', request='local-demo')
    return {'seal': seal, 'preview': preview, 'record': record, 'audit': audit}


def bench(population, rounds):
    require(8 <= population <= 48, 'population must be 8..48')
    require(1 <= rounds <= 100_000, 'rounds must be 1..100000')
    keys = tuple(f'clip-{index:02d}' for index in range(population))
    size = 8
    width = group_count(population, size)
    timings = []
    tracemalloc.start()
    started = perf_counter()
    try:
        for index in range(rounds):
            first = perf_counter()
            ordinal = index * 32749 % width
            group = group_at(keys, size, ordinal)
            require(rank_for(keys, group) == ordinal, 'benchmark returned inconsistent ticket')
            timings.append(perf_counter() - first)
        elapsed = perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    timings.sort()
    return {
        'population': population,
        'group_size': size,
        'ticket_space': str(width),
        'rounds': rounds,
        'elapsed_s': elapsed,
        'operations_per_s': rounds / elapsed,
        'p95_ms': timings[(95 * rounds - 1) // 100] * 1000,
        'peak_bytes': peak,
    }


def fuzz(seed, rounds):
    require(1 <= rounds <= 100_000, 'rounds must be 1..100000')
    rng = Random(seed)
    checked = 0
    for _ in range(rounds):
        population = rng.randrange(1, 13)
        size = rng.randrange(1, population + 1)
        keys = sorted(rng.sample(range(128), population))
        oracle = list(combinations(keys, size))
        width = group_count(population, size)
        require(width == len(oracle), 'ticket-space size mismatch')
        for ordinal in (0, rng.randrange(width), width - 1):
            group = group_at(keys, size, ordinal)
            require(group == oracle[ordinal], 'ticket selects different replay group')
            require(rank_for(keys, group) == ordinal, 'ticket does not reverse to original rank')
            checked += 1
    return {'seed': seed, 'rounds': rounds, 'checked': checked}


def fuzz_weighted(seed, rounds):
    """Check the weighted layout against an exhaustive replica oracle."""
    require(1 <= rounds <= 100_000, 'rounds must be 1..100000')
    rng = Random(seed)
    checked = 0
    for _ in range(rounds):
        population = rng.randrange(1, 7)
        size = rng.randrange(1, population + 1)
        keys = tuple(sorted(rng.sample(range(64), population)))
        weights = tuple(rng.choice((1, 2, 3, 5)) for _ in keys)
        oracle = []
        for group in combinations(keys, size):
            spans = [weights[keys.index(key)] for key in group]
            oracle.extend((group, replicas) for replicas in _product(spans))
        total = compound_count(weights, size)
        require(total == len(oracle), 'weighted ticket-space mismatch')
        tails = tail_tables(weights, size)
        for ordinal in (0, rng.randrange(total), total - 1):
            group, replicas, first, width = locate_weighted(keys, weights, size, ordinal, tails)
            require((group, replicas) == oracle[ordinal], 'weighted ticket picked another replica')
            require(first <= ordinal < first + width, 'weighted group segment is not contiguous')
            require(rank_weighted(keys, weights, group, replicas, tails) == ordinal,
                    'weighted ticket does not reverse to its rank')
            checked += 1
    return {'seed': seed, 'rounds': rounds, 'checked': checked}


def _product(spans):
    result = [()]
    for span in spans:
        result = [prefix + (value,) for prefix in result for value in range(span)]
    return result


def bench_weighted(population, rounds, weight=10**12):
    """Measure lookups in a seal whose ticket count dwarfs any table."""
    require(1 <= population <= 48, 'population must be 1..48')
    require(1 <= rounds <= 100_000, 'rounds must be 1..100000')
    keys = tuple(f'clip-{index:02d}' for index in range(population))
    weights = (weight,) * population
    size = min(4, population)
    total = compound_count(weights, size)
    tails = tail_tables(weights, size)
    timings = []
    tracemalloc.start()
    started = perf_counter()
    try:
        for index in range(rounds):
            first = perf_counter()
            ordinal = index * (10**12 + 7) % total
            group, replicas, start, width = locate_weighted(keys, weights, size, ordinal, tails)
            require(rank_weighted(keys, weights, group, replicas, tails) == ordinal,
                    'benchmark returned inconsistent weighted ticket')
            timings.append(perf_counter() - first)
        elapsed = perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    timings.sort()
    return {
        'population': population,
        'group_size': size,
        'weight': str(weight),
        'ticket_space': str(total),
        'ticket_space_digits': len(str(total)),
        'directory_big_ints': population * (size + 1) + 1,
        'rounds': rounds,
        'elapsed_s': elapsed,
        'operations_per_s': rounds / elapsed,
        'p95_ms': timings[(95 * rounds - 1) // 100] * 1000,
        'peak_bytes': peak,
    }
