"""Read live sources and announce/leave simulated peers through the tracker."""


def handle(controller, method, path, query, body):
    endpoints = {("GET", "/api/health"): "/health", ("GET", "/api/peers"): "/peers",
                 ("POST", "/api/announce"): "/announce", ("POST", "/api/leave"): "/leave"}
    target = endpoints.get((method, path))
    if target:
        return controller.tracker(target + ("?" + query if query else ""), body)
    return None
