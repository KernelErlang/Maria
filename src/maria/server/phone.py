"""Phone access: Maria's server also answers on this computer's home-network addresses, so a phone on the same Wi-Fi
can use her.

It is off unless the user turns it on (Workshop → System, or `maria serve --lan`). Turning it on opens one extra
listener per home-network address, on the same port, while Maria keeps running; turning it off closes them. Every
listener serves the same guarded application as her own window: the token, the host-name check and the CSRF checks
apply to the phone exactly as to the computer. The main listener stays on 127.0.0.1 throughout.

The link for the phone carries the token, so it is shown (as text and as a QR code) only to a window that already
holds the token, and `new_link` forges a new token, which signs every other device out.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import socket

import uvicorn


def lan_addresses() -> list[str]:
    """This computer's IPv4 addresses on its local networks (private ranges only, never loopback)."""
    found: set[str] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))     # TEST-NET address: nothing is sent; this finds the outward address
            found.add(probe.getsockname()[0])
    except OSError:
        pass
    try:
        for address in socket.gethostbyname_ex(socket.gethostname())[2]:
            found.add(address)
    except OSError:
        pass
    usable = []
    for address in found:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        # Private ranges and the shared range used by home VPNs such as Tailscale (100.64.0.0/10).
        if not ip.is_loopback and (ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10")):
            usable.append(address)
    return sorted(usable)


class _Listener(uvicorn.Server):
    """A uvicorn server for one extra address. Signals (Ctrl+C) stay with her main server."""

    @contextlib.contextmanager
    def capture_signals(self):          # uvicorn 0.29 and later
        yield

    def install_signal_handlers(self):  # older uvicorn
        pass


class PhoneAccess:
    def __init__(self, guarded_app, *, port: int, hosts: set[str] | None):
        self.app = guarded_app          # always the guarded application: never the bare one
        self.port = port
        self.hosts = hosts              # the guard's own set of accepted host names, changed in place
        self.listeners: list[tuple[str, _Listener, asyncio.Task]] = []
        self.added_hosts: set[str] = set()
        self.problems: list[str] = []
        self._lock = asyncio.Lock()

    @property
    def on(self) -> bool:
        return bool(self.listeners)

    def _names(self, addresses: list[str]) -> set[str]:
        names = list(addresses)
        try:
            hostname = socket.gethostname()
            names += [hostname, hostname + ".local"]
        except OSError:
            pass
        return {f"{name.lower()}:{self.port}" for name in names if name}

    async def start(self, addresses: list[str] | None = None) -> None:
        async with self._lock:
            if self.listeners:
                return
            self.problems = []
            addresses = lan_addresses() if addresses is None else addresses
            if not addresses:
                self.problems.append("This computer has no home-network address: is it connected to Wi-Fi or a cable?")
                return
            names = self._names(addresses)
            if self.hosts is not None:          # accept the phone's host names before the first request can arrive
                new = names - self.hosts
                self.hosts |= new
                self.added_hosts |= new
            for address in addresses:
                try:
                    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):       # Windows: no other program may share it
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    else:
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    sock.bind((address, self.port))
                    sock.listen(64)
                    sock.setblocking(False)
                except OSError as exc:
                    self.problems.append(f"{address}:{self.port} could not be opened ({exc.strerror or exc}).")
                    with contextlib.suppress(Exception):
                        sock.close()
                    continue
                config = uvicorn.Config(self.app, lifespan="off", log_level="warning", access_log=False, ws="none",
                                        timeout_graceful_shutdown=0.5)   # an open phone page must not hold the switch
                listener = _Listener(config)
                task = asyncio.create_task(listener.serve(sockets=[sock]))
                self.listeners.append((address, listener, task))
            for _ in range(50):                  # wait until each has started (or failed), at most about 5 seconds
                if all(listener.started or task.done() for _, listener, task in self.listeners):
                    break
                await asyncio.sleep(0.1)
            for address, listener, task in list(self.listeners):
                if task.done() and not listener.started:
                    self.problems.append(f"{address}:{self.port} did not start.")
                    self.listeners.remove((address, listener, task))
            if not self.listeners:
                self._forget_hosts()

    async def stop(self) -> None:
        async with self._lock:
            listeners, self.listeners = self.listeners, []
            for _, listener, _task in listeners:
                listener.should_exit = True
            for _, _listener, task in listeners:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(task, 8)
            self._forget_hosts()

    def _forget_hosts(self) -> None:
        if self.hosts is not None:
            self.hosts -= self.added_hosts
        self.added_hosts = set()

    def links(self, token: str) -> list[dict]:
        return [{"address": address, "url": f"http://{address}:{self.port}/?token={token}"}
                for address, _, _ in self.listeners]


def qr_data_uri(text: str) -> str:
    """A QR code for the text, as an SVG data URI: dark on white, with the quiet zone scanners need."""
    import segno

    return segno.make(text, error="m").svg_data_uri(scale=6, border=4, dark="#111111", light="#ffffff")
