"""Read-only evidence checks and frame reconciliation."""

from ..catalog.api import require_sealed
from ..contracts import require, shape, token
from ..tickets.models import parse_ordinal
from .api import evidence, frame_account, source_usage, ticket_claims
from .models import assignment_totals, inspect_delivery, reconcile_sources, seal_account, summarize_ticket


def reconcile(db, packet):
    shape(packet, ('cycle',), ('request',))
    cycle = token(packet['cycle'], 'cycle')
    _, seal = require_sealed(db, cycle)
    request = token(packet['request'], 'request') if 'request' in packet else None
    records = []
    for row, record in evidence(db, cycle, request):
        problems = inspect_delivery(row, record, seal)
        records.append({'request': row['request'], 'state': 'holding' if record is None else record['state'],
                        'ordinal': row['ordinal'], 'problems': problems})
    require(request is None or records, 'requested evidence was not found', 404)
    return {'cycle': cycle, 'seal': seal['digest'], 'records': records,
            'consistent': all(not row['problems'] for row in records)}


def account(db, packet):
    shape(packet, ('cycle',))
    cycle = token(packet['cycle'], 'cycle')
    _, seal = require_sealed(db, cycle)
    workers = frame_account(db, cycle)
    totals = {key: sum(row[key] for row in workers)
              for key in ('available_frames', 'sealed_frames', 'withdrawn_frames')}
    usage = source_usage(db, cycle)
    return {
        'cycle': cycle,
        'seal': seal['digest'],
        'workers': workers,
        'totals': totals,
        'usage': reconcile_sources(usage, workers),
        'checks': seal_account(seal, totals),
        'assignments': assignment_totals(evidence(db, cycle)),
    }


def trace(db, packet):
    shape(packet, ('cycle', 'ordinal'))
    cycle = token(packet['cycle'], 'cycle')
    _, seal = require_sealed(db, cycle)
    ordinal = parse_ordinal(packet['ordinal'])
    require(ordinal < int(seal['total']), 'ticket outside population')
    records = ticket_claims(db, cycle, str(ordinal))
    return {'cycle': cycle, 'ordinal': str(ordinal), 'records': records,
            'summary': summarize_ticket(records)}
