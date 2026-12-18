"""A request to a server the tests started on this machine."""

import http.client

from hearth.config import HOST


def request(port, path, method="GET", headers=None, body=None):
    """Send `method` `path` to the server at `port`: its status, headers and body."""
    connection = http.client.HTTPConnection(HOST, port, timeout=5)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()
