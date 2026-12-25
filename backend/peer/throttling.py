"""Basic byte-credit tit-for-tat with a bootstrap allowance and a rate floor."""
import threading
import time
import logging

LOG = logging.getLogger("peer.throttle")


class TitForTat:
    def __init__(self, base_rate=4 * 1024 * 1024, slow_rate=512 * 1024, allowance=512 * 1024):
        if not 0 < slow_rate <= base_rate or allowance < 0:
            raise ValueError("rates must be positive, slow_rate <= base_rate, allowance >= 0")
        self.base_rate, self.slow_rate, self.allowance = base_rate, slow_rate, allowance
        self.lock = threading.Lock()
        self.accounts = {}
        self.next_send = {}

    def _account(self, peer_id):
        return self.accounts.setdefault(peer_id, {"uploaded": 0, "downloaded": 0})

    def credit(self, peer_id, count):
        with self.lock:
            previous = self.rate_unlocked(peer_id)
            self._account(peer_id)["downloaded"] += count
            self._log_change(peer_id, previous)

    def _log_change(self, peer_id, previous):
        current = self.rate_unlocked(peer_id)
        if current != previous:
            reason = "credit_deficit" if current == self.slow_rate else "credit_recovered"
            LOG.info("action=rate_changed peer=%s old_rate=%d rate=%d reason=%s uploaded=%d downloaded=%d",
                     peer_id, previous, current, reason, self.accounts[peer_id]["uploaded"], self.accounts[peer_id]["downloaded"])

    def rate(self, peer_id):
        with self.lock:
            account = self._account(peer_id)
            return self.slow_rate if account["uploaded"] > account["downloaded"] + self.allowance else self.base_rate

    def reserve(self, peer_id, count):
        with self.lock:
            rate = self.rate_unlocked(peer_id)
            now = time.monotonic()
            end = max(now, self.next_send.get(peer_id, now)) + count / rate
            self.next_send[peer_id] = end
            return max(0, end - now)

    def rate_unlocked(self, peer_id):
        account = self._account(peer_id)
        return self.slow_rate if account["uploaded"] > account["downloaded"] + self.allowance else self.base_rate

    def sent(self, peer_id, count):
        with self.lock:
            previous = self.rate_unlocked(peer_id)
            self._account(peer_id)["uploaded"] += count
            self._log_change(peer_id, previous)

    def snapshot(self):
        with self.lock:
            return {peer: {**account, "rate_bytes_per_second": self.rate_unlocked(peer),
                           "reason": "credit_deficit" if self.rate_unlocked(peer) < self.base_rate else "within_allowance"}
                    for peer, account in self.accounts.items()}
