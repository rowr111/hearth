"""Opening one page on the web, with care, for the old terminal.

A page is the web's, so nothing about it is trusted, nor is the address it came
from, whether a search came up with it or a note gave it:

- only http and https, with no name and password in the address, and only GET,
  sending nothing but the request itself: no cookies, no form;
- every address its host's name stands for must be a public one: not this machine,
  nor the home network (10.x, 172.16-31.x, 192.168.x), nor link-local, nor any other
  kept for special uses, in IPv4 or IPv6 (an IPv4 address carried inside an IPv6
  one counts as that IPv4 address), checked after the name is looked up; and the
  connection goes to the very address checked, so the name cannot be pointed
  somewhere else in between. So neither a page nor a model can reach the router
  or any other machine at home;
- at most MAX_REDIRECTS redirects, each address checked as the first was;
- TIMEOUT_SECONDS for connecting and for each read, and all of it within
  DEADLINE_SECONDS; at most MAX_BYTES of the page are kept;
- only HTML or plain text, and only as it is (a compressed page is not unpacked).

Anything else, or anything going wrong on the way, raises OpenError. A host whose
name could not be looked up, or that could not be connected to, is asked once more a
moment later (see outbound), within the same DEADLINE_SECONDS.
"""

import http.client
import ipaddress
import socket
import ssl
import time
import urllib.parse
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Protocol

from hearth.outbound import USER_AGENT, try_again_once

TIMEOUT_SECONDS = 10
DEADLINE_SECONDS = 20
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 3
REDIRECTS = (301, 302, 303, 307, 308)
# The kinds of page it reads.
READABLE = ("text/html", "application/xhtml+xml", "text/plain")
CHUNK_BYTES = 65_536
# What may stay unquoted in an address's path and query; anything else is quoted.
SAFE_IN_PATH = "/%:@!$&'()*+,;=-._~"
SAFE_IN_QUERY = SAFE_IN_PATH + "?"

# Looking up a host's name: every address it stands for, for a connection on `port`.
type Resolve = Callable[[str, int], Sequence[str]]
# A connection to `address` for a page at `host` on `port`, by http or https (the
# scheme), within a time limit; the request still names `host`.
type Connect = Callable[[str, str, int, str, float], http.client.HTTPConnection]


class OpenError(Exception):
    """The page cannot be opened, or may not be."""


@dataclass(frozen=True, slots=True)
class Fetched:
    """A page as it came: where it was in the end (after any redirects), what kind
    it is ("text/html"), the character set it says it is in, if it says, and what
    it held, at most MAX_BYTES of it."""

    url: str
    kind: str
    charset: str | None
    body: bytes


class Opener(Protocol):
    def open(self, url: str) -> Fetched:
        """The page at `url`. Raises OpenError if it cannot be opened, or may not."""
        ...


def resolve(host: str, port: int) -> list[str]:
    """Every address the name `host` stands for, each once."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise OpenError(f"could not look up {host}: {error}") from error
    return list(dict.fromkeys(str(entry[4][0]) for entry in found))


def is_public(address: str) -> bool:
    """Whether an address is one out on the internet, not this machine's, the home
    network's, link-local or kept for any other special use; an IPv4 address
    carried inside an IPv6 one (mapped, 6to4 or Teredo) must be public too."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    carried: list[ipaddress.IPv4Address] = []
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        else:
            if ip.sixtofour is not None:
                carried.append(ip.sixtofour)
            if ip.teredo is not None:
                carried += ip.teredo
    return all(each.is_global and not each.is_multicast for each in (ip, *carried))


class _PinnedHTTP(http.client.HTTPConnection):
    """An http connection to the address checked, for a page at `host`."""

    def __init__(self, host: str, port: int, address: str, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self.address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self.address, self.port), self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    """An https connection to the address checked, its certificate checked for
    `host` as usual."""

    def __init__(
        self,
        host: str,
        port: int,
        address: str,
        timeout: float,
        tls: ssl.SSLContext,
    ) -> None:
        super().__init__(host, port, timeout=timeout, context=tls)
        self.address = address
        self.tls = tls

    def connect(self) -> None:
        raw = socket.create_connection((self.address, self.port), self.timeout)
        self.sock = self.tls.wrap_socket(raw, server_hostname=self.host)


def connect(
    scheme: str, host: str, port: int, address: str, timeout: float
) -> http.client.HTTPConnection:
    """A connection to the address checked, for a page at `host`."""
    if scheme == "https":
        return _PinnedHTTPS(host, port, address, timeout, ssl.create_default_context())
    return _PinnedHTTP(host, port, address, timeout)


class PageOpener:
    """Opens pages as the module says, looking names up with `resolve` and
    connecting with `connect` (both stand-ins in tests, which never reach the
    network)."""

    def __init__(
        self,
        resolve: Resolve = resolve,
        connect: Connect = connect,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.resolve = resolve
        self.connect = connect
        self.clock = clock

    def open(self, url: str) -> Fetched:
        deadline = self.clock() + DEADLINE_SECONDS
        for _ in range(1 + MAX_REDIRECTS):
            status, location, fetched = try_again_once(
                partial(self._get, url, deadline), unreached, url
            )
            if status not in REDIRECTS:
                return fetched
            if not location:
                raise OpenError(f"{url} redirects nowhere")
            url = urllib.parse.urljoin(url, location)
        raise OpenError(f"more than {MAX_REDIRECTS} redirects")

    def _get(self, url: str, deadline: float) -> tuple[int, str | None, Fetched]:
        """One request: its status, where a redirect points, and the page."""
        scheme, host, port, target = _parts(url)
        addresses = self.resolve(host, port)
        if not addresses:
            raise OpenError(f"{host} stands for no address")
        private = [address for address in addresses if not is_public(address)]
        if private:
            raise OpenError(f"{host} is not out on the internet ({private[0]})")
        connection = self.connect(scheme, host, port, addresses[0], TIMEOUT_SECONDS)
        try:
            connection.request(
                "GET",
                target,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html, application/xhtml+xml, text/plain;q=0.9",
                    "Accept-Encoding": "identity",
                    "Accept-Language": "en",
                },
            )
            response = connection.getresponse()
            if response.status in REDIRECTS:
                return response.status, response.getheader("Location"), _empty(url)
            if response.status != 200:
                raise OpenError(f"{url} answered {response.status}")
            encoding = (response.getheader("Content-Encoding") or "identity").lower()
            if encoding != "identity":
                raise OpenError(f"{url} came compressed ({encoding})")
            if response.getheader("Content-Type") is None:
                raise OpenError(f"{url} does not say what kind of page it is")
            kind = response.headers.get_content_type()
            if kind not in READABLE:
                raise OpenError(f"{url} is not a page to read ({kind})")
            body = self._read(response, deadline)
            charset = response.headers.get_content_charset()
            return response.status, None, Fetched(url, kind, charset, body)
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise OpenError(f"could not open {url}: {error}") from error
        finally:
            connection.close()

    def _read(self, response: http.client.HTTPResponse, deadline: float) -> bytes:
        """The page, at most MAX_BYTES of it, all read by `deadline`."""
        body = bytearray()
        while len(body) < MAX_BYTES:
            if self.clock() > deadline:
                raise OpenError("the page took too long")
            chunk = response.read(min(CHUNK_BYTES, MAX_BYTES - len(body)))
            if not chunk:
                break
            body += chunk
        return bytes(body)


def _parts(url: str) -> tuple[str, str, int, str]:
    """An address's scheme, host, port and what to ask that host for. Raises
    OpenError for one that may not be opened."""
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError as error:
        raise OpenError(f"not an address: {url}") from error
    if parts.scheme not in ("http", "https"):
        raise OpenError(f"only http and https pages are opened, not {url}")
    if parts.username is not None or parts.password is not None:
        raise OpenError("an address with a name and password is not opened")
    host = parts.hostname
    if not host:
        raise OpenError(f"no host in {url}")
    target = urllib.parse.quote(parts.path or "/", safe=SAFE_IN_PATH)
    if parts.query:
        target += "?" + urllib.parse.quote(parts.query, safe=SAFE_IN_QUERY)
    return parts.scheme, host, port or (443 if parts.scheme == "https" else 80), target


def _empty(url: str) -> Fetched:
    return Fetched(url, "", None, b"")


def unreached(error: Exception) -> bool:
    """Whether a page could not be opened only because its host's name could not be
    looked up or its host could not be connected to, which may pass by itself; not
    a wait that ran out, a bad certificate or anything the page itself said."""
    return isinstance(error, OpenError) and isinstance(
        error.__cause__, (socket.gaierror, ConnectionError)
    )
