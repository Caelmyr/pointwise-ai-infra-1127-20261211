"""State of physical source ranges after a cycle is sealed."""

from dataclasses import dataclass

from ..contracts import number, require, shape, token


REASONS = ('missing', 'integrity', 'retention', 'operator')


@dataclass(frozen=True)
class Withdrawal:
    cycle: str
    key: str
    reason: str

    @classmethod
    def parse(cls, packet):
        shape(packet, ('cycle', 'key', 'reason'))
        reason = token(packet['reason'], 'reason')
        require(reason in REASONS, 'unknown withdrawal reason')
        return cls(token(packet['cycle'], 'cycle'), token(packet['key'], 'key'), reason)

    def wire(self):
        return {'cycle': self.cycle, 'key': self.key, 'reason': self.reason}


def annotate(entries, withdrawn):
    return [entry | {'available': entry['key'] not in withdrawn,
                     'reason': withdrawn.get(entry['key'])} for entry in entries]


def source_rollup(entries):
    rollup = {}
    for entry in entries:
        store = entry['store']
        row = rollup.setdefault(store, {'store': store, 'ready': 0, 'withdrawn': 0,
                                       'ready_frames': 0, 'withdrawn_frames': 0})
        prefix = 'ready' if entry['available'] else 'withdrawn'
        row[prefix] += 1
        row[prefix + '_frames'] += entry['frames']
    return [rollup[key] for key in sorted(rollup)]


def reason_rollup(entries):
    reasons = {}
    for entry in entries:
        if entry['available']:
            continue
        reason = entry['reason']
        row = reasons.setdefault(reason, {'reason': reason, 'items': 0, 'frames': 0})
        row['items'] += 1
        row['frames'] += entry['frames']
    return [reasons[key] for key in sorted(reasons)]


def available_segments(entries):
    result = []
    for item in sorted(entries, key=lambda entry: (entry['store'], entry['offset'])):
        if not item['available']:
            continue
        stop = item['offset'] + item['frames']
        if result and result[-1]['store'] == item['store'] and result[-1]['stop'] == item['offset']:
            result[-1]['stop'] = stop
            result[-1]['clips'].append(item['key'])
        else:
            result.append({
                'store': item['store'],
                'start': item['offset'],
                'stop': stop,
                'clips': [item['key']],
            })
    return result


def check_window(value):
    shape(value, ('start', 'stop'))
    start = number(value['start'], 'start', 0, 2**40 + 4096)
    stop = number(value['stop'], 'stop', start, 2**40 + 4096)
    return start, stop


def withdrawal_impact(seal, withdrawn):
    """Group and ticket price of a withdrawal, derived from the compact seal.

    ``remaining_tickets`` is ``e_size`` over the surviving weights, so the
    blocked ticket count is one subtraction from the seal total.  Neither
    number is ever materialised per group or per ticket.
    """
    from ..tickets.models import weight_of

    entries = seal['entries']
    size = seal['size']
    clean = [0] * (size + 1)
    clean[0] = 1
    for entry in entries:
        if entry['key'] in withdrawn:
            continue
        weight = weight_of(entry)
        for degree in range(size, 0, -1):
            clean[degree] += clean[degree - 1] * weight
    remaining = clean[size]
    available_keys = sum(1 for entry in entries if entry['key'] not in withdrawn)
    total = int(seal['total'])
    return {
        'withdrawn_keys': len(withdrawn),
        'remaining_groups': str(_groups(available_keys, size)),
        'withdrawn_groups': str(_groups(len(entries), size) - _groups(available_keys, size)),
        'remaining_tickets': str(remaining),
        'withdrawn_tickets': str(total - remaining),
    }


def _groups(population, size):
    from math import comb
    return comb(population, size) if 0 <= size <= population else 0


def range_exposure(entries, start, stop):
    exposed = []
    for item in entries:
        first = max(start, item['offset'])
        end = min(stop, item['offset'] + item['frames'])
        if first < end:
            exposed.append({'key': item['key'], 'first': first, 'end': end,
                            'available': item['available'], 'reason': item['reason']})
    return sorted(exposed, key=lambda row: (row['first'], row['key']))


def exposure_totals(exposure, window):
    if window is None:
        return None
    start, stop = window
    usable = sum(row['end'] - row['first'] for row in exposure if row['available'])
    withdrawn = sum(row['end'] - row['first'] for row in exposure if not row['available'])
    return {
        'start': start,
        'stop': stop,
        'available': usable,
        'withdrawn': withdrawn,
        'unregistered': stop - start - usable - withdrawn,
    }
