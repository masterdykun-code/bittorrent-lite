"""Concurrent HTTP/JSON tracker. Stores metadata and peer availability only."""

import argparse
import logging
from http.server import ThreadingHTTPServer
from pathlib import Path

from backend.tracker.api import Handler
from backend.tracker.heartbeat import HeartbeatCleaner
from backend.tracker.registry import Registry, open_registry
from backend.common.config import TrackerSettings, configure_logging

LOG = logging.getLogger("tracker")


class TrackerServer(ThreadingHTTPServer):
    # Join active handlers before closing the metadata database.
    daemon_threads = False

    def __init__(self, address, registry=None):
        self.registry = registry or Registry()
        self.cleaner = None
        super().__init__(address, Handler)
        self.cleaner = HeartbeatCleaner(self.registry)
        self.cleaner.start()

    def server_close(self):
        if self.cleaner is not None:
            self.cleaner.close()
        super().server_close()


def main():
    parser = argparse.ArgumentParser(description="BitTorrent-Lite centralized tracker")
    defaults = TrackerSettings()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--heartbeat-interval", type=float, default=defaults.heartbeat_interval)
    parser.add_argument("--peer-timeout", type=float, default=defaults.peer_timeout)
    parser.add_argument("--cleanup-interval", type=float, default=defaults.cleanup_interval)
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="INFO")
    parser.add_argument("--database", default=str(Path(__file__).resolve().parents[2] / "data" / "tracker" / "tracker.sqlite3"),
                        help="SQLite metadata path (default: data/tracker/tracker.sqlite3)")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("port must be in 0..65535")
    try:
        settings = TrackerSettings(args.heartbeat_interval, args.peer_timeout, args.cleanup_interval)
    except ValueError as exc:
        parser.error(str(exc))
    configure_logging(args.log_level)
    database = None
    try:
        registry, database = open_registry(args.database, settings=settings)
        with TrackerServer((args.host, args.port), registry) as server:
            LOG.info("Tracker listening on %s:%d", *server.server_address)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                LOG.info("Tracker stopping")
    except OSError as exc:
        parser.exit(1, f"Cannot start tracker on {args.host}:{args.port}: {exc}. Check port and database directory.\n")
    finally:
        if database is not None:
            database.close()


if __name__ == "__main__":
    main()
