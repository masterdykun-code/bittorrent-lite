"""Team protocol constants. See docs/API_CONTRACT.md."""
from dataclasses import asdict, dataclass
import logging
import math

CHUNK_SIZE = 256 * 1024
HEARTBEAT_INTERVAL = 5
PEER_TIMEOUT = 15
SOCKET_TIMEOUT = 5
MAX_HEADER = 16 * 1024
UPLOAD_WORKERS = 4
DOWNLOAD_WORKERS = 4


def positive_seconds(value):
    if type(value) not in (int, float):
        raise ValueError("seconds must be numeric")
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ValueError("seconds must be finite and positive")
    return result


def bounded_int(value, minimum=1, maximum=32):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"integer must be in {minimum}..{maximum}")
    return value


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


@dataclass(frozen=True)
class PeerSettings:
    upload_workers: int = UPLOAD_WORKERS
    upload_queue: int = 16
    download_workers: int = DOWNLOAD_WORKERS
    retry_timeout: float = 45
    upload_rate: int = 4 * 1024 * 1024
    slow_rate: int = 512 * 1024
    allowance: int = 512 * 1024
    strategy: str = "rarest-first"

    def __post_init__(self):
        bounded_int(self.upload_workers)
        bounded_int(self.download_workers)
        bounded_int(self.upload_queue, 1, 1024)
        positive_seconds(self.retry_timeout)
        bounded_int(self.upload_rate, 1, 1024 ** 3)
        bounded_int(self.slow_rate, 1, self.upload_rate)
        bounded_int(self.allowance, 0, 1024 ** 3)
        if self.strategy not in ("rarest-first", "sequential"):
            raise ValueError("strategy must be rarest-first or sequential")

    def snapshot(self):
        return asdict(self)


def add_peer_arguments(parser):
    """Shared by headless node CLI and web backend CLI; no duplicated defaults."""
    defaults = PeerSettings()
    for name in ("upload_workers", "upload_queue", "download_workers", "upload_rate", "slow_rate", "allowance"):
        parser.add_argument("--" + name.replace("_", "-"), type=int, default=getattr(defaults, name))
    parser.add_argument("--retry-timeout", type=float, default=defaults.retry_timeout)
    parser.add_argument("--strategy", choices=("rarest-first", "sequential"), default=defaults.strategy)
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="INFO")


def peer_settings_from_args(args):
    return PeerSettings(**{name: getattr(args, name) for name in PeerSettings.__dataclass_fields__})


def configure_logging(level="INFO"):
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s [%(threadName)s] %(name)s %(message)s")
