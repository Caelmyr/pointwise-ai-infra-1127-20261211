"""Wire format a trainer can compare to a receipt before reading frames."""

from dataclasses import dataclass

from ..contracts import fingerprint, require, shape, token


@dataclass(frozen=True)
class Pickup:
    cycle: str
    request: str
    trainer: str
    receipt: str

    @classmethod
    def parse(cls, packet):
        shape(packet, ('cycle', 'request', 'trainer', 'receipt'))
        receipt = token(packet['receipt'], 'receipt')
        require(len(receipt) == 64, 'expected a full lead receipt')
        return cls(token(packet['cycle'], 'cycle'), token(packet['request'], 'request'),
                   token(packet['trainer'], 'trainer'), receipt)


def layout(clips):
    position = 0
    rows = []
    for clip in clips:
        length = clip['frames']
        rows.append(clip | {'batch_start': position, 'batch_stop': position + length})
        position += length
    return rows, position


def ready(reservation, clips):
    rows, frames = layout(clips)
    manifest = reservation.request.identity() | {
        'state': 'ready', 'seal': reservation.seal, 'receipt': reservation.proof(),
        'lead': reservation.lead, 'clips': rows, 'frames': frames,
        'source_reads': storage_reads(rows),
        'replicas': list(reservation.replicas), 'replica_offset': reservation.replica_offset,
    }
    return manifest | {'checksum': fingerprint(manifest)}


def blocked(reservation, lost):
    return reservation.request.identity() | {
        'state': 'blocked', 'seal': reservation.seal, 'receipt': reservation.proof(),
        'lead': reservation.lead, 'unavailable': lost,
        'replicas': list(reservation.replicas), 'replica_offset': reservation.replica_offset,
        'retained_lead': reservation.lead,
        'reason': 'withdrawn_clip_in_group',
    }


def storage_reads(clips):
    reads = []
    for clip in clips:
        start = clip['offset']
        stop = start + clip['frames']
        if reads and reads[-1]['store'] == clip['store'] and reads[-1]['stop'] == start:
            reads[-1]['stop'] = stop
            reads[-1]['keys'].append(clip['key'])
        else:
            reads.append({
                'store': clip['store'],
                'start': start,
                'stop': stop,
                'keys': [clip['key']],
            })
    return reads


def window_readout(clips, start, stop):
    windows = []
    for clip in clips:
        beginning = max(start, clip['batch_start'])
        ending = min(stop, clip['batch_stop'])
        if beginning >= ending:
            continue
        frame = clip['offset'] + beginning - clip['batch_start']
        windows.append({'key': clip['key'], 'store': clip['store'], 'offset': frame,
                        'frames': ending - beginning, 'batch_start': beginning})
    return windows


def check_source_plan(clips, source_reads):
    if storage_reads(clips) != source_reads:
        return False
    inserted = 0
    for item in source_reads:
        inserted += item['stop'] - item['start']
    return inserted == sum(clip['frames'] for clip in clips)


def summary(clips):
    sources = {}
    for clip in clips:
        store = clip['store']
        entry = sources.setdefault(store, {'store': store, 'used_frames': 0, 'clips': 0})
        entry['used_frames'] += clip['frames']
        entry['clips'] += 1
    return [sources[key] for key in sorted(sources)]


def manifest_checksum(manifest):
    return fingerprint({key: value for key, value in manifest.items() if key != 'checksum'})


def validate_layout(clips, frames):
    cursor = 0
    for clip in clips:
        if clip['batch_start'] != cursor:
            return False
        cursor += clip['frames']
        if clip['batch_stop'] != cursor:
            return False
    return cursor == frames
