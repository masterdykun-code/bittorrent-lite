"""Soft-state lease constants and periodic registry cleanup lifecycle."""

import logging
import threading

from backend.common.config import HEARTBEAT_INTERVAL, PEER_TIMEOUT
CLEANUP_INTERVAL = 1
LOG = logging.getLogger("tracker")


class HeartbeatCleaner:
    def __init__(self, registry):
        self.registry = registry
        self.interval = registry.settings.cleanup_interval
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name="tracker-heartbeat", daemon=True)

    def start(self):
        self.thread.start()

    def _run(self):
        while not self.stop_event.wait(self.interval):
            try:
                self.registry.prune()
            except Exception:
                LOG.exception("Peer cleanup failed; retrying on next tick")

    def close(self):
        self.stop_event.set()
        self.thread.join()
