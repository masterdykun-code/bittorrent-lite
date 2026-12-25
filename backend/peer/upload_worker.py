"""Student 2: service a single bounded TCP chunk request."""
import logging
from backend.common.protocol import read_header, send_header
from backend.common.models import validate_request
from backend.common.config import SOCKET_TIMEOUT

LOG = logging.getLogger("peer.upload")


def serve_connection(sock, storage, policy, stop_event):
    sock.settimeout(SOCKET_TIMEOUT)
    with sock, sock.makefile("rb") as stream:
        try:
            request = validate_request(read_header(stream))
            data = storage.read(request["file_id"], request["chunk_id"])
        except (ValueError, KeyError, OSError) as exc:
            try:
                send_header(sock, {"status": "error", "error": str(exc)})
            except OSError:
                pass
            return
        peer = request["peer_id"]
        try:
            send_header(sock, {"status": "ok", "file_id": request["file_id"],
                               "chunk_id": request["chunk_id"], "length": len(data)})
            for offset in range(0, len(data), 16 * 1024):
                block = data[offset:offset + 16 * 1024]
                if stop_event.wait(policy.reserve(peer, len(block))):
                    return
                sock.sendall(block)
                policy.sent(peer, len(block))
            LOG.info("action=uploaded file=%s chunk=%d peer=%s bytes=%d rate=%d",
                     request["file_id"], request["chunk_id"], peer, len(data), policy.rate(peer))
        except (OSError, ValueError):
            LOG.info("action=interrupted peer=%s reason=connection_closed_or_stopping", peer)
