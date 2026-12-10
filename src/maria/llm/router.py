"""Choosing a vessel: resolve model references, route by task, fall back on failure.

* A *model reference* is ``provider/model`` (``ollama/qwen3:8b``,
  ``openrouter/moonshotai/kimi-k2.6:free``).
* *Routes* (general, reasoning, agentic, vision, fast) are ordered fallback
  chains, like Kira's LiteLLM aliases but built in. When a free model is rate
  limited Maria moves to the next model *in the same route*, never across routes.
* *Locality* (local vs cloud) feeds the privacy veil: Maria never silently moves
  a veiled conversation from a local model to a cloud one.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Callable

import httpx

from maria.config import ProviderSettings, SecretStore, Settings
from maria.llm.client import BaseClient, DemoClient, ModelError, OllamaClient, OpenAICompatClient
from maria.llm.providers import LOCAL_PRESETS, PRESETS_BY_ID, split_ref

_CODE = re.compile(r"```|\b(def|class|function|const|let|import|return|async|await|SELECT|INSERT|regex|bug|stack ?trace|"
                   r"traceback|exception|compile|refactor|unit test|script|code|python|javascript|typescript|rust|golang|"
                   r"java|c\+\+|sql|bash|shell|dockerfile|api endpoint|json schema)\b", re.I)
_TOOLS = re.compile(r"\b(search (the )?web|look up|browse|fetch|open (the )?(page|url|link)|my notes|in my vault|"
                    r"read (the )?file|git|repository|commit|calendar|schedule|download)\b", re.I)
_REASON = re.compile(r"\b(prove|proof|derive|why|reason|step[- ]by[- ]step|analy[sz]e|compare|trade-?offs?|plan|"
                     r"strategy|math|equation|calculate|probability|logic|puzzle|optimi[sz]e|design|architecture|"
                     r"pros and cons|evaluate|critique)\b", re.I)
_SMALL_TALK = re.compile(r"^(hi|hello|hey|thanks|thank you|good (morning|evening|night|afternoon)|ok(ay)?|cool|nice|"
                         r"how are you|yo|sup)\b", re.I)


def classify_task(text: str, has_images: bool = False) -> str:
    """Pick a route from the request alone (cheap and predictable; no extra model call)."""
    if has_images:
        return "vision"
    text = text or ""
    if len(text) < 60 and _SMALL_TALK.search(text.strip()):
        return "fast"
    if _CODE.search(text) or _TOOLS.search(text):
        return "agentic"
    if _REASON.search(text) or len(text) > 700:
        return "reasoning"
    return "general"


class ModelRouter:
    def __init__(self, get_settings: Callable[[], Settings], secrets: SecretStore, *,
                 transport_factory: Callable[[ProviderSettings], httpx.AsyncBaseTransport | None] | None = None):
        self._settings = get_settings
        self.secrets = secrets
        self._clients: dict[str, tuple[tuple, BaseClient]] = {}
        self._transport_factory = transport_factory
        self._lock = asyncio.Lock()

    @property
    def settings(self) -> Settings:
        return self._settings()

    # -- references -------------------------------------------------------
    def resolve(self, ref: str) -> tuple[ProviderSettings, str]:
        provider_id, model = split_ref(ref)
        provider = self.settings.provider(provider_id)
        if provider is None:
            raise ModelError(f"Unknown provider '{provider_id}'. Add it in the Workshop.", kind="config")
        return provider, model

    def locality(self, ref: str) -> str:
        try:
            provider, _ = self.resolve(ref)
        except (ModelError, ValueError):
            return "cloud"
        return provider.effective_locality()

    def api_key(self, provider: ProviderSettings) -> str | None:
        return self.secrets.get(provider.id, provider.key_env)

    def availability(self, ref: str) -> tuple[bool, str]:
        try:
            provider, _ = self.resolve(ref)
        except (ModelError, ValueError) as exc:
            return False, str(exc)
        preset = PRESETS_BY_ID.get(provider.id)
        if preset and preset.key_required and not self.api_key(provider):
            return False, f"{provider.name} needs an API key (Workshop → Vessels)."
        if not provider.enabled:
            return False, f"{provider.name} is disabled (enable it in Workshop → Vessels)."
        return True, ""

    def model_info(self, ref: str) -> dict:
        try:
            provider, model = self.resolve(ref)
        except (ModelError, ValueError):
            return {}
        return dict(provider.model_info.get(model, {}))

    def context_window(self, ref: str) -> int:
        settings = self.settings
        try:
            provider, model = self.resolve(ref)
        except (ModelError, ValueError):
            return settings.context.default_window
        reported = provider.model_info.get(model, {}).get("context")
        if provider.kind == "ollama":
            window = min(int(reported), settings.context.ollama_num_ctx) if reported else settings.context.ollama_num_ctx
        elif provider.kind == "demo":
            window = 8192
        else:
            window = int(reported) if reported else settings.context.default_window
        return max(1024, min(window, settings.context.max_window))

    def num_ctx(self, ref: str) -> int | None:
        provider, _ = self.resolve(ref)
        return self.context_window(ref) if provider.kind == "ollama" else None

    # -- clients ----------------------------------------------------------
    def client(self, provider: ProviderSettings) -> BaseClient:
        key = self.api_key(provider)
        signature = (provider.kind, provider.base_url, key, tuple(sorted(provider.headers.items())))
        cached = self._clients.get(provider.id)
        if cached and cached[0] == signature:
            return cached[1]
        transport = self._transport_factory(provider) if self._transport_factory else None
        if provider.kind == "demo":
            client: BaseClient = DemoClient()
        elif provider.kind == "ollama":
            client = OllamaClient(provider.base_url, transport=transport,
                                  headers={"Authorization": f"Bearer {key}"} if key else None)
        else:
            preset = PRESETS_BY_ID.get(provider.id)
            client = OpenAICompatClient(provider.base_url, key, headers=provider.headers,
                                        local=provider.effective_locality() == "local",
                                        discovery=preset.discovery if preset else "openai",
                                        free_filter=bool(preset and preset.free_filter), transport=transport)
        if cached:
            asyncio.ensure_future(_close_quietly(cached[1]))
        self._clients[provider.id] = (signature, client)
        return client

    def client_for(self, ref: str) -> tuple[BaseClient, str, ProviderSettings]:
        provider, model = self.resolve(ref)
        return self.client(provider), model, provider

    # -- routing ----------------------------------------------------------
    def candidates(self, *, explicit: str | None = None, text: str = "", has_images: bool = False,
                   route: str | None = None) -> tuple[str, list[str]]:
        """Return (route name, ordered model refs) for one request."""
        settings = self.settings
        if explicit:
            return "manual", [explicit]
        if settings.routing == "auto" or route:
            name = route or classify_task(text, has_images)
            chain = [r for r in settings.routes.get(name, []) if r]
            if not chain and name != "general":
                chain = [r for r in settings.routes.get("general", []) if r]
            if chain:
                return name, _dedupe(chain)
        active = settings.active_model
        # Manual mode: the chosen model first, then the rest of any route chain it belongs to.
        for name, chain in settings.routes.items():
            if active in chain:
                return name, _dedupe([active] + chain[chain.index(active) + 1:])
        return "manual", [active]

    def utility_ref(self) -> str:
        settings = self.settings
        return settings.utility_model or settings.active_model

    # -- discovery --------------------------------------------------------
    async def refresh_models(self, provider_id: str) -> list[dict]:
        provider = self.settings.provider(provider_id)
        if provider is None:
            raise ModelError(f"Unknown provider '{provider_id}'.", kind="config")
        models = await self.client(provider).list_models()
        provider.models = [m["id"] for m in models if m.get("type", "chat") == "chat"] or provider.models
        provider.model_info = {m["id"]: {k: v for k, v in m.items() if k != "id"} for m in models}
        provider.discovered_at = time.time()
        return models

    async def discover_local(self, timeout: float = 1.5) -> list[dict]:
        """Knock on the usual local ports; report every hearth that answers."""
        async def probe(provider: ProviderSettings) -> dict | None:
            try:
                models = await asyncio.wait_for(self.client(provider).list_models(), timeout=timeout + 6)
            except (ModelError, asyncio.TimeoutError, httpx.HTTPError, OSError):
                return None
            chat = [m["id"] for m in models if m.get("type", "chat") == "chat"]
            provider.models = chat or provider.models
            provider.model_info = {m["id"]: {k: v for k, v in m.items() if k != "id"} for m in models}
            provider.enabled = True
            provider.discovered_at = time.time()
            return {"provider": provider.id, "name": provider.name, "models": chat,
                    "embedding_models": [m["id"] for m in models if m.get("type") == "embedding"]}

        local_ids = {preset.id for preset in LOCAL_PRESETS if preset.locality == "local"}
        targets = [p for p in self.settings.providers if p.id in local_ids or (p.custom and p.effective_locality() == "local")]
        results = await asyncio.gather(*(probe(p) for p in targets))
        return [r for r in results if r]

    async def aclose(self) -> None:
        for _, client in list(self._clients.values()):
            await _close_quietly(client)
        self._clients.clear()


async def _close_quietly(client: BaseClient) -> None:
    try:
        await client.aclose()
    except Exception:
        pass


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    return [x for x in items if not (x in seen or seen.add(x))]
