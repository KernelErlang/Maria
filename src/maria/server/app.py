"""The local web server: Maria's interface and a JSON + SSE API.

Security model (a local app that must not be puppeteered by web pages):

* binds to 127.0.0.1 by default; LAN access is an explicit opt-in;
* the Host header must name this server (defeats DNS rebinding);
* the API needs the per-installation token, from an HttpOnly SameSite=Strict
  cookie set when the page is opened with ``?token=…``, or an ``X-Maria-Token``
  header; state-changing calls also need an ``X-Maria`` header, which a
  cross-origin form or ``fetch`` cannot send without a (refused) preflight;
* no CORS headers are ever sent; pages get a strict Content-Security-Policy.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
import hmac
from http.cookies import SimpleCookie
import io
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import time
from typing import Any, Literal
from urllib.parse import quote, urlsplit
import zipfile

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from maria import __version__
from maria.agent.runner import TurnRequest, compact_conversation, maybe_reflect
from maria.attachments import AttachmentError, prepare
from maria.config import ConfigError, ProviderSettings, save_settings
from maria.core import Maria
from maria.llm.client import ModelError
from maria.llm.providers import PRESETS_BY_ID
from maria.mcp.catalog import BY_ID as CATALOG_BY_ID, CATALOG, build_config
from maria.memory.bank import MemoryRejected
from maria.memory.store import MEMORY_KINDS, plain_text
from maria.persona import INTENSITY_NAMES, greeting
from maria.rituals import ScheduleError, describe as describe_schedule
from maria.vault.retrieval import RetrievalError
from maria.vault.vault import VaultError
from maria.agent.context import supports_vision
from maria.office import MADE_TYPES
from maria.server.phone import PhoneAccess, qr_data_uri

STATIC = Path(__file__).resolve().parent.parent / "static"
CSP = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; connect-src 'self'; font-src 'self'; worker-src 'self'; manifest-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")


class Guard:
    """Pure ASGI middleware (keeps streaming responses intact)."""

    def __init__(self, app, *, token: str, hosts: set[str] | None, cookie: str):
        self.app = app
        self.token = token
        self.hosts = hosts
        self.cookie = cookie

    @property
    def state(self):
        """The guarded app's state, so the launcher can hand it hooks such as ``rest``."""
        return self.app.state

    def authorised(self, headers: dict[str, str]) -> bool:
        supplied = headers.get("x-maria-token", "")
        if not supplied and headers.get("cookie"):
            jar = SimpleCookie()
            try:
                jar.load(headers["cookie"])
            except Exception:
                jar = SimpleCookie()
            if self.cookie in jar:
                supplied = jar[self.cookie].value
        return bool(supplied) and hmac.compare_digest(supplied, self.token)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        host = headers.get("host", "").lower()
        if self.hosts is not None and host not in self.hosts:
            return await _plain(send, 421, "This Maria server does not answer to that host name.")
        path = scope.get("path", "")
        if path.startswith("/api/") and path != "/api/ping":
            if not self.authorised(headers):
                return await _plain(send, 401, '{"detail": "Maria does not recognise you. Open her from the maria command."}',
                                    "application/json")
            if scope.get("method", "GET") not in {"GET", "HEAD"}:
                if headers.get("x-maria") != "1" and "x-maria-token" not in headers:
                    return await _plain(send, 403, '{"detail": "Missing X-Maria header."}', "application/json")
                origin = headers.get("origin")
                if origin and origin != "null" and self.hosts is not None and urlsplit(origin).netloc.lower() not in self.hosts:
                    return await _plain(send, 403, '{"detail": "Cross-origin requests are refused."}', "application/json")

        async def send_secure(message):
            if message["type"] == "http.response.start":
                extra = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"),
                         (b"x-frame-options", b"DENY"), (b"cross-origin-opener-policy", b"same-origin"),
                         (b"cross-origin-resource-policy", b"same-origin"),
                         (b"permissions-policy", b"camera=(), geolocation=(), microphone=(self)")]
                if path.startswith("/api/"):
                    extra.append((b"cache-control", b"no-store"))
                elif path.startswith("/static/") and path != "/static/offline.html":
                    # ES modules import one another without version stamps: always revalidate (cheap 304s)
                    # so an upgraded Maria never runs half old, half new scripts.
                    extra.append((b"cache-control", b"no-cache"))
                message = {**message, "headers": list(message.get("headers", [])) + extra}
            await send(message)

        await self.app(scope, receive, send_secure)


async def _plain(send, status: int, body: str, kind: str = "text/plain; charset=utf-8") -> None:
    data = body.encode("utf-8")
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", kind.encode()), (b"content-length", str(len(data)).encode()),
                            (b"cache-control", b"no-store")]})
    await send({"type": "http.response.body", "body": data})


# -- request bodies ------------------------------------------------------------------
class ChatBody(BaseModel):
    conversation_id: str | None = None
    text: str = Field("", max_length=400_000)
    attachments: list[str] = Field(default_factory=list, max_length=12)
    parent_id: str | None = None
    regenerate: str | None = None
    model: str | None = None
    mode: Literal["normal", "ask", "notes", "web", "divide"] = "normal"
    veil: Literal["open", "ask", "veiled"] | None = None
    dream: bool = False


class ConversationBody(BaseModel):
    veil: Literal["open", "ask", "veiled"] | None = None
    dream: bool = False
    model: str = ""
    title: str = Field("", max_length=200)


class ConversationPatch(BaseModel):
    title: str | None = Field(None, max_length=200)
    pinned: bool | None = None
    archived: bool | None = None
    veil: Literal["open", "ask", "veiled"] | None = None
    model: str | None = Field(None, max_length=300)
    tags: list[str] | None = None


class MemoryBody(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    kind: str = "fact"
    importance: float = Field(0.75, ge=0, le=1)
    pinned: bool = False


class MemoryPatch(BaseModel):
    text: str | None = Field(None, max_length=400)
    kind: str | None = None
    importance: float | None = Field(None, ge=0, le=1)
    pinned: bool | None = None
    status: Literal["active", "archived", "pending"] | None = None


class ProviderBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    base_url: str = Field(min_length=4, max_length=500)
    kind: Literal["openai", "ollama"] = "openai"
    locality: Literal["auto", "local", "cloud"] = "auto"
    key: str | None = Field(None, max_length=4096)
    models: list[str] = Field(default_factory=list)


class PromptBody(BaseModel):
    id: str | None = None
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=20000)
    tags: list[str] = Field(default_factory=list)


class RitualBody(BaseModel):
    id: str | None = None
    title: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=8000)
    schedule: str = Field("daily@09:00", max_length=60)
    enabled: bool = True
    model: str = ""


def create_app(maria: Maria, *, token: str, port: int = 7777, hosts: set[str] | None = None,
               manage_lifecycle: bool = True, lan: bool = False) -> FastAPI:
    """Her guarded application. ``lan``: also answer on the home network from the start (`maria serve --lan`), as
    the saved setting `server.allow_lan` does; either way the Workshop can turn it on and off while she runs."""
    cookie = f"maria_{port}"
    secret = {"token": token}               # one place, so a new link (a new token) takes effect at once
    hosts = set(hosts) if hosts is not None else None
    phone: dict[str, PhoneAccess] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if manage_lifecycle:
            await maria.start()
        if lan or maria.settings.server.allow_lan:
            await phone["access"].start()
        yield
        await phone["access"].stop()
        if manage_lifecycle:
            await maria.close()

    api = FastAPI(title="Maria", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)

    def fail(status: int, detail: str):
        raise HTTPException(status_code=status, detail=detail)

    @api.exception_handler(ValidationError)
    async def _validation(_: Request, exc: ValidationError):
        return JSONResponse({"detail": "; ".join(e["msg"] for e in exc.errors()[:3])}, status_code=422)

    for error_type in (VaultError, MemoryRejected, ScheduleError, ConfigError, AttachmentError, RetrievalError):
        api.add_exception_handler(error_type, lambda request, exc: JSONResponse({"detail": str(exc)}, status_code=400))

    # -- pages ----------------------------------------------------------------------------
    def page(name: str, status: int = 200, **values: str) -> HTMLResponse:
        html = (STATIC / name).read_text(encoding="utf-8")
        for key, value in {"VERSION": __version__, **values}.items():
            html = html.replace("{{" + key + "}}", value)
        return HTMLResponse(html, status_code=status, headers={"content-security-policy": CSP,
                                                               "cache-control": "no-store"})

    @api.get("/", include_in_schema=False)
    async def index(request: Request, token: str | None = None):
        if token is not None:
            if hmac.compare_digest(token, maria_token()):
                response = RedirectResponse("/", status_code=303)
                response.set_cookie(cookie, maria_token(), max_age=31536000, httponly=True, samesite="strict", path="/")
                return response
            return page("locked.html", 401)
        if not Guard(None, token=maria_token(), hosts=None, cookie=cookie).authorised(
                {k.lower(): v for k, v in request.headers.items()}):
            return page("locked.html", 401)
        return page("index.html", TOKEN=maria_token())

    def maria_token() -> str:
        return secret["token"]

    @api.get("/sw.js", include_in_schema=False)
    async def service_worker():
        return FileResponse(STATIC / "sw.js", media_type="text/javascript",
                            headers={"cache-control": "no-cache", "service-worker-allowed": "/"})

    @api.get("/manifest.webmanifest", include_in_schema=False)
    async def manifest():
        return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

    @api.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        return FileResponse(STATIC / "art" / "icon.svg", media_type="image/svg+xml")

    api.mount("/static", StaticFiles(directory=STATIC), name="static")

    # -- status ----------------------------------------------------------------------------
    @api.get("/api/ping")
    async def ping():
        return {"maria": True, "version": __version__}

    def conversation_list(query: str | None = None, archived: bool | None = False, limit: int = 300) -> list[dict]:
        return maria.store.list_conversations(archived=archived, query=query or None, limit=limit)

    def ritual_list() -> list[dict]:
        out = []
        for ritual in maria.store.list_rituals():
            try:
                ritual["description"] = describe_schedule(ritual["schedule"])
            except ScheduleError:
                ritual["description"] = ritual["schedule"]
            out.append(ritual)
        return out

    @api.get("/api/bootstrap")
    async def bootstrap():
        settings = maria.settings
        return {
            "version": __version__, "settings": maria.public_settings(), "status": maria.status(),
            "conversations": conversation_list(), "greeting": greeting(settings.persona.address_as or settings.user_name),
            "intensity_names": INTENSITY_NAMES, "memory_kinds": MEMORY_KINDS, "catalog": CATALOG,
            "prompts": maria.store.list_prompts(), "rituals": ritual_list(), "mcp": maria.mcp.status(),
            "approvals": maria.approvals.list(), "models": model_list(),
        }

    @api.get("/api/status")
    async def status():
        return maria.status()

    @api.post("/api/rest")
    async def rest():
        """Stop the server (the window's "Let her rest"), for launches that have no terminal to press Ctrl+C in."""
        stop = getattr(api.state, "rest", None)
        if stop is None:
            fail(409, "This Maria was not started by the maria command, so she cannot stop herself.")
        asyncio.get_running_loop().call_later(0.4, stop)       # let this answer reach the window first
        return {"resting": True}

    @api.get("/api/greeting")
    async def get_greeting():
        settings = maria.settings
        return {"text": greeting(settings.persona.address_as or settings.user_name)}

    @api.get("/api/doctor")
    async def doctor():
        from maria.doctor import diagnose
        return {"checks": await diagnose(maria)}

    # -- settings ----------------------------------------------------------------------------
    @api.get("/api/settings")
    async def get_settings():
        return maria.public_settings()

    @api.patch("/api/settings")
    async def patch_settings(patch: dict = Body(...)):
        for forbidden in ("providers", "version"):
            patch.pop(forbidden, None)
        try:
            maria.update_settings(patch)
        except ValidationError as exc:
            fail(422, "; ".join(".".join(map(str, e["loc"])) + ": " + e["msg"] for e in exc.errors()[:4]))
        return maria.public_settings()

    # -- vessels (providers and models) ---------------------------------------------------
    def model_list() -> list[dict]:
        settings = maria.settings
        out = []
        for provider in settings.providers:
            preset = PRESETS_BY_ID.get(provider.id)
            names = list(provider.models) or list(preset.suggested if preset else ())
            for model in names:
                ref = f"{provider.id}/{model}"
                ok, reason = maria.router.availability(ref)
                info = provider.model_info.get(model, {})
                out.append({"ref": ref, "provider": provider.id, "provider_name": provider.name, "model": model,
                            "locality": provider.effective_locality(), "available": ok, "reason": reason,
                            "context": maria.router.context_window(ref), "info": info,
                            "vision": supports_vision(model, info),
                            "suggested": model not in provider.models, "enabled": provider.enabled,
                            # A local server's list counts once it has been asked; until then the names are guesses.
                            "listed": bool(provider.discovered_at) or provider.custom
                            or provider.effective_locality() != "local"})
        return out

    @api.get("/api/models")
    async def models():
        settings = maria.settings
        return {"models": model_list(), "active": settings.active_model, "utility": settings.utility_model,
                "routes": settings.routes, "routing": settings.routing}

    def persist_settings() -> None:
        save_settings(maria.paths, maria.settings)

    @api.post("/api/providers/discover")
    async def discover():
        found = await maria.router.discover_local()
        persist_settings()
        return {"found": found, "models": model_list()}

    @api.get("/api/divide/suggest")
    async def divide_suggest():
        """Tiers for dividing tasks, chosen from the vessels that are ready now (not saved until the user agrees)."""
        from maria.agent.divide import suggest_tiers
        from maria.llm.providers import PRESETS_BY_ID
        settings = maria.settings
        tiers = suggest_tiers(settings.providers, available=lambda ref: maria.router.availability(ref)[0],
                              active=settings.active_model,
                              suggested=lambda pid: PRESETS_BY_ID[pid].suggested if pid in PRESETS_BY_ID else ())
        return {"tiers": tiers}

    @api.post("/api/providers/{provider_id}/refresh")
    async def refresh_provider(provider_id: str):
        try:
            models_found = await asyncio.wait_for(maria.router.refresh_models(provider_id), 30)
        except asyncio.TimeoutError:
            fail(504, "The provider did not answer within 30 seconds.")
        except ModelError as exc:
            fail(502, str(exc))
        persist_settings()
        return {"count": len(models_found), "models": model_list()}

    @api.post("/api/providers/{provider_id}/test")
    async def test_provider(provider_id: str):
        provider = maria.settings.provider(provider_id)
        if provider is None:
            fail(404, "Unknown provider.")
        started = time.perf_counter()
        try:
            found = await asyncio.wait_for(maria.router.client(provider).list_models(), 20)
        except asyncio.TimeoutError:
            return {"ok": False, "error": "No answer within 20 seconds."}
        except ModelError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": f"{exc.__class__.__name__}: {exc}"}
        return {"ok": True, "models": len(found), "ms": int((time.perf_counter() - started) * 1000)}

    @api.put("/api/providers/{provider_id}/key")
    async def set_key(provider_id: str, body: dict = Body(...)):
        provider = maria.settings.provider(provider_id)
        if provider is None:
            fail(404, "Unknown provider.")
        maria.secrets.set(provider_id, str(body.get("key", "")))
        _set_provider(provider_id, enabled=True)
        return {"ok": True, "settings": maria.public_settings()}

    @api.delete("/api/providers/{provider_id}/key")
    async def delete_key(provider_id: str):
        maria.secrets.delete(provider_id)
        return {"ok": True, "settings": maria.public_settings()}

    def _set_provider(provider_id: str, **changes: Any) -> None:
        providers = [p.model_dump(mode="json") for p in maria.settings.providers]
        for item in providers:
            if item["id"] == provider_id:
                item.update(changes)
        maria.update_settings({"providers": providers})

    @api.patch("/api/providers/{provider_id}")
    async def patch_provider(provider_id: str, body: dict = Body(...)):
        if maria.settings.provider(provider_id) is None:
            fail(404, "Unknown provider.")
        allowed = {k: v for k, v in body.items() if k in {"enabled", "base_url", "locality", "name", "models", "headers"}}
        try:
            _set_provider(provider_id, **allowed)
        except ValidationError as exc:
            fail(422, exc.errors()[0]["msg"])
        return maria.public_settings()

    @api.post("/api/providers")
    async def add_provider(body: ProviderBody):
        slug = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")[:30] or "custom"
        existing = {p.id for p in maria.settings.providers}
        provider_id, n = slug, 2
        while provider_id in existing:
            provider_id = f"{slug}-{n}"
            n += 1
        try:
            provider = ProviderSettings(id=provider_id, name=body.name, kind=body.kind, base_url=body.base_url,
                                        locality=body.locality, custom=True, models=body.models)
        except ValidationError as exc:
            fail(422, exc.errors()[0]["msg"])
        maria.update_settings({"providers": [*(p.model_dump(mode="json") for p in maria.settings.providers),
                                             provider.model_dump(mode="json")]})
        if body.key:
            maria.secrets.set(provider_id, body.key)
        return {"id": provider_id, "settings": maria.public_settings()}

    @api.delete("/api/providers/{provider_id}")
    async def remove_provider(provider_id: str):
        provider = maria.settings.provider(provider_id)
        if provider is None or not provider.custom:
            fail(400, "Only providers you added can be removed; built-in ones can be disabled.")
        maria.update_settings({"providers": [p.model_dump(mode="json") for p in maria.settings.providers
                                             if p.id != provider_id]})
        maria.secrets.delete(provider_id)
        return maria.public_settings()

    # -- conversations ------------------------------------------------------------------------
    @api.get("/api/conversations")
    async def conversations(q: str | None = None, archived: bool = False):
        return {"conversations": conversation_list(q, archived)}

    @api.post("/api/conversations")
    async def create_conversation(body: ConversationBody):
        return maria.new_conversation(veil=body.veil, dream=body.dream, model=body.model, title=body.title)

    def load_conversation(conversation_id: str) -> tuple[Any, dict]:
        store = maria.store_for(conversation_id)
        conversation = store.get_conversation(conversation_id)
        if conversation is None:
            fail(404, "That conversation is gone.")
        return store, conversation

    @api.get("/api/conversations/{conversation_id}")
    async def get_conversation(conversation_id: str):
        store, conversation = load_conversation(conversation_id)
        run = maria.active_run(conversation_id)
        conversation["dream"] = conversation_id.startswith("dream-")
        return {"conversation": conversation, "messages": store.active_path(conversation_id),
                "run": run.public() if run else None}

    @api.patch("/api/conversations/{conversation_id}")
    async def patch_conversation(conversation_id: str, body: ConversationPatch):
        store, _ = load_conversation(conversation_id)
        changes = body.model_dump(exclude_none=True)
        updated = store.update_conversation(conversation_id, **changes)
        maria.bus.publish("conversation", {"id": conversation_id, **changes})
        return updated

    @api.delete("/api/conversations/{conversation_id}")
    async def delete_conversation(conversation_id: str):
        store, _ = load_conversation(conversation_id)
        run = maria.active_run(conversation_id)
        if run:
            maria.cancel_run(run.id)
        store.delete_conversation(conversation_id)
        maria.bus.publish("conversation_deleted", {"id": conversation_id})
        return {"ok": True}

    @api.post("/api/conversations/{conversation_id}/branch")
    async def switch_branch(conversation_id: str, body: dict = Body(...)):
        store, _ = load_conversation(conversation_id)
        message = store.get_message(str(body.get("message_id", "")))
        if message is None or message["conversation_id"] != conversation_id:
            fail(404, "No such message.")
        leaf = store.deepest_leaf(conversation_id, message["id"])
        store.update_conversation(conversation_id, leaf_id=leaf)
        return {"messages": store.active_path(conversation_id, leaf_id=leaf)}

    @api.post("/api/conversations/{conversation_id}/compact")
    async def compact_now(conversation_id: str):
        load_conversation(conversation_id)
        return await compact_conversation(maria, conversation_id)

    @api.post("/api/conversations/{conversation_id}/reflect")
    async def reflect_now(conversation_id: str):
        if conversation_id.startswith("dream-"):
            fail(400, "Dreams are not remembered.")
        load_conversation(conversation_id)
        report = await maybe_reflect(maria, conversation_id, None, force=True)
        return report or {"added": 0, "reinforced": 0, "updated": 0, "archived": 0, "episode": None}

    @api.get("/api/conversations/{conversation_id}/export")
    async def export_conversation(conversation_id: str, format: Literal["md", "json"] = "md"):
        store, conversation = load_conversation(conversation_id)
        messages = store.active_path(conversation_id)
        title = conversation["title"] or "Conversation"
        safe = re.sub(r"[^\w -]+", "", title).strip().replace(" ", "-")[:60] or "conversation"
        if format == "json":
            payload = {"maria_export": 1, "version": __version__, "conversation": conversation,
                       "messages": [{k: m[k] for k in ("id", "parent_id", "role", "content", "meta", "created", "model")}
                                    for m in messages]}
            return Response(json.dumps(payload, ensure_ascii=False, indent=2), media_type="application/json",
                            headers={"content-disposition": f'attachment; filename="{safe}.json"'})
        lines = [f"# {title}", "", f"*Kept by Maria · exported {datetime.now().strftime('%Y-%m-%d %H:%M')}*", ""]
        for message in messages:
            when = datetime.fromtimestamp(message["created"]).strftime("%Y-%m-%d %H:%M")
            who = "You" if message["role"] == "user" else f"Maria ({message['model'] or 'local'})"
            lines += [f"## {who} · {when}", "", plain_text(message["content"]).strip(), ""]
            sources = (message.get("meta") or {}).get("sources") or []
            if sources:
                lines.append("Sources: " + "; ".join(s.get("url") or s.get("path") or s.get("title", "") for s in sources))
                lines.append("")
        return Response("\n".join(lines), media_type="text/markdown; charset=utf-8",
                        headers={"content-disposition": f'attachment; filename="{safe}.md"'})

    @api.post("/api/conversations/import")
    async def import_conversation(payload: dict = Body(...)):
        if payload.get("maria_export") != 1 or not isinstance(payload.get("messages"), list):
            fail(400, "That is not a Maria conversation export.")
        source = payload.get("conversation") or {}
        conversation = maria.new_conversation(veil=source.get("veil") if source.get("veil") in {"open", "ask", "veiled"}
                                              else None, title=str(source.get("title") or "Imported")[:200])
        mapping: dict[str, str] = {}
        for item in payload["messages"][:5000]:
            if item.get("role") not in {"user", "assistant"}:
                continue
            added = maria.store.add_message(conversation["id"], item["role"], item.get("content", ""),
                                            parent_id=mapping.get(item.get("parent_id")),
                                            meta=item.get("meta") if isinstance(item.get("meta"), dict) else {},
                                            model=str(item.get("model") or ""))
            mapping[str(item.get("id"))] = added["id"]
        return maria.store.get_conversation(conversation["id"])

    # -- messages --------------------------------------------------------------------------------
    def load_message(message_id: str) -> tuple[Any, dict]:
        for store in (maria.store, maria.dream_store):
            message = store.get_message(message_id)
            if message:
                return store, message
        fail(404, "No such message.")

    @api.patch("/api/messages/{message_id}")
    async def patch_message(message_id: str, body: dict = Body(...)):
        store, message = load_message(message_id)
        content = body.get("content")
        if content is not None and (not isinstance(content, str) or message["role"] != "assistant"):
            fail(400, "Only Maria's answers can be corrected in place; edit your own message to branch instead.")
        updated = store.update_message(message_id, content=content, pinned=body.get("pinned"),
                                       meta={"edited": True} if content is not None else None)
        return updated

    @api.delete("/api/messages/{message_id}")
    async def delete_message(message_id: str):
        store, message = load_message(message_id)
        removed = store.delete_message(message_id)
        return {"removed": removed, "messages": store.active_path(message["conversation_id"])}

    # -- chat ----------------------------------------------------------------------------------------
    @api.post("/api/chat")
    async def chat(body: ChatBody):
        conversation_id = body.conversation_id
        if conversation_id is None:
            conversation_id = maria.new_conversation(veil=body.veil, dream=body.dream)["id"]
        store, _ = load_conversation(conversation_id)
        if maria.active_run(conversation_id):
            fail(409, "Maria is still answering in this conversation; stop her first or wait.")
        attachments = []
        for attachment_id in body.attachments:
            item = store.get_attachment(attachment_id)
            if item is None:
                fail(400, "An attachment is missing; attach it again.")
            attachments.append({"id": item["id"], "name": item["name"], "mime": item["mime"], "size": item["size"]})
        run = maria.start_run(TurnRequest(conversation_id, text=body.text, attachments=attachments,
                                          parent_id=body.parent_id, regenerate=body.regenerate,
                                          model=body.model or None, mode=body.mode))
        return {"run_id": run.id, "conversation_id": conversation_id}

    def sse(data: dict) -> bytes:
        return ("data: " + json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str) + "\n\n").encode()

    @api.get("/api/runs/{run_id}/events")
    async def run_events(run_id: str, after: int = 0):
        run = maria.runs.get(run_id)
        if run is None:
            fail(404, "That answer is no longer being tracked.")

        async def stream():
            index = max(0, after)
            yield b"retry: 2000\n\n"
            while True:
                while index < len(run.events):
                    yield sse(run.events[index])
                    index += 1
                if run.done:
                    yield sse({"type": "done", "status": run.status, "seq": index})
                    return
                if not await run.wait_for_more(index, 15):
                    yield b": keep-alive\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"cache-control": "no-store", "x-accel-buffering": "no"})

    @api.post("/api/runs/{run_id}/cancel")
    async def cancel(run_id: str):
        return {"cancelled": maria.cancel_run(run_id)}

    @api.get("/api/approvals")
    async def approvals():
        return {"approvals": maria.approvals.list()}

    @api.post("/api/approvals/{approval_id}")
    async def decide(approval_id: str, body: dict = Body(...)):
        try:
            resolved = maria.approvals.resolve(approval_id, str(body.get("decision", "deny")))
        except ValueError as exc:
            fail(400, str(exc))
        if not resolved:
            fail(404, "That question was already answered or has expired.")
        return {"ok": True}

    @api.get("/api/events")
    async def events():
        async def stream():
            queue = maria.bus.open()
            try:
                yield b"retry: 3000\n\n"
                yield sse({"event": "hello", "data": {"version": __version__}})
                while True:
                    try:
                        message = await asyncio.wait_for(queue.get(), 20)
                    except asyncio.TimeoutError:
                        yield b": keep-alive\n\n"
                        continue
                    yield sse(message)
            finally:
                maria.bus.close(queue)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"cache-control": "no-store", "x-accel-buffering": "no"})

    # -- attachments ---------------------------------------------------------------------------------
    @api.post("/api/attachments")
    async def upload(request: Request, name: str, conversation_id: str | None = None):
        data = await request.body()
        clean, mime, text = prepare(name, request.headers.get("content-type"), data)
        store = maria.store_for(conversation_id or "")
        item = store.add_attachment(clean, mime, data, text)
        item["text_chars"] = len(text)
        return item

    @api.get("/api/attachments/{attachment_id}")
    async def get_attachment(attachment_id: str):
        for store in (maria.store, maria.dream_store):
            item = store.get_attachment(attachment_id)
            if item:
                document = item["mime"] in MADE_TYPES
                kind = item["mime"] if (item["mime"].startswith("image/") or document) else "application/octet-stream"
                ascii_name = re.sub(r'[^A-Za-z0-9 ._()-]', "_", item["name"])[:120] or "file"
                disposition = (f'{"attachment" if document else "inline"}; filename="{ascii_name}"; '
                               f"filename*=UTF-8''{quote(item['name'])}")
                return Response(item["data"], media_type=kind,
                                headers={"content-disposition": disposition, "cache-control": "private, max-age=86400"})
        fail(404, "No such attachment.")

    # -- memory (the journal) ------------------------------------------------------------------------------
    @api.get("/api/memories")
    async def memories(status: str = "active", kind: str | None = None, q: str | None = None):
        chosen = None if status == "all" else status
        return {"memories": maria.store.list_memories(status=chosen, kind=kind or None, query=q or None, limit=3000),
                "stats": maria.bank.stats()}

    @api.post("/api/memories")
    async def add_memory(body: MemoryBody):
        memory, created = maria.bank.remember(body.text, kind=body.kind, importance=body.importance, source="user",
                                              pinned=body.pinned)
        return {"memory": memory, "created": created}

    @api.patch("/api/memories/{memory_id}")
    async def edit_memory(memory_id: str, body: MemoryPatch):
        return maria.bank.edit(memory_id, **body.model_dump(exclude_none=True))

    @api.delete("/api/memories/{memory_id}")
    async def forget_memory(memory_id: str, hard: bool = False):
        if not maria.bank.forget(memory_id, hard=hard):
            fail(404, "No such memory.")
        return {"ok": True}

    @api.get("/api/memory/journal")
    async def journal():
        maria.bank.sync_journal()
        return {"text": maria.bank.render_journal(), "path": str(maria.paths.journal_file),
                "stats": maria.bank.stats()}

    @api.put("/api/memory/journal")
    async def write_journal(body: dict = Body(...)):
        text = body.get("text")
        if not isinstance(text, str) or len(text) > 2_000_000:
            fail(400, "The journal must be text under 2 MB.")
        report = maria.bank.import_journal(text)
        if report.get("error"):
            fail(400, report["error"])
        return report

    @api.get("/api/memory/export")
    async def export_memories():
        payload = {"maria_memories": 1, "version": __version__,
                   "memories": maria.store.list_memories(status=None, limit=100000)}
        return Response(json.dumps(payload, ensure_ascii=False, indent=2), media_type="application/json",
                        headers={"content-disposition": 'attachment; filename="maria-memories.json"'})

    @api.post("/api/memory/import")
    async def import_memories(payload: dict = Body(...)):
        items = payload.get("memories") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            fail(400, "Expected {\"memories\": [...]} as exported by Maria.")
        added = reinforced = rejected = 0
        for item in items[:20000]:
            try:
                _, created = maria.bank.remember(str(item.get("text", "")), kind=str(item.get("kind", "fact")),
                                                 importance=float(item.get("importance", 0.7)), source="import",
                                                 pinned=bool(item.get("pinned")),
                                                 status=item.get("status") if item.get("status") in {"active", "archived"}
                                                 else "active")
                added += created
                reinforced += not created
            except (MemoryRejected, TypeError, ValueError, AttributeError):
                rejected += 1
        return {"added": added, "reinforced": reinforced, "rejected": rejected}

    @api.post("/api/memory/maintenance")
    async def memory_maintenance():
        settings = maria.settings.memory
        budget = maria.store.enforce_memory_budget(settings.max_active, settings.max_archived)
        pruned = maria.store.prune_transcripts(settings.transcript_retention_days)
        return {**budget, "pruned_messages": pruned, **maria.store.maintenance()}

    @api.get("/api/search")
    async def search(q: str):
        query = q.strip()
        if not query:
            return {"messages": [], "memories": [], "conversations": []}
        return {"messages": maria.store.search_messages(query, limit=30),
                "memories": maria.store.search_memories(query, limit=10),
                "conversations": conversation_list(query, archived=None, limit=20)}

    # -- the archive (notes) ----------------------------------------------------------------------------------
    def need_vault():
        vault = maria.vault
        if vault is None:
            fail(400, maria.vault_error or "No folder is granted. Grant one in the Archive (Folders).")
        return vault

    def grant_status() -> list[dict]:
        """Every folder the user granted, as settings hold it, with what became of it."""
        from maria.config import _same_path
        vault = maria.vault
        loaded = vault.vaults if vault else []
        out = []
        for grant in maria.settings.vault.folders:
            folder = next((v for v in loaded if _same_path(str(v.root), grant.path)), None)
            problem = next((p["error"] for p in maria.folder_problems if p["path"] == grant.path), "")
            out.append({"path": grant.path, "access": grant.access, "label": grant.label,
                        "name": folder.label if folder else (grant.label or ""), "ok": folder is not None,
                        "writable": bool(folder and folder.writable),
                        "disk_writable": bool(folder and folder.disk_writable), "error": problem})
        return out

    @api.get("/api/notes/tree")
    async def notes_tree():
        vault = maria.vault
        if vault is None:
            return {"connected": False, "error": maria.vault_error, "tree": [], "folders": [],
                    "problems": maria.folder_problems, "grants": grant_status()}
        tree = await asyncio.to_thread(vault.tree)
        return {"connected": True, "root": str(vault.root), "tree": tree, "listing": vault.last_listing,
                "single": vault.single, "folders": vault.folders(), "writable": vault.writable,
                "problems": maria.folder_problems, "grants": grant_status()}

    @api.get("/api/notes/read")
    async def notes_read(path: str):
        vault = need_vault()
        return {**vault.read(path), **vault.access_of(path)}

    @api.get("/api/notes/search")
    async def notes_search(q: str):
        vault = need_vault()
        results = await asyncio.to_thread(vault.search, q, max_results=30)
        return {"results": results, "info": vault.last_search}

    @api.post("/api/notes/save")
    async def notes_save(body: dict = Body(...)):
        vault = need_vault()
        path, content = str(body.get("path", "")), body.get("content")
        if not isinstance(content, str):
            fail(400, "Content must be text.")
        access = vault.access_of(path)
        if not access["writable"]:
            fail(403, access["note"])               # a read-only folder is never written, from any door
        try:
            proposal = vault.propose_edit(path, "rewrite", content)
        except VaultError as exc:
            if not re.search(r"No such note|folder does not exist", str(exc)):
                raise
            proposal = vault.propose_create(path, content)
        result = vault.commit(proposal)
        maria.notes_changed()
        return result

    @api.post("/api/notes/index/rebuild")
    async def rebuild_index():
        index = maria.note_index()
        if index is None:
            fail(400, maria.vault_error or "No folder is granted.")
        result = await index.rebuild()
        return {**result, "notice": maria.index_notice} if maria.index_notice else result

    @api.delete("/api/notes/index")
    async def clear_index():
        index = maria.note_index()
        if index is None:
            fail(400, "No folder is granted.")
        index.clear()
        return {"ok": True}

    # -- incantations (prompt library) ----------------------------------------------------------------------
    @api.get("/api/prompts")
    async def prompts():
        return {"prompts": maria.store.list_prompts()}

    @api.post("/api/prompts")
    async def save_prompt(body: PromptBody):
        return maria.store.save_prompt(body.title, body.body, body.tags[:12], body.id)

    @api.post("/api/prompts/{prompt_id}/use")
    async def use_prompt(prompt_id: str):
        maria.store.use_prompt(prompt_id)
        return {"ok": True}

    @api.delete("/api/prompts/{prompt_id}")
    async def delete_prompt(prompt_id: str):
        maria.store.delete_prompt(prompt_id)
        return {"ok": True}

    # -- rituals ------------------------------------------------------------------------------------------------
    @api.get("/api/rituals")
    async def rituals():
        return {"rituals": ritual_list()}

    @api.post("/api/rituals")
    async def save_ritual(body: RitualBody):
        saved = maria.rituals.save(body.model_dump(exclude_none=True))
        return saved

    @api.post("/api/rituals/{ritual_id}/run")
    async def run_ritual(ritual_id: str):
        if maria.store.get_ritual(ritual_id) is None:
            fail(404, "No such ritual.")
        maria.spawn(maria.rituals.perform(ritual_id))
        return {"ok": True}

    @api.delete("/api/rituals/{ritual_id}")
    async def delete_ritual(ritual_id: str):
        maria.store.delete_ritual(ritual_id)
        return {"ok": True}

    # -- covenants (MCP) ------------------------------------------------------------------------------------------
    @api.get("/api/mcp")
    async def mcp_status():
        return {"servers": maria.mcp.status(), "catalog": CATALOG, "config": maria.mcp.raw_config(),
                "permissions": maria.settings.tools.permissions, "default": maria.settings.tools.mcp_default,
                "runtimes": {"npx": bool(shutil.which("npx")), "uvx": bool(shutil.which("uvx"))}}

    @api.post("/api/mcp/catalog/{entry_id}")
    async def add_from_catalog(entry_id: str, body: dict = Body(default={})):
        entry = CATALOG_BY_ID.get(entry_id)
        if entry is None:
            fail(404, "Unknown covenant.")
        values = {k: str(v) for k, v in (body.get("values") or {}).items()}
        for item in entry.get("inputs", []):
            if item["kind"] == "secret":
                secret = values.pop(item["key"], "").strip()
                if secret:
                    maria.secrets.set("env:" + item["key"], secret)
                elif not maria.mcp_secret(item["key"]):
                    fail(400, f"{item['label']} is required.")
        try:
            name, config = build_config(entry_id, values)
        except ValueError as exc:
            fail(400, str(exc))
        name = str(body.get("name") or name)
        maria.mcp.upsert(name, config)
        maria.spawn(maria.mcp.restart(name))
        return {"name": name, "servers": maria.mcp.status()}

    @api.put("/api/mcp/servers/{name}")
    async def upsert_server(name: str, config: dict = Body(...)):
        try:
            maria.mcp.upsert(name, config)
        except ValueError as exc:
            fail(400, str(exc))
        maria.spawn(maria.mcp.restart(name))
        return {"servers": maria.mcp.status()}

    @api.post("/api/mcp/servers/{name}/{action}")
    async def server_action(name: str, action: Literal["start", "stop", "restart", "enable", "disable"]):
        if name not in maria.mcp.servers:
            fail(404, "No such covenant.")
        if action in {"enable", "disable"}:
            config = dict(maria.mcp.servers[name].config)
            config["disabled"] = action == "disable"
            maria.mcp.upsert(name, config)
            action = "restart" if action == "enable" else "stop"
        if action == "stop":
            await maria.mcp.stop(name)
        else:
            maria.spawn(maria.mcp.restart(name))
        return {"servers": maria.mcp.status()}

    @api.delete("/api/mcp/servers/{name}")
    async def remove_server(name: str):
        await maria.mcp.remove(name)
        return {"servers": maria.mcp.status()}

    @api.put("/api/mcp/config")
    async def replace_mcp_config(body: dict = Body(...)):
        try:
            await maria.mcp.stop_all()
            maria.mcp.replace_config(str(body.get("text", "")))
        except (ValueError, json.JSONDecodeError) as exc:
            fail(400, f"Invalid configuration: {exc}")
        maria.spawn(maria.mcp.start_all())
        return {"servers": maria.mcp.status(), "config": maria.mcp.raw_config()}

    @api.patch("/api/mcp/permissions")
    async def mcp_permissions(body: dict = Body(...)):
        permissions = dict(maria.settings.tools.permissions)
        for key, level in body.items():
            if level in {None, "", "default"}:
                permissions.pop(key, None)
            elif level in {"allow", "ask", "deny"}:
                permissions[str(key)[:120]] = level
            else:
                fail(400, "Permission must be allow, ask, deny or default.")
        maria.update_settings({"tools": {"permissions": permissions}})
        return {"permissions": permissions}

    # -- privacy -----------------------------------------------------------------------------------------------------
    @api.get("/api/privacy/consents")
    async def consents():
        return {"consents": maria.store.list_consents()}

    @api.delete("/api/privacy/consents")
    async def revoke(provider_id: str | None = None):
        maria.store.revoke_consents(provider_id)
        maria.dream_store.revoke_consents(provider_id)
        return {"consents": maria.store.list_consents()}

    # -- phone access --------------------------------------------------------------------------------------------------
    def phone_status() -> dict:
        access = phone["access"]
        links = access.links(maria_token())
        return {"on": access.on, "saved": maria.settings.server.allow_lan, "port": port, "links": links,
                "qr": qr_data_uri(links[0]["url"]) if links else None, "problems": access.problems}

    @api.get("/api/phone")
    async def phone_get():
        return phone_status()

    @api.put("/api/phone")
    async def phone_put(body: dict = Body(...)):
        on = body.get("on")
        if not isinstance(on, bool):
            fail(400, "Say on: true or on: false.")
        if on:
            await phone["access"].start()
        else:
            await phone["access"].stop()
        maria.settings.server.allow_lan = on and phone["access"].on
        persist_settings()
        return phone_status()

    @api.post("/api/phone/new-link")
    async def phone_new_link():
        """Forge a new token: every phone and other window must be opened again with the new link."""
        from maria.server.launch import load_token
        fresh = await asyncio.to_thread(load_token, maria.paths, rotate=True)
        secret["token"] = fresh
        guarded.token = fresh
        response = JSONResponse(phone_status())
        response.set_cookie(cookie, fresh, max_age=31536000, httponly=True, samesite="strict", path="/")
        return response

    # -- backup ----------------------------------------------------------------------------------------------------------
    @api.get("/api/backup")
    async def backup():
        data = await asyncio.to_thread(make_backup, maria)
        stamp = datetime.now().strftime("%Y%m%d-%H%M")
        return Response(data, media_type="application/zip",
                        headers={"content-disposition": f'attachment; filename="maria-backup-{stamp}.zip"'})

    guarded = Guard(api, token=token, hosts=hosts, cookie=cookie)
    phone["access"] = PhoneAccess(guarded, port=port, hosts=hosts)     # the phone gets the guarded app, never `api`
    api.state.phone = phone["access"]
    return guarded


def make_backup(maria: Maria) -> bytes:
    """A zip of settings, covenants, the database (consistent copy) and the journal. API keys are never included."""
    buffer = io.BytesIO()
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "maria.db"
        source = sqlite3.connect(str(maria.paths.db_file))
        target = sqlite3.connect(str(copy))
        with target:
            source.backup(target)
        source.close()
        target.close()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("README.txt", "Maria backup. Restore with: maria restore <this zip>\n"
                                           "API keys (secrets.json) are deliberately not included.\n")
            for path, name in ((maria.paths.settings_file, "settings.json"), (maria.paths.mcp_file, "mcp.json"),
                               (maria.paths.journal_file, "MARIA_MEMORY.md")):
                if path.exists():
                    archive.write(path, name)
            archive.write(copy, "maria.db")
    return buffer.getvalue()

