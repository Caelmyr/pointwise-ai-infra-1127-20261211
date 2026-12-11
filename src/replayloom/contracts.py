"""Input and command contracts common to the desk adapters."""

import hashlib
import json
import re
from dataclasses import dataclass


class DeskError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(condition, message, status=400):
    if not condition:
        raise DeskError(message, status)


def token(value, field):
    require(isinstance(value, str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', value),
            f'{field} must be a short identifier')
    return value


def number(value, field, lower, upper):
    require(type(value) is int and lower <= value <= upper, f'{field} must be in {lower}..{upper}')
    return value


def shape(payload, required, optional=()):
    require(isinstance(payload, dict), 'expected an object')
    require(all(key in payload for key in required), 'missing required field')
    require(all(key in required or key in optional for key in payload), 'unexpected field')
    return payload


def encode(payload):
    return json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(',', ':'))


def fingerprint(payload):
    return hashlib.sha256(encode(payload).encode()).hexdigest()


@dataclass(frozen=True)
class Clip:
    key: str
    store: str
    offset: int
    frames: int
    source: str
    weight: int = 1

    def wire(self):
        # Omitting the neutral weight keeps equal-weight receipts, digests and
        # sealed descriptors byte-for-byte identical to the pre-weight format.
        data = {'key': self.key, 'store': self.store, 'offset': self.offset,
                'frames': self.frames, 'source': self.source}
        if self.weight != 1:
            data['weight'] = self.weight
        return data
