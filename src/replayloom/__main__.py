"""Invoke desk operations using a JSON object or an input file."""

import argparse
import json
import sys
from pathlib import Path

from .app import COMMANDS, apply
from .contracts import DeskError, encode, require
from .db import Store
from .diagnostics import bench, bench_weighted, demo, fuzz, fuzz_weighted


INPUT_LIMIT = 262_144


def read_packet(args):
    if args.input is None:
        raw = args.json
        size = len(raw.encode('utf-8'))
    else:
        with args.input.open('rb') as stream:
            chunk = stream.read(INPUT_LIMIT + 1)
        size = len(chunk)
        require(size <= INPUT_LIMIT, 'input file is too large')
        raw = chunk.decode('utf-8')
    require(0 < size <= INPUT_LIMIT, 'invalid input size')
    return json.loads(raw)


def run(argv=None):
    parser = argparse.ArgumentParser(prog='replayloom')
    parser.add_argument('--db', default='replay.sqlite')
    sub = parser.add_subparsers(dest='operation', required=True)
    for operation in COMMANDS:
        command_parser = sub.add_parser(operation)
        inputs = command_parser.add_mutually_exclusive_group()
        inputs.add_argument('--input', type=Path)
        inputs.add_argument('--json', default='{}')
    server = sub.add_parser('serve')
    server.add_argument('--host', default='127.0.0.1')
    server.add_argument('--port', default=8080, type=int)
    example = sub.add_parser('demo')
    example.add_argument('--cycle', default='sample-desk')
    performance = sub.add_parser('bench')
    performance.add_argument('--population', type=int, default=36)
    performance.add_argument('--rounds', type=int, default=1000)
    stress = sub.add_parser('fuzz')
    stress.add_argument('--seed', type=int, default=17)
    stress.add_argument('--rounds', type=int, default=1000)
    weighted = sub.add_parser('bench-weighted')
    weighted.add_argument('--population', type=int, default=36)
    weighted.add_argument('--rounds', type=int, default=1000)
    weighted.add_argument('--weight', type=int, default=10**12)
    weighted_fuzz = sub.add_parser('fuzz-weighted')
    weighted_fuzz.add_argument('--seed', type=int, default=17)
    weighted_fuzz.add_argument('--rounds', type=int, default=1000)
    args = parser.parse_args(argv)
    try:
        if args.operation == 'bench':
            print(encode(bench(args.population, args.rounds)))
            return 0
        if args.operation == 'bench-weighted':
            print(encode(bench_weighted(args.population, args.rounds, args.weight)))
            return 0
        if args.operation == 'fuzz':
            print(encode(fuzz(args.seed, args.rounds)))
            return 0
        if args.operation == 'fuzz-weighted':
            print(encode(fuzz_weighted(args.seed, args.rounds)))
            return 0
        store = Store(args.db)
        if args.operation == 'demo':
            print(encode(demo(store, args.cycle)))
            return 0
        if args.operation == 'serve':
            from .server import listen
            listen(store, args.host, args.port)
            return 0
        result = apply(store, args.operation, read_packet(args))
        print(encode(result))
        return 0
    except (DeskError, OSError, ValueError) as exc:
        print(encode({'error': str(exc)}), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(run())
