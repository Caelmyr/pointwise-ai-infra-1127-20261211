#!/usr/bin/env python3
"""Re-runnable acceptance walk-through for weighted replay tickets.

Two shards merge A..E with weights 2, 3, 5, 7, 11 and a group size of 3.
After sealing, tickets 150 and 50 each claim a lead copy.  B is withdrawn,
then the desk is reopened in a fresh process and both original receipts are
used to continue: the surviving ticket must still name its original replay,
and the crossed ticket must come back blocked while keeping its lead.

Run from the repository root:

    PYTHONPATH=src python3 scripts/weighted_acceptance.py

Every public command goes through the normal dispatch table, so this exercises
the same CLI/HTTP/SQLite path the desk serves.  Exit status is 0 only when all
checks pass.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from replayloom.app import apply          # noqa: E402
from replayloom.contracts import encode   # noqa: E402
from replayloom.db import Store           # noqa: E402

CYCLE = 'acceptance'
WEIGHTS = {'A': 2, 'B': 3, 'C': 5, 'D': 7, 'E': 11}
SHARDS = (
    ('north', ('B', 'D', 'A')),
    ('south', ('E', 'C')),
)
EXPECTED_TOTAL = 1358


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print(f'  ok  {message}')


def clip_row(key, weight):
    return {'key': key, 'store': 'reel', 'offset': (ord(key) - ord('A')) * 16,
            'frames': 16, 'weight': weight}


def inline(store):
    def call(operation, **packet):
        return apply(store, operation, {'cycle': CYCLE, **packet})
    return call


def cli(database, operation, packet):
    """Run one public operation in a brand-new interpreter."""
    result = subprocess.run(
        [sys.executable, '-m', 'replayloom', '--db', str(database), operation,
         '--json', encode(packet)],
        text=True, capture_output=True, timeout=10, check=False,
        env=os.environ | {'PYTHONPATH': str(ROOT / 'src')},
    )
    if result.returncode != 0:
        raise RuntimeError(f'{operation} failed: {result.stderr.strip()}')
    return json.loads(result.stdout)


def build(store):
    call = inline(store)
    call('open', size=3, epoch=7, profile='dialogue')
    for worker, keys in SHARDS:
        call('ingest', worker=worker, clips=[clip_row(key, WEIGHTS[key]) for key in keys])
    return call('seal')


def main():
    folder = tempfile.TemporaryDirectory()
    try:
        database = Path(folder.name, 'acceptance.sqlite')
        store = Store(database)

        print('seal')
        seal = build(store)
        check(seal['total'] == str(EXPECTED_TOTAL),
              f"sealed ticket count is {EXPECTED_TOTAL} (= sum of 2*3*5, 2*3*7, ... over the ten groups)")
        check(seal['directory'] == 'compact',
              'directory is compact: ordered clip table plus one total, no per-ticket rows')
        check(seal['query_cost']['lookup_ticket_rows'] == 0,
              'one ticket lookup materialises no ticket rows')

        print('preview')
        high = inline(store)('preview', ordinal='150')
        low = inline(store)('preview', ordinal='50')
        check(tuple(high['keys']) == ('A', 'C', 'D'), 'ticket 150 sits in group A, C, D')
        check((high['group_first'], high['group_stop']) == ('138', '208'),
              'ticket 150 reports its half-open group segment 138..208')
        check(high['replica_offset'] == '12' and tuple(high['replicas']) == (0, 1, 5),
              'ticket 150 reports 0-based in-group replica offset 12')
        check(tuple(low['keys']) == ('A', 'B', 'D'), 'ticket 50 sits in group A, B, D')
        check((low['group_first'], low['group_stop']) == ('30', '72'),
              'ticket 50 reports its half-open group segment 30..72')
        check(low['replica_offset'] == '20' and tuple(low['replicas']) == (0, 2, 6),
              'ticket 50 reports 0-based in-group replica offset 20')

        print('claim')
        high_receipt = inline(store)('claim', ordinal='150', request='clean', trainer='rig')
        low_receipt = inline(store)('claim', ordinal='50', request='crossed', trainer='rig')
        for receipt, expected in ((high_receipt, 12), (low_receipt, 20)):
            check(receipt['lead']['key'] == 'A', 'first copy is the lead clip of the group')
            check(receipt['replica_offset'] == expected,
                  f"receipt pins the in-group replica offset {expected}")

        print('withdraw B')
        withdrawn = inline(store)('withdraw', key='B', reason='integrity')
        check(withdrawn['created'], 'B is withdrawn after both leads were held')
        check(withdrawn['impact']['withdrawn_tickets'] == '639',
              'compact arithmetic prices the withdrawal at 639 tickets')

        print('reopen the desk in a fresh process')
        check(cli(database, 'recover', {'cycle': CYCLE, 'request': 'clean', 'trainer': 'rig'})
              ['receipt'] == high_receipt['receipt'],
              'the surviving receipt is recovered byte-for-byte')
        resumed = cli(database, 'pickup', {'cycle': CYCLE, 'request': 'clean', 'trainer': 'rig',
                                           'receipt': high_receipt['receipt']})
        check(resumed['state'] == 'ready', 'the surviving ticket still delivers')
        check([row['key'] for row in resumed['clips']] == ['A', 'C', 'D'],
              'the surviving ticket still names its original replay A, C, D')
        check(resumed['replicas'] == [0, 1, 5] and resumed['replica_offset'] == 12,
              'the manifest confirms the original replica offset')
        checked = cli(database, 'check', {'cycle': CYCLE, 'request': 'clean',
                                          'checksum': resumed['checksum']})
        check(checked['valid'], 'the success manifest verifies against its checksum')

        blocked = cli(database, 'pickup', {'cycle': CYCLE, 'request': 'crossed', 'trainer': 'rig',
                                           'receipt': low_receipt['receipt']})
        check(blocked['state'] == 'blocked', 'the crossed ticket returns a blocked record')
        check(blocked['retained_lead'] == 'A', 'the already-issued lead A is retained')
        check(blocked['unavailable'] == [{'key': 'B', 'reason': 'integrity'}],
              'the blocked record names the withdrawn tail and its reason')
        check(blocked['replica_offset'] == 20, 'the blocked record keeps the original replica offset')
        check('checksum' not in blocked and 'clips' not in blocked,
              'no success manifest is produced for a blocked delivery')
        try:
            cli(database, 'check', {'cycle': CYCLE, 'request': 'crossed', 'checksum': 'fiction'})
            raise AssertionError('check accepted a blocked request')
        except RuntimeError:
            print('  ok  no ready manifest can be checked for the blocked request')

        print('normal-control delivery without withdrawal')
        cli(database, 'open', {'cycle': 'control', 'size': 2, 'epoch': 7, 'profile': 'dialogue'})
        cli(database, 'ingest', {'cycle': 'control', 'worker': 'one',
                                 'clips': [clip_row('A', 2), clip_row('C', 5), clip_row('D', 7)]})
        control_seal = cli(database, 'seal', {'cycle': 'control'})
        check(control_seal['total'] == '59', 'control cycle seals 2*5 + 2*7 + 5*7 = 59 tickets')
        control = cli(database, 'claim', {'cycle': 'control', 'ordinal': '10',
                                          'request': 'plain', 'trainer': 'rig'})
        control_manifest = cli(database, 'pickup', {
            'cycle': 'control', 'request': 'plain', 'trainer': 'rig',
            'receipt': control['receipt']})
        check(control_manifest['state'] == 'ready' and len(control_manifest['clips']) == 2,
              'an untouched cycle delivers a normal success manifest')
        check(cli(database, 'check', {'cycle': 'control', 'request': 'plain',
                                      'checksum': control_manifest['checksum']})['valid'],
              'the control manifest verifies')

        print('\nall acceptance checks passed')
        return 0
    finally:
        folder.cleanup()


if __name__ == '__main__':
    raise SystemExit(main())
