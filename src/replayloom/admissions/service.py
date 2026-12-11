"""Issue a durable receipt before the trainer asks for its full manifest."""

from ..catalog.api import require_sealed
from ..contracts import number, require, shape, token
from ..custody.api import withdrawals
from ..tickets.api import select_entries, ticket_detail
from ..tickets.models import weight_of
from .models import Request, Reservation, check_recovery, normalize_observed, queue_totals, receipt_check
from .api import for_trainer, owning, queue_range, read, save, waiting_for_leads


def claim(db, packet):
    request = Request.parse(packet)
    _, body = require_sealed(db, request.cycle)
    existing = read(db, request.cycle, request.request)
    if existing is not None:
        require(request == existing.request, 'request id already has a different receipt', 409)
        return _receipt(body, existing, False)
    detail = ticket_detail(body, request.ordinal)
    keys = detail['keys']
    unavailable = withdrawals(db, request.cycle)
    require(all(key not in unavailable for key in keys), 'ticket has an unavailable clip', 409)
    weights = tuple(weight_of(entry) for entry in select_entries(body, keys))
    new = Reservation(request, tuple(keys), detail['replicas'], weights, body['digest'])
    save(db, new)
    return _receipt(body, new, True)


def _receipt(body, reservation, created):
    check_recovery(reservation, body)
    lead, = select_entries(body, (reservation.lead,))
    return reservation.receipt(lead) | {'created': created}


def recover(db, packet):
    shape(packet, ('cycle', 'request', 'trainer'))
    cycle, request, trainer = (token(packet[key], key) for key in ('cycle', 'request', 'trainer'))
    _, body = require_sealed(db, cycle)
    return _receipt(body, owning(db, cycle, request, trainer), False)


def queue(db, packet):
    shape(packet, ('cycle', 'trainer'), ('after', 'limit'))
    cycle, trainer = (token(packet[key], key) for key in ('cycle', 'trainer'))
    require_sealed(db, cycle)
    after = token(packet['after'], 'after') if 'after' in packet else ''
    limit = number(packet.get('limit', 20), 'limit', 1, 100)
    rows = for_trainer(db, cycle, trainer, after, limit + 1)
    visible = rows[:limit]
    holding = waiting_for_leads(db, cycle, trainer)
    return {
        'cycle': cycle,
        'rows': visible,
        'counts': queue_totals(visible),
        'held_leads': holding,
        'range': queue_range(db, cycle, trainer),
        'next': visible[-1]['request'] if len(rows) > limit else None,
    }


def verify_receipt(db, packet):
    shape(packet, ('cycle', 'request', 'trainer', 'observed'))
    cycle, request, trainer = (token(packet[key], key) for key in ('cycle', 'request', 'trainer'))
    reservation = owning(db, cycle, request, trainer)
    candidate = normalize_observed(packet['observed'])
    mismatches = receipt_check(reservation, candidate)
    return {'cycle': cycle, 'request': request, 'valid': not mismatches, 'mismatches': mismatches}
