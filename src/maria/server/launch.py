"""Starting the local server: token, port, browser or desktop window."""

from __future__ import annotations

import json
import os
import secrets
import socket
import threading
import time
import webbrowser
from pathlib import Path

import httpx

from maria.paths import Paths, atomic_write


def load_token(paths: Paths, *, rotate: bool = False) -> str:
    """A per-installation secret that unlocks the API (kept private in the config folder)."""
    path = paths.config_dir / "server-token"
    if not rotate:
        try:
            token = path.read_text(encoding="utf-8").strip()
            if len(token) >= 32:
                return token
        except OSError:
            pass
    token = secrets.token_urlsafe(32)
    atomic_write(path, token + "\n", mode=0o600)
    return token


def port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
            return True
        except OSError:
            return False


def running_maria(port: int) -> bool:
    try:
        response = httpx.get(f"http://127.0.0.1:{port}/api/ping", timeout=1.5, trust_env=False)
        return response.status_code == 200 and response.json().get("maria") is True
    except (httpx.HTTPError, ValueError):
        return False


def lan_addresses() -> list[str]:
    found: set[str] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))     # TEST-NET address: nothing is sent
            found.add(probe.getsockname()[0])
    except OSError:
        pass
    try:
        for address in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not address.startswith("127."):
                found.add(address)
    except OSError:
        pass
    return sorted(found)


def allowed_hosts(port: int, lan: bool) -> set[str]:
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
    if lan:
        names = lan_addresses() + [socket.gethostname(), socket.gethostname() + ".local"]
        hosts |= {f"{name.lower()}:{port}" for name in names if name}
    return hosts


def write_instance(paths: Paths, port: int, host: str) -> None:
    atomic_write(paths.data_dir / "server.json", json.dumps({"pid": os.getpid(), "port": port, "host": host,
                                                             "started": time.time()}) + "\n")


def read_instance(paths: Paths) -> dict | None:
    try:
        return json.loads((paths.data_dir / "server.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def open_when_ready(url: str, port: int, *, opener=webbrowser.open, timeout: float = 20.0) -> threading.Thread:
    def wait_then_open() -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if running_maria(port):
                opener(url)
                return
            time.sleep(0.25)
    thread = threading.Thread(target=wait_then_open, daemon=True)
    thread.start()
    return thread


def serve(paths: Paths, *, host: str = "127.0.0.1", port: int = 7777, open_browser: bool = True,
          desktop: bool = False, lan: bool = False, console=None, tool_mode: str | None = None) -> int:
    """Run Maria's server in the foreground. Returns an exit code."""
    import uvicorn

    from maria.core import Maria
    from maria.server.app import create_app

    say = console.print if console else print
    token = load_token(paths)
    if lan:
        host = "0.0.0.0"
    chosen = None
    for candidate in range(port, port + 20):
        if port_free(host, candidate):
            chosen = candidate
            break
        if candidate == port and running_maria(candidate):
            url = f"http://127.0.0.1:{candidate}/?token={token}"
            say(f"[bold]Maria already keeps watch[/] at http://127.0.0.1:{candidate}. Opening her window…"
                if console else f"Maria is already running at http://127.0.0.1:{candidate}")
            if open_browser:
                webbrowser.open(url)
            return 0
    if chosen is None:
        say(f"No free port between {port} and {port + 19}.")
        return 1
    maria = Maria(paths)
    if tool_mode:
        maria.settings.tools.tool_mode = tool_mode
    application = create_app(maria, token=token, port=chosen, hosts=allowed_hosts(chosen, lan))
    url = f"http://127.0.0.1:{chosen}/?token={token}"
    write_instance(paths, chosen, host)
    if console:
        console.print(f"\n[bold #d8c48a]  ✦  Maria keeps watch at[/] [link=http://127.0.0.1:{chosen}]http://127.0.0.1:{chosen}[/]")
        console.print("[dim]     Press Ctrl+C to let her rest. Data:[/] [dim]" + str(paths.data_dir) + "[/]")
        if lan:
            for address in lan_addresses():
                console.print(f"[dim]     On your network:[/] http://{address}:{chosen}/?token={token}")
            console.print("[yellow]     Anyone with that link can use Maria; share it only with your own devices.[/]")
    config = uvicorn.Config(application, host=host, port=chosen, log_level="warning", lifespan="on",
                            timeout_graceful_shutdown=3, ws="none")
    server = uvicorn.Server(config)
    windows: list = []

    def rest() -> None:
        """"Let her rest" from the window, or `maria stop`: end the server, and the desktop window with it."""
        server.should_exit = True
        for window in windows:
            try:
                window.destroy()
            except Exception:       # the window may already be closing
                pass

    application.state.rest = rest
    if desktop:
        try:
            import webview  # type: ignore
        except ImportError:
            say("The desktop window needs pywebview (pip install \"maria-agent[desktop]\"); opening your browser instead.")
            desktop = False
    if desktop:
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.time() + 20
        while time.time() < deadline and not running_maria(chosen):
            time.sleep(0.2)
        try:
            webview.settings["ALLOW_DOWNLOADS"] = True     # presentations and backups are saved through the window
        except (AttributeError, TypeError):
            pass
        windows.append(webview.create_window("Maria", url, width=1280, height=860, min_size=(380, 560),
                                             background_color="#0b0a0d"))
        webview.start()
        server.should_exit = True
        thread.join(timeout=8)
        return 0
    if open_browser:
        open_when_ready(url, chosen)
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            (paths.data_dir / "server.json").unlink()
        except OSError:
            pass
    return 0


def stop_running(paths: Paths) -> bool | None:
    """Ask a running Maria to rest. True: she is stopping; False: none was running; None: she would not stop."""
    instance = read_instance(paths)
    port = (instance or {}).get("port", 7777)
    if not running_maria(port):
        return False
    try:
        response = httpx.post(f"http://127.0.0.1:{port}/api/rest", timeout=5, trust_env=False,
                              headers={"X-Maria-Token": load_token(paths), "X-Maria": "1"})
    except httpx.HTTPError:
        return None
    if response.status_code != 200:
        return None
    deadline = time.time() + 10
    while time.time() < deadline and running_maria(port):
        time.sleep(0.2)
    return True


def open_running(paths: Paths) -> bool:
    instance = read_instance(paths)
    port = (instance or {}).get("port", 7777)
    if not running_maria(port):
        return False
    webbrowser.open(f"http://127.0.0.1:{port}/?token={load_token(paths)}")
    return True


def static_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "static"
