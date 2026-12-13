"""Her self-examination: complete, and never a reason for the rest of Maria to stall while it runs."""
import asyncio
import time

from maria import doctor
from maria.llm.client import BaseClient


class SlowServer(BaseClient):
    """A model server that takes its time to list its models."""

    def __init__(self, delay):
        self.delay = delay

    async def list_models(self):
        await asyncio.sleep(self.delay)
        return [{"id": "m", "type": "chat"}]


def test_the_examination_keeps_her_responsive_and_asks_its_questions_side_by_side(make_app, monkeypatch):
    app = make_app({"local": SlowServer(1.0)})

    async def slow_discovery(timeout=1.5):
        await asyncio.sleep(1.0)
        return []
    monkeypatch.setattr(app.router, "discover_local", slow_discovery)
    real_privacy, real_examine = doctor.privacy_problems, app.store.examine

    def slow_privacy(paths):
        time.sleep(0.35)                     # stands in for reading folder permissions on a slow disk
        return real_privacy(paths)

    def slow_examine():
        time.sleep(0.35)                     # stands in for checking a large archive
        return real_examine()
    monkeypatch.setattr(doctor, "privacy_problems", slow_privacy)
    monkeypatch.setattr(app.store, "examine", slow_examine)

    async def scenario():
        ticks, gaps = [], []

        async def heartbeat():               # what her conversations and her window need: a loop that keeps turning
            last = time.perf_counter()
            while True:
                await asyncio.sleep(0.02)
                now = time.perf_counter()
                gaps.append(now - last)
                last = now
                ticks.append(now)
        beat = asyncio.create_task(heartbeat())
        await asyncio.sleep(0.05)            # the heartbeat is running before the examination starts
        started = time.perf_counter()
        checks = await doctor.diagnose(app)
        took = time.perf_counter() - started
        beat.cancel()
        return checks, took, max(gaps)
    checks, took, worst_gap = asyncio.run(scenario())
    names = {c["name"]: c for c in checks}
    assert names["Active vessel"]["ok"] is True and "1 models listed" in names["Active vessel"]["detail"]
    assert names["Archive database"]["ok"] is True and "ok;" in names["Archive database"]["detail"]
    assert worst_gap < 0.2, f"her loop stood still for {worst_gap:.2f} s"             # slow parts ran in threads
    assert took < 2.4, f"the examination took {took:.2f} s"            # 0.35 + 0.35 + 1.0, or + 1.0 more if serial


def test_a_server_that_does_not_answer_is_reported_not_raised(make_app, monkeypatch):
    class Silent(BaseClient):
        async def list_models(self):
            raise OSError("connection refused")
    app = make_app({"local": Silent()})

    async def nothing(timeout=1.5):
        return []
    monkeypatch.setattr(app.router, "discover_local", nothing)
    names = {c["name"]: c for c in asyncio.run(doctor.diagnose(app))}
    assert names["Active vessel"]["ok"] is False and "connection refused" in names["Active vessel"]["detail"]
    assert names["Local model servers"]["ok"] is None


def test_the_archive_check_uses_its_own_connection(make_app):
    import threading
    app = make_app()
    conversation = app.store.create_conversation(title="Lisbon")
    app.store.add_message(conversation["id"], "user", "Hello")
    held, release = threading.Event(), threading.Event()

    def busy():                              # her own connection, busy for a while in another thread
        with app.store._lock:
            held.set()
            release.wait(5)
    worker = threading.Thread(target=busy)
    worker.start()
    held.wait(5)
    started = time.perf_counter()
    exam = app.store.examine()
    took = time.perf_counter() - started
    release.set()
    worker.join()
    assert took < 2, "the check waited for her own connection"
    assert exam["verdict"] == "ok" and exam["conversations"] >= 1 and exam["messages"] >= 1 and exam["bytes"] > 0
