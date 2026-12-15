"""One request/response per TCP connection: newline JSON, then bounded bytes."""
import json
from backend.common.config import MAX_HEADER


def send_header(sock, value):
    payload = json.dumps(value, separators=(",", ":")).encode("utf-8") + b"\n"
    if len(payload) > MAX_HEADER:
        raise ValueError("header too large")
    sock.sendall(payload)


def read_header(stream):
    line = stream.readline(MAX_HEADER + 1)
    if len(line) > MAX_HEADER or not line.endswith(b"\n"):
        raise ValueError("missing newline or oversized header")
    value = json.loads(line)
    if not isinstance(value, dict):
        raise ValueError("header must be a JSON object")
    return value


def read_exact(stream, size):
    data = bytearray()
    while len(data) < size:
        block = stream.read(size - len(data))
        if not block:
            raise ConnectionError("peer disconnected during payload")
        data.extend(block)
    return bytes(data)
