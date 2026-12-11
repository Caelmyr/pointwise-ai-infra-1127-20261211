"""Cycle configuration for a class of replayable material."""

from dataclasses import dataclass

from ..contracts import number, require, shape, token


@dataclass(frozen=True)
class Cycle:
    cycle: str
    size: int
    epoch: int
    profile: str

    @classmethod
    def parse(cls, packet):
        shape(packet, ('cycle', 'size', 'epoch', 'profile'))
        return cls(token(packet['cycle'], 'cycle'), number(packet['size'], 'size', 1, 8),
                   number(packet['epoch'], 'epoch', 0, 999_999),
                   token(packet['profile'], 'profile'))

    def wire(self):
        return {'cycle': self.cycle, 'size': self.size, 'epoch': self.epoch,
                'profile': self.profile}


@dataclass(frozen=True)
class FramePolicy:
    profile: str
    min_frames: int
    max_frames: int
    alignment: int

    def inspect(self, clip):
        require(self.min_frames <= clip.frames <= self.max_frames,
                'clip length is outside the profile')
        require(clip.offset % self.alignment == 0, 'clip start must align to the profile')
        require(clip.frames % self.alignment == 0, 'clip end must align to the profile')

    def wire(self):
        return {'profile': self.profile, 'min_frames': self.min_frames,
                'max_frames': self.max_frames, 'alignment': self.alignment}


PROFILES = {item.profile: item for item in (
    FramePolicy('dialogue', 16, 512, 8),
    FramePolicy('ambient', 4, 256, 4),
    FramePolicy('transient', 1, 64, 1),
)}


def policy(profile):
    require(profile in PROFILES, 'unknown training profile')
    return PROFILES[profile]


@dataclass(frozen=True)
class CycleInventory:
    workers: tuple[dict, ...]
    size: int

    @property
    def candidates(self):
        return sum(row['clips'] for row in self.workers)

    def wire(self):
        return {
            'workers': len(self.workers),
            'candidates': self.candidates,
            'frames': sum(row['frames'] for row in self.workers),
            'missing_for_seal': max(0, self.size - self.candidates),
            'sources': self.workers,
        }


def profile_index():
    return [PROFILES[key].wire() for key in sorted(PROFILES)]
