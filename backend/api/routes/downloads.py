"""Real peer downloads and cancellation."""


def handle(controller, method, path, query, body):
    if path == "/api/downloads":
        if method == "GET":
            return 200, controller.downloads()
        if controller.node is None:
            return 501, {"error": "Local peer is not enabled"}
        if method == "POST":
            return 202, controller.start_download(body.get("file_id"))
    if path == "/api/downloads/cancel" and method == "POST":
        return 200, controller.cancel_download(body.get("file_id"))
    return None
