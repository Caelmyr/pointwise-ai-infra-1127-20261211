"""An operator's request and the lead copy receipt it creates."""

from dataclasses import dataclass

from ..contracts import fingerprint, require, shape, token
from ..tickets.models import parse_ordinal


@dataclass(frozen=True)
class Request:
    cycle: str
    request: str
    trainer: str
    ordinal: int

    @classmethod
    def parse(cls, packet):
        shape(packet, ('cycle', 'request', 'trainer', 'ordinal'))
        return cls(token(packet['cycle'], 'cycle'), token(packet['request'], 'request'),
                   token(packet['trainer'], 'trainer'), parse_ordinal(packet['ordinal']))

    def identity(self):
        return {'cycle': self.cycle, 'request': self.request, 'trainer': self.trainer,
                'ordinal': str(self.ordinal)}


@dataclass(frozen=True)
class Reservation:
    request: Request
    keys: tuple[str, ...]
    seal: str

    @property
    def lead(self):
        return self.keys[0]

    def proof(self):
        return fingerprint(self.request.identity() | {'lead': self.lead, 'seal': self.seal,
                                                      'keys': self.keys})

    def receipt(self, first):
        return self.request.identity() | {'lead': first, 'seal': self.seal, 'receipt': self.proof()}


def queue_totals(entries):
    counts = {'holding': 0, 'ready': 0, 'blocked': 0}
    for item in entries:
        counts[item['state']] += 1
    return counts


def receipt_check(reservation, observed):
    expected = reservation.request.identity() | {
        'lead': reservation.lead,
        'seal': reservation.seal,
        'receipt': reservation.proof(),
    }
    return [field for field, value in expected.items() if observed.get(field) != value]


def normalize_observed(candidate):
    shape(candidate, ('cycle', 'request', 'trainer', 'ordinal', 'lead', 'seal', 'receipt'), ('created',))
    for field in ('cycle', 'request', 'trainer', 'seal', 'receipt'):
        token(candidate[field], field)
    candidate = candidate.copy()
    candidate['ordinal'] = str(parse_ordinal(candidate['ordinal']))
    lead = candidate['lead']
    if isinstance(lead, dict):
        lead = lead.get('key')
    candidate['lead'] = token(lead, 'lead')
    return candidate


def check_recovery(reservation, seal):
    require(reservation.seal == seal['digest'], 'receipt belongs to another seal', 409)
    require(len(reservation.keys) == seal['size'], 'reservation group size changed', 409)
    require(len(set(reservation.keys)) == seal['size'], 'reservation has repeated keys', 409)
    require(reservation.keys == tuple(sorted(reservation.keys)), 'reservation keys out of order', 409)
