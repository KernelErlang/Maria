"""Phone access: extra listeners on home-network addresses, switched on and off while she runs, always guarded.

A second loopback address (127.0.0.2) stands in for the home network. Linux and Windows route all of 127.0.0.0/8 to
this machine; macOS does not by default, so these tests are skipped where that address cannot be bound.
"""
import asyncio
import socket

import httpx
import pytest
from fastapi.testclient import TestClient

from maria.server import phone
from maria.server.app import create_app
from maria.server.launch import allowed_hosts

TOKEN = "t" * 43
ADDRESS = "127.0.0.2"


def free_port() -> int:
    try:
        with socket.socket() as probe:
            probe.bind((ADDRESS, 0))
            return probe.getsockname()[1]
    except OSError:
        pytest.skip(f"{ADDRESS} cannot be bound on this system (macOS routes only 127.0.0.1)")


@pytest.fixture
def home_network(monkeypatch):
    monkeypatch.setattr(phone, "lan_addresses", lambda: [ADDRESS])
    return free_port()


def test_the_phone_meets_the_same_guard_as_her_own_window(make_app, home_network):
    port = home_network
    app = create_app(make_app(), token=TOKEN, port=port, hosts=allowed_hosts(port), manage_lifecycle=False)
    access = app.state.phone
    base = f"http://{ADDRESS}:{port}"

    async def scenario():
        await access.start()
        assert access.on and not access.problems
        async with httpx.AsyncClient(trust_env=False, timeout=5) as web:
            assert (await web.get(f"{base}/api/ping")).status_code == 200
            assert (await web.get(f"{base}/api/status")).status_code == 401                  # no token: refused
            assert (await web.get(f"{base}/api/status", headers={"X-Maria-Token": TOKEN})).status_code == 200
            forged = await web.get(f"{base}/api/status", headers={"X-Maria-Token": TOKEN, "Host": f"evil.example:{port}"})
            assert forged.status_code == 421                                                  # DNS rebinding: refused
            opened = await web.get(f"{base}/?token={TOKEN}")
            assert opened.status_code == 303 and f"maria_{port}=" in opened.headers["set-cookie"]
            denied = await web.post(f"{base}/api/conversations", json={}, headers={"X-Maria-Token": "wrong"})
            assert denied.status_code == 401
        await access.stop()
        assert not access.on and f"{ADDRESS}:{port}" not in app.hosts
        # Refused, not merely slow: Windows takes about two seconds to report a closed port, so allow ten.
        with pytest.raises(httpx.ConnectError):
            async with httpx.AsyncClient(trust_env=False, timeout=10) as web:
                await web.get(f"{base}/api/ping")
    asyncio.run(scenario())
    assert app.hosts == allowed_hosts(port)                                                    # nothing left behind


def test_the_workshop_switch_turns_it_on_and_off_and_is_remembered(make_app, home_network):
    port = home_network
    maria = make_app()
    app = create_app(maria, token=TOKEN, port=port, hosts=allowed_hosts(port), manage_lifecycle=False)
    with TestClient(app, base_url=f"http://127.0.0.1:{port}", headers={"X-Maria-Token": TOKEN, "X-Maria": "1"}) as web:
        state = web.get("/api/phone").json()
        assert state["on"] is False and state["links"] == [] and state["qr"] is None
        state = web.put("/api/phone", json={"on": True}).json()
        assert state["on"] and state["saved"] and maria.settings.server.allow_lan
        assert state["links"] == [{"address": ADDRESS, "url": f"http://{ADDRESS}:{port}/?token={TOKEN}"}]
        assert state["qr"].startswith("data:image/svg+xml")
        with httpx.Client(trust_env=False, timeout=10) as phone_browser:
            assert phone_browser.get(f"http://{ADDRESS}:{port}/api/status", headers={"X-Maria-Token": TOKEN}).status_code == 200

            # A new link signs every other device out, and this window keeps working through its new cookie.
            renewed = web.post("/api/phone/new-link")
            fresh = renewed.json()["links"][0]["url"].split("token=")[1]
            assert fresh != TOKEN and f"maria_{port}={fresh}" in renewed.headers["set-cookie"]
            assert phone_browser.get(f"http://{ADDRESS}:{port}/api/status", headers={"X-Maria-Token": TOKEN}).status_code == 401
            assert phone_browser.get(f"http://{ADDRESS}:{port}/api/status", headers={"X-Maria-Token": fresh}).status_code == 200
            assert (maria.paths.config_dir / "server-token").read_text().strip() == fresh
            web.headers["X-Maria-Token"] = fresh

            state = web.put("/api/phone", json={"on": False}).json()
            assert state["on"] is False and state["saved"] is False and not maria.settings.server.allow_lan
            with pytest.raises(httpx.ConnectError):
                phone_browser.get(f"http://{ADDRESS}:{port}/api/ping")
        assert web.put("/api/phone", json={"on": "yes"}).status_code == 400


def test_it_starts_with_her_when_it_was_left_on(make_app, home_network):
    port = home_network
    maria = make_app(server={"allow_lan": True})
    app = create_app(maria, token=TOKEN, port=port, hosts=allowed_hosts(port), manage_lifecycle=False)
    with TestClient(app, base_url=f"http://127.0.0.1:{port}"):
        assert app.state.phone.on
        with httpx.Client(trust_env=False, timeout=5) as phone_browser:
            assert phone_browser.get(f"http://{ADDRESS}:{port}/api/ping").status_code == 200
    assert not app.state.phone.on                                                         # closed with her


def test_without_a_home_network_it_says_so(make_app, monkeypatch):
    monkeypatch.setattr(phone, "lan_addresses", lambda: [])
    app = create_app(make_app(), token=TOKEN, port=7777, hosts=allowed_hosts(7777), manage_lifecycle=False)
    with TestClient(app, base_url="http://127.0.0.1:7777", headers={"X-Maria-Token": TOKEN, "X-Maria": "1"}) as web:
        state = web.put("/api/phone", json={"on": True}).json()
        assert state["on"] is False and state["saved"] is False and "no home-network address" in state["problems"][0]


def test_only_home_network_addresses_are_offered(monkeypatch):
    class Probe:
        def __init__(self, *args): pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def connect(self, address): pass
        def getsockname(self): return ("192.168.1.20", 5)
    monkeypatch.setattr(phone.socket, "socket", Probe)
    monkeypatch.setattr(phone.socket, "gethostbyname_ex",
                        lambda name: (name, [], ["127.0.1.1", "8.8.8.8", "10.0.0.4", "100.101.1.2"]))
    assert phone.lan_addresses() == ["10.0.0.4", "100.101.1.2", "192.168.1.20"]
    assert "8.8.8.8" not in phone.lan_addresses()                       # a public address is never offered
