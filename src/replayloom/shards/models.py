"""Worker payload validation and canonical digest material."""

from dataclasses import dataclass

from ..contracts import Clip, fingerprint, number, require, shape, token


MAX_WEIGHT = 10**12


@dataclass(frozen=True)
class Part:
    cycle: str
    worker: str
    clips: tuple[Clip, ...]

    @classmethod
    def parse(cls, payload):
        shape(payload, ('cycle', 'worker', 'clips'))
        worker = token(payload['worker'], 'worker')
        cycle = token(payload['cycle'], 'cycle')
        source = payload['clips']
        require(isinstance(source, list) and 1 <= len(source) <= 48,
                'worker must provide 1..48 clips')
        clips = tuple(sorted((_clip(row, worker) for row in source), key=lambda item: item.key))
        require(len({item.key for item in clips}) == len(clips), 'duplicate clip key in worker part')
        check_extents(clips)
        return cls(cycle, worker, clips)

    def digest(self):
        return fingerprint({'worker': self.worker, 'clips': [clip.wire() for clip in self.clips]})


def _clip(payload, worker):
    shape(payload, ('key', 'store', 'offset', 'frames'), ('weight',))
    weight = number(payload.get('weight', 1), 'weight', 1, MAX_WEIGHT)
    return Clip(token(payload['key'], 'clip key'), token(payload['store'], 'store'),
                number(payload['offset'], 'offset', 0, 2**40),
                number(payload['frames'], 'frames', 1, 4096), worker, weight)


def check_extents(clips):
    last = {}
    for clip in sorted(clips, key=lambda item: (item.store, item.offset, item.key)):
        require(clip.offset >= last.get(clip.store, 0), f'overlapping slices in {clip.store}')
        last[clip.store] = clip.offset + clip.frames


@dataclass(frozen=True)
class StoreExtent:
    store: str
    start: int
    stop: int
    frames: int
    items: int

    @classmethod
    def from_clips(cls, store, matching):
        return cls(
            store,
            min(clip.offset for clip in matching),
            max(clip.offset + clip.frames for clip in matching),
            sum(clip.frames for clip in matching),
            len(matching),
        )

    def wire(self):
        return {
            'store': self.store,
            'start': self.start,
            'stop': self.stop,
            'frames': self.frames,
            'unused_frames': self.stop - self.start - self.frames,
            'items': self.items,
        }


def summarize_extents(clips):
    grouped = {}
    for clip in clips:
        grouped.setdefault(clip.store, []).append(clip)
    return [StoreExtent.from_clips(store, grouped[store]).wire() for store in sorted(grouped)]


def inspect_locations(current, incoming):
    all_keys = {clip.key for clip in current}
    repeats = [clip.key for clip in incoming if clip.key in all_keys]
    require(not repeats, 'clip key already belongs to a different worker: ' + ', '.join(repeats), 409)
    combined = [*current, *incoming]
    check_extents(combined)
    return summarize_extents(combined)


def group_part_totals(clips):
    stats = {}
    for clip in clips:
        stat = stats.setdefault(clip.source, {'worker': clip.source, 'items': 0, 'frames': 0, 'stores': set()})
        stat['items'] += 1
        stat['frames'] += clip.frames
        stat['stores'].add(clip.store)
    return [stats[key] | {'stores': sorted(stats[key]['stores'])} for key in sorted(stats)]
