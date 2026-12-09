"""The Maria application object: one per process, shared by the web server and the CLI."""

from __future__ import annotations

import asyncio
import os
import threading
import time
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable

from maria import __version__
from maria.agent.tools import ToolRegistry
from maria.config import SecretStore, Settings, deep_update, load_settings, save_settings
from maria.llm.client import ModelError
from maria.llm.providers import PRESETS_BY_ID
from maria.llm.router import ModelRouter
from maria.mcp.manager import MCPManager
from maria.memory.bank import MemoryBank
from maria.memory.store import Store, new_id
from maria.paths import Paths, privacy_problems
from maria.vault.retrieval import NoteIndex, RetrievalError
from maria.vault.library import Library
from maria.vault.vault import Vault, VaultError

DREAM_PREFIX = "dream-"


class EventBus:
    """App-wide events (memory changes, covenant status, rituals) fanned out to every open window."""

    def __init__(self) -> None:
        self._queues: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self.recent: list[dict] = []

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def publish(self, event: str, data: Any = None) -> None:
        message = {"event": event, "data": data if data is not None else {}, "time": time.time()}
        if self._loop is None:
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            self._deliver(message)
        elif not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._deliver, message)

    def _deliver(self, message: dict) -> None:
        self.recent = (self.recent + [message])[-50:]
        for queue in list(self._queues):
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                pass

    def open(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._queues.add(queue)
        return queue

    def close(self, queue: asyncio.Queue) -> None:
        self._queues.discard(queue)

    async def subscribe(self) -> AsyncIterator[dict]:
        queue = self.open()
        try:
            while True:
                yield await queue.get()
        finally:
            self.close(queue)


class Run:
    """One turn in progress. Events are kept so a reconnecting window can catch up."""

    def __init__(self, conversation_id: str, kind: str = "chat"):
        self.id = new_id(12)
        self.conversation_id = conversation_id
        self.kind = kind
        self.events: list[dict] = []
        self.done = False
        self.status = "running"
        self.task: asyncio.Task | None = None
        self.created = time.time()
        self.finished = 0.0
        self.result: dict = {}
        self._waker = asyncio.Event()

    def emit(self, event: dict) -> None:
        self.events.append({"seq": len(self.events), **event})
        waker, self._waker = self._waker, asyncio.Event()
        waker.set()

    def finish(self, status: str) -> None:
        self.status = status
        self.done = True
        self.finished = time.time()
        self._waker.set()

    async def wait_for_more(self, index: int, timeout: float) -> bool:
        """Wait until there are events past ``index`` (or the run ends). False on timeout."""
        if index < len(self.events) or self.done:
            return True
        try:
            await asyncio.wait_for(self._waker.wait(), timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def follow(self, after: int = 0) -> AsyncIterator[dict]:
        index = max(0, after)
        while True:
            while index < len(self.events):
                yield self.events[index]
                index += 1
            if self.done:
                return
            waker = self._waker
            if index < len(self.events):
                continue
            await waker.wait()

    def public(self) -> dict:
        return {"id": self.id, "conversation_id": self.conversation_id, "kind": self.kind, "status": self.status,
                "created": self.created, "events": len(self.events)}


class Approvals:
    """Questions only the human may answer: writes, tool calls, cloud consent, memories."""

    def __init__(self, bus: EventBus):
        self.bus = bus
        self.pending: dict[str, tuple[asyncio.Future, dict]] = {}
        self.interactive: Callable[[dict], Awaitable[dict]] | None = None

    async def request(self, kind: str, payload: dict, *, run: Run | None = None, timeout: float = 900.0) -> dict:
        record = {"id": new_id(10), "kind": kind, "payload": payload, "run_id": run.id if run else None,
                  "conversation_id": run.conversation_id if run else None, "created": time.time(),
                  "timeout": timeout}
        if self.interactive is not None:
            try:
                return await self.interactive(record)
            except (EOFError, KeyboardInterrupt):
                return {"decision": "deny"}
        future = asyncio.get_running_loop().create_future()
        self.pending[record["id"]] = (future, record)
        if run:
            run.emit({"type": "approval", **record})
        self.bus.publish("approval", record)
        decision = {"decision": "deny", "reason": "timeout"}
        try:
            decision = await asyncio.wait_for(asyncio.shield(future), timeout)
            return decision
        finally:
            self.pending.pop(record["id"], None)
            closed = {"id": record["id"], "decision": decision.get("decision", "deny")}
            if run:
                run.emit({"type": "approval_closed", **closed})
            self.bus.publish("approval_closed", closed)

    def resolve(self, approval_id: str, decision: str, **extra: Any) -> bool:
        entry = self.pending.get(approval_id)
        if entry is None or entry[0].done():
            return False
        if decision not in {"allow", "always", "deny"}:
            raise ValueError("decision must be allow, always or deny")
        entry[0].set_result({"decision": decision, **extra})
        return True

    def deny_run(self, run_id: str) -> None:
        for future, record in list(self.pending.values()):
            if record["run_id"] == run_id and not future.done():
                future.set_result({"decision": "deny", "reason": "cancelled"})

    def list(self) -> list[dict]:
        return [record for _, record in self.pending.values()]


class Maria:
    def __init__(self, paths: Paths | None = None, *, settings: Settings | None = None):
        self.paths = (paths or Paths.resolve()).ensure()
        self.settings = settings or load_settings(self.paths)
        self.secrets = SecretStore(self.paths.secrets_file)
        self.store = Store(self.paths.db_file)
        self.dream_store = Store(":memory:")
        self.bus = EventBus()
        self.bank = MemoryBank(self.store, self.paths.journal_file, lambda: self.settings)
        self.bank.on_change = self.bus.publish
        self.router = ModelRouter(lambda: self.settings, self.secrets)
        self.mcp = MCPManager(self.paths.mcp_file, resolve_secret=self.mcp_secret, on_event=self.bus.publish)
        self.approvals = Approvals(self.bus)
        self.tools = ToolRegistry(self)
        self.runs: dict[str, Run] = {}
        self._vault: Library | None = None
        self.folder_problems: list[dict] = []
        self._vault_key: tuple | None = None
        self.vault_error = ""
        self.index_notice = ""
        self.privacy_problems = privacy_problems(self.paths)
        self._index: NoteIndex | None = None
        self._index_key: tuple | None = None
        self._background: set[asyncio.Task] = set()
        self._settings_lock = threading.RLock()
        self.started = time.time()
        from maria.rituals import RitualScheduler   # local import: rituals depend on the runner
        self.rituals = RitualScheduler(self)

    # -- lifecycle ------------------------------------------------------------------
    async def start(self, *, mcp: bool = True, rituals: bool = True) -> None:
        self.bus.bind(asyncio.get_running_loop())
        try:
            self.bank.sync_journal()
            self.bank.export_journal()
        except OSError:
            pass
        if self.settings.memory.transcript_retention_days:
            self.store.prune_transcripts(self.settings.memory.transcript_retention_days)
        self.store.maintenance()
        if mcp:
            self.spawn(self.mcp.start_all())
        if rituals:
            self.rituals.start()

    async def close(self) -> None:
        await self.rituals.stop()
        for run in list(self.runs.values()):
            if run.task and not run.task.done():
                run.task.cancel()
        for task in list(self._background):
            task.cancel()
        await asyncio.gather(*self._background, return_exceptions=True)
        await self.mcp.stop_all()
        await self.router.aclose()
        self.store.close()
        self.dream_store.close()

    def spawn(self, coro: Awaitable) -> asyncio.Task:
        task = asyncio.ensure_future(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task

    # -- settings -------------------------------------------------------------------
    def update_settings(self, patch: dict) -> Settings:
        with self._settings_lock:
            updated = deep_update(self.settings, patch)
            save_settings(self.paths, updated)
            self.settings = updated
        if "vault" in patch:
            self._vault_key = None
            self._index_key = None
        self.bus.publish("settings", {"keys": sorted(patch)})
        return updated

    def public_settings(self) -> dict:
        data = self.settings.model_dump(mode="json")
        for provider in data["providers"]:
            preset = PRESETS_BY_ID.get(provider["id"])
            source = self.secrets.source(provider["id"], provider.get("key_env"))
            key = self.secrets.get(provider["id"], provider.get("key_env"))
            provider["key"] = {"present": bool(key), "source": source, "masked": SecretStore.mask(key),
                               "required": bool(preset and preset.key_required)}
            provider["locality_effective"] = next(p for p in self.settings.providers
                                                  if p.id == provider["id"]).effective_locality()
            if preset:
                provider["preset"] = {"blurb": preset.blurb, "signup_url": preset.signup_url,
                                      "suggested": list(preset.suggested), "discovery": preset.discovery}
        return data

    def mcp_secret(self, name: str) -> str | None:
        return self.secrets.get("env:" + name)

    # -- conversations -----------------------------------------------------------------
    def store_for(self, conversation_id: str) -> Store:
        return self.dream_store if conversation_id.startswith(DREAM_PREFIX) else self.store

    def new_conversation(self, *, veil: str | None = None, dream: bool = False, model: str = "", title: str = "",
                         origin: str = "chat") -> dict:
        veil = veil or self.settings.privacy.default_veil
        if veil not in {"open", "ask", "veiled"}:
            raise ValueError("veil must be open, ask or veiled")
        store = self.dream_store if dream else self.store
        conversation_id = (DREAM_PREFIX + new_id()) if dream else new_id()
        conversation = store.create_conversation(title=title, veil=veil, model=model, origin=origin,
                                                 conversation_id=conversation_id)
        conversation["dream"] = dream
        return conversation

    def has_consent(self, conversation_id: str, provider_id: str) -> bool:
        return (self.store.has_consent("*", provider_id)
                or self.store_for(conversation_id).has_consent(conversation_id, provider_id))

    def grant_consent(self, conversation_id: str, provider_id: str, *, always: bool = False) -> None:
        if always:
            self.store.grant_consent("*", provider_id)
        else:
            self.store_for(conversation_id).grant_consent(conversation_id, provider_id)

    def permitted(self, ref: str, conversation: dict) -> bool:
        """May this model see this conversation without asking?"""
        ok, _ = self.router.availability(ref)
        if not ok:
            return False
        locality = self.router.locality(ref)
        veil = conversation.get("veil", "ask")
        if locality == "local" or veil == "open":
            return True
        if veil == "veiled":
            return False
        try:
            provider, _ = self.router.resolve(ref)
        except (ModelError, ValueError):
            return False
        return self.has_consent(conversation["id"], provider.id)

    def utility_for(self, conversation: dict, fallback: str | None) -> str | None:
        """A model allowed to do background work (titles, summaries, reflection) for this conversation."""
        for ref in (self.settings.utility_model, fallback, self.settings.active_model):
            if not ref:
                continue
            try:
                provider, _ = self.router.resolve(ref)
            except (ModelError, ValueError):
                continue
            if provider.kind == "demo":
                continue
            if self.permitted(ref, conversation):
                return ref
        return None

    # -- runs -----------------------------------------------------------------------------
    def start_run(self, request) -> Run:
        from maria.agent.runner import run_turn
        run = Run(request.conversation_id, kind="ritual" if request.unattended else "chat")
        self.runs[run.id] = run
        self._prune_runs()

        async def go() -> None:
            try:
                run.result = await run_turn(self, run, request)
                run.finish(run.result.get("status", "ok"))
            except asyncio.CancelledError:
                run.finish("stopped")
            except Exception as exc:   # last resort: never leave a window waiting forever
                run.emit({"type": "error", "error": f"Something broke inside Maria: {exc.__class__.__name__}: {exc}",
                          "kind": "internal"})
                run.finish("error")

        run.task = asyncio.ensure_future(go())
        return run

    def cancel_run(self, run_id: str) -> bool:
        run = self.runs.get(run_id)
        if run is None or run.done or run.task is None:
            return False
        self.approvals.deny_run(run_id)
        run.task.cancel()
        return True

    def active_run(self, conversation_id: str) -> Run | None:
        for run in self.runs.values():
            if run.conversation_id == conversation_id and not run.done:
                return run
        return None

    def _prune_runs(self) -> None:
        cutoff = time.time() - 600
        for run_id, run in list(self.runs.items()):
            if run.done and run.finished < cutoff:
                self.runs.pop(run_id, None)

    # -- the archive (notes) -----------------------------------------------------------
    @property
    def vault(self) -> Library | None:
        """The granted folders, each with its own access level, or None when none can be used."""
        settings = self.settings.vault
        key = (tuple((g.path, g.access, g.label) for g in settings.folders), settings.backup_dir)
        if key != self._vault_key:
            self._vault_key = key
            self._vault = None
            self.vault_error = ""
            self.folder_problems = []
            vaults: list[Vault] = []
            backups = settings.backup_dir or self.paths.backups_dir
            for grant in settings.folders:
                try:
                    self._check_grant(grant.path, [v.root for v in vaults])
                    label = grant.label or Path(os.path.abspath(os.path.expanduser(grant.path))).name
                    taken = {v.label.casefold() for v in vaults}
                    base, number = label, 2
                    while label.casefold() in taken:
                        label, number = f"{base} {number}", number + 1
                    vaults.append(Vault(grant.path, backups, access=grant.access, label=label))
                except VaultError as exc:
                    self.folder_problems.append({"path": grant.path, "error": str(exc)})
            if vaults:
                try:
                    self._vault = Library(vaults)
                except VaultError as exc:
                    self.folder_problems.append({"path": "", "error": str(exc)})
            self.vault_error = "; ".join(f"{p['path']}: {p['error']}" if p["path"] else p["error"]
                                         for p in self.folder_problems)
        return self._vault

    def _check_grant(self, path: str, granted: list[Path]) -> None:
        """A grant may not reach into Maria's own private folders, nor overlap another grant."""
        folder = Path(os.path.abspath(os.path.expanduser(path)))
        own = [Path(os.path.abspath(p)) for p in (self.paths.config_dir, self.paths.data_dir)]

        def overlaps(a: Path, b: Path) -> bool:
            a, b = Path(os.path.normcase(a)), Path(os.path.normcase(b))
            return a == b or a in b.parents or b in a.parents

        if any(overlaps(folder, mine) for mine in own):
            raise VaultError("That folder holds or lies inside Maria's own private folders (settings, keys, "
                             "memories); grant a folder of your notes instead.")
        for other in granted:
            if overlaps(folder, other):
                raise VaultError(f"It overlaps another granted folder ({other}); grant each folder only once, "
                                 "with the access it should have.")

    def note_index(self) -> NoteIndex | None:
        vault = self.vault
        if vault is None:
            return None
        settings = self.settings.vault
        embedding = settings.embedding_model if settings.retrieval == "hybrid" else None
        self.index_notice = ""
        if embedding and self.router.locality(embedding) != "local" and not self.settings.privacy.share_notes_with_cloud:
            # Indexing sends every passage to the embedding model: notes never travel to the cloud that way
            # unless the user has allowed cloud vessels to see notes (as Kira kept embeddings on loopback).
            self.index_notice = (f"{embedding} is a cloud model and your notes stay on this machine, so passage search "
                                 "uses keywords only. Choose a local embedding model (e.g. ollama/nomic-embed-text), or "
                                 "allow cloud vessels to see notes in Workshop → Privacy.")
            embedding = None
        key = (tuple(str(r) for r in vault.roots), embedding)
        if key != self._index_key or self._index is None:
            embed = self.embedder(embedding) if embedding else None
            try:
                self._index = NoteIndex(vault, self.paths.index_dir, embed=embed, identity=embedding or "",
                                        nomic_prefixes=bool(embedding and "nomic" in embedding))
            except RetrievalError as exc:
                self.vault_error = str(exc)
                self._index = None
            self._index_key = key
        return self._index

    def notes_changed(self) -> None:
        self.bus.publish("notes_changed", {})

    def embedder(self, ref: str):
        async def embed(texts: list[str], task: str) -> list[list[float]]:
            client, model, _ = self.router.client_for(ref)
            vectors: list[list[float]] = []
            for start in range(0, len(texts), 32):
                vectors.extend(await client.embed(model, texts[start:start + 32]))
            return vectors
        return embed

    async def query_vector(self, text: str) -> list[float] | None:
        """An embedding of ``text`` for memory recall, when a local embedding model is configured."""
        ref = self.settings.vault.embedding_model
        if not ref or self.router.locality(ref) != "local":
            return None
        try:
            vector = (await asyncio.wait_for(self.embedder(ref)([text[:2000]], "query"), 8))[0]
        except (ModelError, asyncio.TimeoutError, OSError, IndexError):
            return None
        return self.bank.normalise(vector)

    async def embed_memories(self) -> int:
        ref = self.settings.vault.embedding_model
        if not ref or self.router.locality(ref) != "local":
            return 0
        pending = self.bank.missing_vectors()
        if not pending:
            return 0
        try:
            vectors = await self.embedder(ref)([text for _, text in pending], "document")
        except (ModelError, OSError):
            return 0
        self.bank.store_vectors([(memory_id, self.bank.normalise(v)) for (memory_id, _), v in zip(pending, vectors)])
        return len(pending)

    # -- overview ---------------------------------------------------------------------------
    def status(self) -> dict:
        ok, reason = self.router.availability(self.settings.active_model)
        vault = self.vault
        return {
            "version": __version__, "uptime": round(time.time() - self.started), "pid": os.getpid(),
            "active_model": self.settings.active_model, "active_model_ok": ok, "active_model_problem": reason,
            "active_locality": self.router.locality(self.settings.active_model),
            "vault": {"root": str(vault.root) if vault else None, "ok": vault is not None,
                      "folders": vault.folders() if vault else [], "writable": bool(vault and vault.writable),
                      "problems": self.folder_problems, "error": self.vault_error},
            "memory": self.bank.stats(), "store": self.store.stats(),
            "mcp": [{"name": s["name"], "state": s["state"], "tools": len(s["tools"])} for s in self.mcp.status()],
            "paths": {"config": str(self.paths.config_dir), "data": str(self.paths.data_dir),
                      "journal": str(self.paths.journal_file)},
            "approvals": len(self.approvals.pending), "runs": [r.public() for r in self.runs.values() if not r.done],
            "privacy": {"problems": self.privacy_problems},
        }
