"""Opening a page with care, with a fake name lookup and fake connections: these
tests never reach the network."""

import http.client
import socket
import ssl

import pytest

from hearth.outbound import USER_AGENT
from hearth.searching import opening as opening_module
from hearth.searching.opening import (
    DEADLINE_SECONDS,
    MAX_BYTES,
    MAX_REDIRECTS,
    TIMEOUT_SECONDS,
    Fetched,
    OpenError,
    PageOpener,
    connect,
    is_public,
    unreached,
)

PUBLIC = "93.184.215.14"


class FakeResponse:
    """What a server answers: a status, headers and a body."""

    def __init__(self, status=200, body=b"", **headers):
        self.status = status
        self.headers = http.client.HTTPMessage()
        for name, value in headers.items():
            self.headers[name.replace("_", "-")] = value
        self.body = body
        self.offset = 0

    def getheader(self, name):
        return self.headers.get(name)

    def read(self, amount):
        chunk = self.body[self.offset : self.offset + amount]
        self.offset += len(chunk)
        return chunk


class FakeConnection:
    def __init__(self, server, scheme, host, port, address, timeout):
        self.server = server
        self.opened = (scheme, host, port, address, timeout)
        self.closed = False

    def request(self, method, target, headers):
        self.server.requests.append((method, self.opened, target, headers))
        if isinstance(self.server.failure, Exception):
            raise self.server.failure

    def getresponse(self):
        return self.server.responses.pop(0)

    def close(self):
        self.closed = True


class FakeServer:
    """Every name the web knows (by host, its addresses), and the answers it gives,
    in order; it keeps every request and connection."""

    def __init__(self, *responses, names=None, failure=None):
        self.responses = list(responses)
        self.names = names if names is not None else {"example.org": [PUBLIC]}
        self.failure = failure
        self.requests = []
        self.connections = []

    def resolve(self, host, port):
        if host in self.names:
            return self.names[host]
        raise OpenError(f"could not look up {host}")

    def connect(self, scheme, host, port, address, timeout):
        connection = FakeConnection(self, scheme, host, port, address, timeout)
        self.connections.append(connection)
        return connection


def page(body=b"<p>Moss.</p>", **headers):
    headers.setdefault("Content_Type", "text/html; charset=utf-8")
    return FakeResponse(200, body, **headers)


def opener(server, clock=None):
    if clock is None:
        return PageOpener(server.resolve, server.connect)
    return PageOpener(server.resolve, server.connect, clock)


# --- Which addresses may be opened ----------------------------------------------


@pytest.mark.parametrize("address", [PUBLIC, "8.8.8.8", "2606:4700:4700::1111"])
def test_an_address_out_on_the_internet_is_public(address):
    assert is_public(address)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "127.8.9.10",
        "10.1.2.3",
        "172.16.0.1",
        "172.31.255.255",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "255.255.255.255",
        "::1",
        "::",
        "fe80::1",
        "fe80::1%eth0",
        "fc00::1",
        "fd12:3456::1",
        "ff02::1",
        "::ffff:192.168.1.1",
        "::ffff:127.0.0.1",
        # 6to4, carrying 192.168.1.1.
        "2002:c0a8:101::1",
        "not an address",
    ],
)
def test_this_machine_the_home_network_and_special_addresses_are_not(address):
    assert not is_public(address)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.org/moss",
        "javascript:alert(1)",
        "data:text/html,<p>hi</p>",
        "https://name:secret@example.org/",
        "https://example.org:99999/",
        "http:///moss",
        "not even an address",
    ],
)
def test_only_plain_web_addresses_are_opened(url):
    server = FakeServer(page())
    with pytest.raises(OpenError):
        opener(server).open(url)
    assert server.connections == []


@pytest.mark.parametrize(
    "addresses", [["192.168.1.1"], [PUBLIC, "10.0.0.1"], ["::1"], []]
)
def test_a_name_standing_for_any_address_at_home_is_not_opened(addresses):
    server = FakeServer(page(), names={"router.example.org": addresses})
    with pytest.raises(OpenError):
        opener(server).open("http://router.example.org/")
    assert server.connections == []


def test_an_address_at_home_given_as_it_is_is_not_opened():
    server = FakeServer(page(), names={"127.0.0.1": ["127.0.0.1"]})
    with pytest.raises(OpenError, match="not out on the internet"):
        opener(server).open("http://127.0.0.1:8765/")
    assert server.connections == []


# --- Opening it -------------------------------------------------------------------


def test_a_page_is_asked_for_plainly_from_the_address_checked():
    server = FakeServer(page(b"<p>Moss.</p>"))
    fetched = opener(server).open("https://example.org/wiki/Moss?lang=en#top")
    assert fetched == Fetched(
        "https://example.org/wiki/Moss?lang=en#top",
        "text/html",
        "utf-8",
        b"<p>Moss.</p>",
    )
    [(method, opened, target, headers)] = server.requests
    assert method == "GET"
    assert opened == ("https", "example.org", 443, PUBLIC, TIMEOUT_SECONDS)
    assert target == "/wiki/Moss?lang=en"
    assert headers["User-Agent"] == USER_AGENT
    assert headers["Accept-Encoding"] == "identity"
    assert "Cookie" not in headers
    assert server.connections[0].closed


def test_spaces_and_other_letters_in_an_address_are_quoted():
    server = FakeServer(page())
    opener(server).open("http://example.org/moss pages/caf\u00e9?q=moss and ferns")
    [(_, opened, target, _)] = server.requests
    assert opened[2] == 80
    assert target == "/moss%20pages/caf%C3%A9?q=moss%20and%20ferns"


def test_a_redirect_is_followed_and_checked_again():
    server = FakeServer(
        FakeResponse(301, Location="/wiki/Moss"),
        FakeResponse(302, Location="https://other.org/moss"),
        page(),
        names={"example.org": [PUBLIC], "other.org": ["8.8.8.8"]},
    )
    fetched = opener(server).open("http://example.org/moss")
    assert fetched.url == "https://other.org/moss"
    assert [(opened[1], target) for _, opened, target, _ in server.requests] == [
        ("example.org", "/moss"),
        ("example.org", "/wiki/Moss"),
        ("other.org", "/moss"),
    ]


def test_a_redirect_to_an_address_at_home_is_not_followed():
    server = FakeServer(
        FakeResponse(302, Location="http://192.168.1.1/admin"),
        page(),
        names={"example.org": [PUBLIC], "192.168.1.1": ["192.168.1.1"]},
    )
    with pytest.raises(OpenError, match="not out on the internet"):
        opener(server).open("http://example.org/")
    assert len(server.requests) == 1


def test_too_many_redirects_and_one_to_nowhere_are_not_followed():
    server = FakeServer(*[FakeResponse(302, Location="/again")] * (MAX_REDIRECTS + 1))
    with pytest.raises(OpenError, match="redirects"):
        opener(server).open("http://example.org/")
    assert len(server.requests) == 1 + MAX_REDIRECTS
    with pytest.raises(OpenError, match="nowhere"):
        opener(FakeServer(FakeResponse(302))).open("http://example.org/")


@pytest.mark.parametrize(
    "response",
    [
        FakeResponse(404, b"not found", Content_Type="text/html"),
        FakeResponse(500),
        page(Content_Encoding="gzip"),
        page(Content_Type="application/pdf"),
        page(Content_Type="image/png"),
        FakeResponse(200, b"<p>Moss.</p>"),
    ],
)
def test_only_a_page_to_read_as_it_is_is_kept(response):
    server = FakeServer(response)
    with pytest.raises(OpenError):
        opener(server).open("http://example.org/")
    assert server.connections[0].closed


def test_plain_text_is_a_page_too_and_its_character_set_is_kept():
    response = page(b"Moss.", Content_Type="text/plain; charset=ISO-8859-1")
    fetched = opener(FakeServer(response)).open("http://example.org/moss.txt")
    assert (fetched.kind, fetched.charset) == ("text/plain", "iso-8859-1")


def test_at_most_so_much_of_a_page_is_kept():
    server = FakeServer(page(b"x" * (MAX_BYTES + 1000)))
    assert len(opener(server).open("http://example.org/").body) == MAX_BYTES


def test_a_page_too_slow_to_come_is_given_up():
    times = iter([0.0, 1.0, DEADLINE_SECONDS + 1])
    server = FakeServer(page(b"x" * 200_000))
    with pytest.raises(OpenError, match="too long"):
        opener(server, clock=lambda: next(times)).open("http://example.org/")


@pytest.mark.parametrize(
    ("failure", "tries"),
    [
        # Not connected, or the connection dropped: asked again, once.
        (ConnectionRefusedError("refused"), 2),
        (http.client.RemoteDisconnected("gone"), 2),
        # Neither a wait that ran out nor a bad certificate is asked again.
        (TimeoutError("timed out"), 1),
        (ssl.SSLCertVerificationError("bad certificate"), 1),
    ],
)
def test_the_network_failing_is_an_open_error(failure, tries):
    server = FakeServer(page(), failure=failure)
    with pytest.raises(OpenError):
        opener(server).open("https://example.org/")
    assert len(server.connections) == tries
    assert all(connection.closed for connection in server.connections)


def test_a_name_not_looked_up_at_first_is_looked_up_once_more():
    server = FakeServer(page())
    looked_up = []

    def resolve(host, port):
        looked_up.append(host)
        if len(looked_up) == 1:
            no_network = socket.gaierror(11001, "getaddrinfo failed")
            raise OpenError(f"could not look up {host}") from no_network
        return server.resolve(host, port)

    fetched = PageOpener(resolve, server.connect).open("https://example.org/")
    assert fetched.body == b"<p>Moss.</p>"
    assert looked_up == ["example.org", "example.org"]


def open_error(cause=None):
    """An OpenError, raised from `cause` if one is given."""
    error = OpenError("could not open it")
    error.__cause__ = cause
    return error


@pytest.mark.parametrize(
    ("error", "passes"),
    [
        (open_error(socket.gaierror(11001, "getaddrinfo failed")), True),
        (open_error(ConnectionResetError("reset")), True),
        (open_error(TimeoutError("timed out")), False),
        (open_error(ssl.SSLCertVerificationError("bad certificate")), False),
        # What the page itself said, as a status or a kind it is not read in.
        (open_error(), False),
        # Not the opener's own error.
        (ConnectionResetError("reset"), False),
    ],
)
def test_only_a_host_not_reached_may_pass_by_itself(error, passes):
    assert unreached(error) is passes


# --- The connection itself --------------------------------------------------------


def test_a_connection_goes_to_the_address_checked_but_names_the_host(monkeypatch):
    connected = []

    def create_connection(address, timeout):
        connected.append((address, timeout))
        return "socket"

    class FakeTLS:
        def wrap_socket(self, raw, server_hostname):
            connected.append((raw, server_hostname))
            return "wrapped"

    monkeypatch.setattr(opening_module.socket, "create_connection", create_connection)
    plain = connect("http", "example.org", 80, PUBLIC, 5)
    plain.connect()
    assert (plain.host, plain.sock) == ("example.org", "socket")
    secure = opening_module._PinnedHTTPS("example.org", 443, PUBLIC, 5, FakeTLS())
    secure.connect()
    assert secure.sock == "wrapped"
    assert connected == [
        ((PUBLIC, 80), 5),
        ((PUBLIC, 443), 5),
        ("socket", "example.org"),
    ]
    assert isinstance(
        connect("https", "example.org", 443, PUBLIC, 5), http.client.HTTPSConnection
    )
