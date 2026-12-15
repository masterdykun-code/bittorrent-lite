"""Rarest-first chunk order and deterministic rotation across candidate sources."""


def order_chunks(chunk_ids, peers, strategy="rarest-first"):
    if strategy == "sequential":
        return sorted(chunk_ids)
    if strategy != "rarest-first":
        raise ValueError("unknown chunk scheduling strategy")
    return sorted(chunk_ids, key=lambda i: (sum(i in peer["chunks"] for peer in peers) or float("inf"), i))


def sources_for(chunk_id, peers, own_id):
    sources = sorted((p for p in peers if p["peer_id"] != own_id and chunk_id in p["chunks"]),
                     key=lambda p: p["peer_id"])
    if sources:
        offset = chunk_id % len(sources)
        sources = sources[offset:] + sources[:offset]
    return sources
