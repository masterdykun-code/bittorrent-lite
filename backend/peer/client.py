"""Student 3: bounded TCP chunk request with metadata and integrity checks."""
import socket
from backend.common.config import SOCKET_TIMEOUT
from backend.common.models import chunk_length
from backend.common.hashing import sha256_bytes
from backend.common.protocol import send_header, read_header, read_exact


def fetch_chunk(peer, metadata, chunk_id, peer_id):
    expected = chunk_length(metadata, chunk_id)
    with socket.create_connection((peer["host"], peer["port"]), timeout=SOCKET_TIMEOUT) as sock:
        sock.settimeout(SOCKET_TIMEOUT)
        send_header(sock, {"type": "get_chunk", "file_id": metadata["file_id"],
                           "chunk_id": chunk_id, "peer_id": peer_id})
        with sock.makefile("rb") as stream:
            header = read_header(stream)
            if header.get("status") != "ok":
                raise ValueError(header.get("error", "peer rejected request"))
            if (header.get("file_id") != metadata["file_id"] or type(header.get("chunk_id")) is not int
                    or header["chunk_id"] != chunk_id or type(header.get("length")) is not int
                    or header["length"] != expected):
                raise ValueError("invalid chunk response header")
            data = read_exact(stream, expected)
    if sha256_bytes(data) != metadata["chunk_hashes"][chunk_id]:
        raise ValueError("chunk SHA-256 mismatch")
    return data
