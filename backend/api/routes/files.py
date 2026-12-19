"""Metadata directory gateway and local peer seed/status controls."""


def handle(controller, method, path, query, body):
    if path == "/api/files" and method in ("GET", "POST"):
        return controller.tracker("/files" + ("?" + query if query else ""), body)
    if path == "/api/seed" and method == "POST":
        # Local path is interpreted on the machine running this backend.
        source = body.get("path")
        if not isinstance(source, str) or not source.strip():
            raise ValueError("path must be a local file path")
        return 201, controller.seed(source)
    if path == "/api/node" and method == "GET":
        return 200, controller.node.status() if controller.node else {"available": False}
    return None
