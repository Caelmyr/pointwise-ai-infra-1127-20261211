"""Shared command dispatch for HTTP and the offline desk operator."""

from dataclasses import dataclass
from typing import Callable

from .admissions.service import claim, queue, recover, verify_receipt
from .catalog.service import browse, describe, open_cycle
from .contracts import require
from .custody.service import availability, withdraw
from .inspections.service import account, reconcile, trace
from .shards.service import ingest, inspect
from .tickets.service import directory_page, lookup, preview, seal_cycle
from .trainer.service import check_manifest, delivery_log, pickup, read_window


@dataclass(frozen=True)
class Command:
    handler: Callable
    write: bool = False


COMMANDS = {
    'open': Command(open_cycle, True),
    'describe': Command(describe),
    'browse': Command(browse),
    'ingest': Command(ingest, True),
    'inventory': Command(inspect),
    'seal': Command(seal_cycle, True),
    'preview': Command(preview),
    'directory': Command(directory_page),
    'lookup': Command(lookup),
    'claim': Command(claim, True),
    'recover': Command(recover),
    'queue': Command(queue),
    'verify': Command(verify_receipt),
    'withdraw': Command(withdraw, True),
    'availability': Command(availability),
    'pickup': Command(pickup, True),
    'check': Command(check_manifest),
    'deliveries': Command(delivery_log),
    'window': Command(read_window),
    'reconcile': Command(reconcile),
    'account': Command(account),
    'trace': Command(trace),
}


def apply(store, operation, packet):
    command = COMMANDS.get(operation)
    require(command is not None, 'unknown desk operation', 404)
    with store.connect(command.write) as db:
        return command.handler(db, packet)
