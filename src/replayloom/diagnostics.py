"""Run the desk and ticket invariants with controlled local data."""

from itertools import combinations
from random import Random
from time import perf_counter
import tracemalloc

from .app import apply
from .contracts import require
from .tickets.models import group_at, group_count, rank_for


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
