"""Configuration used by the tracker."""
from dataclasses import dataclass
import logging
import math

CHUNK_SIZE = 256 * 1024
HEARTBEAT_INTERVAL = 5
PEER_TIMEOUT = 15


def positive_seconds(value):
    if type(value) not in (int, float):
        raise ValueError("seconds must be numeric")
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ValueError("seconds must be finite and positive")
    return result


@dataclass(frozen=True)
class TrackerSettings:
    heartbeat_interval: float = HEARTBEAT_INTERVAL
    peer_timeout: float = PEER_TIMEOUT
    cleanup_interval: float = 1

    def __post_init__(self):
        for value in (self.heartbeat_interval, self.peer_timeout, self.cleanup_interval):
            positive_seconds(value)
        if self.heartbeat_interval >= self.peer_timeout:
            raise ValueError("heartbeat_interval must be less than peer_timeout")


def configure_logging(level="INFO"):
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s [%(threadName)s] %(name)s %(message)s")
