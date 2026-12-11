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
