"""Tiny JSON router. Handlers are called as handler(conn, query, body, **path_params)."""
import re

_ROUTES = []


class Raw:
    """A non-JSON response, such as a file download."""

    def __init__(self, content_type: str, data: bytes, filename: str):
        self.content_type = content_type
        self.data = data
        self.filename = filename


def route(method: str, pattern: str):
    # <id> segments are positive integers, passed to the handler as ints.
    regex = re.compile(re.sub(r"<(\w+)>", r"(?P<\1>[0-9]{1,15})", pattern))

    def register(handler):
        _ROUTES.append((method, regex, handler))
        return handler

    return register


def dispatch(conn, method: str, path: str, query: dict, body: dict):
    for route_method, regex, handler in _ROUTES:
        match = regex.fullmatch(path)
        if match and route_method == method:
            params = {k: int(v) for k, v in match.groupdict().items()}
            try:
                result = handler(conn, query, body, **params)
            except ValueError as err:
                return 400, {"error": str(err)}
            except LookupError as err:
                return 404, {"error": str(err.args[0])}
            return 200, result
    return 404, {"error": "Not found"}


@route("GET", "/api/health")
def _health(conn, query, body):
    return {"ok": True}
