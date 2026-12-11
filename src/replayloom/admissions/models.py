"""An operator's request and the lead copy receipt it creates."""

from dataclasses import dataclass

from ..contracts import fingerprint, require, shape, token
from ..tickets.models import locate_weighted, parse_ordinal, weight_of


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
    replicas: tuple[int, ...]
    weights: tuple[int, ...]
    seal: str

    @property
    def lead(self):
        return self.keys[0]

    @property
    def replica_product(self):
        product = 1
        for weight in self.weights:
            product *= weight
        return product

    @property
    def replica_offset(self):
        """0-based copy offset inside the group (mixed radix, first key most significant)."""
        offset = 0
        for index, replica in enumerate(self.replicas):
            width = 1
            for weight in self.weights[index + 1:]:
                width *= weight
            offset += replica * width
        return offset

    def proof(self):
        material = {'lead': self.lead, 'seal': self.seal, 'keys': self.keys}
        if any(self.replicas):
            # Omitted for the all-zero copy of an equal-weight group so old
            # receipts keep their exact proof bytes.
            material['replicas'] = self.replicas
        return fingerprint(self.request.identity() | material)

    def receipt(self, first):
        body = self.request.identity() | {'lead': first, 'seal': self.seal, 'receipt': self.proof()}
        if any(self.replicas):
            body = body | {'replicas': list(self.replicas), 'replica_offset': self.replica_offset}
        return body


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
    if any(reservation.replicas):
        expected['replicas'] = list(reservation.replicas)
        expected['replica_offset'] = reservation.replica_offset
    return [field for field, value in expected.items() if observed.get(field) != value]


def normalize_observed(candidate):
    shape(candidate, ('cycle', 'request', 'trainer', 'ordinal', 'lead', 'seal', 'receipt'),
          ('created', 'replicas', 'replica_offset'))
    for field in ('cycle', 'request', 'trainer', 'seal', 'receipt'):
        token(candidate[field], field)
    candidate = candidate.copy()
    candidate['ordinal'] = str(parse_ordinal(candidate['ordinal']))
    lead = candidate['lead']
    if isinstance(lead, dict):
        lead = lead.get('key')
    candidate['lead'] = token(lead, 'lead')
    if 'replicas' in candidate:
        # Accept the JSON list form and the in-process tuple form alike.
        replicas = candidate['replicas']
        require(isinstance(replicas, (list, tuple))
                and all(type(item) is int and item >= 0 for item in replicas),
                'replicas must be a list of nonnegative integers')
        candidate['replicas'] = list(replicas)
    if 'replica_offset' in candidate:
        require(type(candidate['replica_offset']) is int and candidate['replica_offset'] >= 0,
                'replica_offset must be a nonnegative integer')
    return candidate


def check_recovery(reservation, seal):
    require(reservation.seal == seal['digest'], 'receipt belongs to another seal', 409)
    require(len(reservation.keys) == seal['size'], 'reservation group size changed', 409)
    require(len(set(reservation.keys)) == seal['size'], 'reservation has repeated keys', 409)
    require(reservation.keys == tuple(sorted(reservation.keys)), 'reservation keys out of order', 409)
    entries = {entry['key']: entry for entry in seal['entries']}
    weights = []
    for key in reservation.keys:
        require(key in entries, 'reservation names an unsealed clip', 409)
        weights.append(weight_of(entries[key]))
    require(tuple(weights) == tuple(reservation.weights), 'reservation weight changed under the seal', 409)
    for replica, weight in zip(reservation.replicas, weights):
        require(0 <= replica < weight, 'reservation replica outside the sealed weight', 409)
    # The durable receipt must stay attached to the exact ticket: resolving the
    # original ordinal under the immutable seal has to reproduce the group and
    # the in-group replica offset, so a later process cannot drift to a
    # neighbouring group after a withdrawal.
    keys = tuple(entry['key'] for entry in seal['entries'])
    seal_weights = tuple(weight_of(entry) for entry in seal['entries'])
    group, replicas, _, _ = locate_weighted(keys, seal_weights, seal['size'],
                                            reservation.request.ordinal)
    require(group == reservation.keys, 'reservation group no longer matches its ticket', 409)
    require(replicas == reservation.replicas, 'reservation replicas no longer match its ticket', 409)

