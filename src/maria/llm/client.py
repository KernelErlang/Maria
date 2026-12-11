"""Streaming chat clients.

All clients yield the same normalised events so the agent never cares which
server answered:

* ``{"type": "text", "text": str}``           visible answer tokens
* ``{"type": "reasoning", "text": str}``      model "thinking", shown collapsed
* ``{"type": "tool_calls", "calls": [...]}``  complete calls ``{id, name, arguments}``
* ``{"type": "usage", ...}``                  token usage when the server reports it
* ``{"type": "done", "finish_reason": str}``
"""

from __future__ import annotations

import asyncio
import base64
import json
import random
import re
import time
from typing import AsyncIterator

import httpx

from maria.llm.think import ALWAYS_THINKS, THINKING_ROOM, ThinkSplitter, quiet
from maria.safety import redact_secrets


class ModelError(Exception):
    """A model request failed. ``retryable`` errors may fall back to another model."""

    def __init__(self, message: str, *, kind: str = "error", status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.retryable = retryable


def _short(body: str) -> str:
    text = body.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            error = data.get("error", data)
            if isinstance(error, dict):
                text = str(error.get("message") or error.get("msg") or error)
            else:
                text = str(error)
        elif isinstance(data, list) and data and isinstance(data[0], dict):
            text = str(data[0].get("error", {}).get("message", data[0]))
    except (ValueError, TypeError):
        pass
    return redact_secrets(re.sub(r"\s+", " ", text))[:300]


def classify_http(status: int, body: str, *, tools: bool = False, model: str = "") -> ModelError:
    detail = _short(body)
    lowered = detail.lower()
    if tools and status in {400, 404, 422, 500} and re.search(r"tool|function", lowered) and re.search(
            r"support|unsupported|not available|invalid|unknown|unrecognized|does not", lowered):
        return ModelError("This model does not accept native tool calls.", kind="tools_unsupported", status=status)
    if status in {401, 403}:
        return ModelError(f"The provider refused the API key ({status}). Check the key in the Workshop. {detail}",
                          kind="auth", status=status)
    if status == 404:
        return ModelError(f"Model or endpoint not found: {model or '?'}. {detail}", kind="not_found", status=status, retryable=True)
    if status == 429:
        return ModelError(f"Rate limited by the provider. {detail}", kind="rate_limit", status=status, retryable=True)
    if status == 402:
        return ModelError(f"The provider asks for payment or credits for this model. {detail}", kind="payment",
                          status=status, retryable=True)
    if status in {400, 413, 422} and re.search(r"context|too long|maximum.*tokens|token limit|exceeds", lowered):
        return ModelError(f"The conversation is too long for this model's context window. {detail}",
                          kind="context_length", status=status)
    if status >= 500:
        return ModelError(f"The model server failed ({status}). {detail}", kind="server", status=status, retryable=True)
    return ModelError(f"The model server rejected the request ({status}). {detail}", kind="bad_request", status=status)


def _timeout(read: float) -> httpx.Timeout:
    return httpx.Timeout(connect=8.0, read=read, write=30.0, pool=10.0)


class BaseClient:
    kind = "base"

    async def stream(self, model: str, messages: list[dict], *, tools: list[dict] | None = None,
                     temperature: float | None = None, max_tokens: int | None = None,
                     num_ctx: int | None = None) -> AsyncIterator[dict]:
        raise NotImplementedError
        yield {}  # pragma: no cover

    async def complete(self, model: str, messages: list[dict], *, think: bool = True, **options) -> str:
        """Collect a whole answer (reasoning discarded). Used for titles, summaries, reflection.

        With ``think=False`` a model that thinks by choice is asked not to, and one that always thinks is given room
        to do so before a short answer, so the answer is not lost in its musings."""
        if not think:
            messages = quiet(model, messages)
            if options.get("max_tokens") and ALWAYS_THINKS.search(model or ""):
                options["max_tokens"] = int(options["max_tokens"]) + THINKING_ROOM
        parts: list[str] = []
        async for event in self.stream(model, messages, **options):
            if event["type"] == "text":
                parts.append(event["text"])
        return "".join(parts).strip()

    async def list_models(self) -> list[dict]:
        return []

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        raise ModelError("This provider does not offer embeddings.", kind="unsupported")

    async def aclose(self) -> None:
        return None


class OpenAICompatClient(BaseClient):
    kind = "openai"

    def __init__(self, base_url: str, api_key: str | None = None, *, headers: dict | None = None,
                 timeout: float = 180.0, local: bool = False, discovery: str = "openai",
                 free_filter: bool = False, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.extra_headers = dict(headers or {})
        self.discovery = discovery
        self.free_filter = free_filter
        # Local servers never go through an inherited proxy: private prompts stay on this machine.
        self.http = httpx.AsyncClient(timeout=_timeout(timeout), trust_env=not local, follow_redirects=False,
                                      transport=transport)

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json", **self.extra_headers}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    @property
    def root(self) -> str:
        return re.sub(r"/v1$", "", self.base_url)

    async def stream(self, model, messages, *, tools=None, temperature=None, max_tokens=None, num_ctx=None):
        body: dict = {"model": model, "messages": messages, "stream": True}
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens:
            body["max_tokens"] = max_tokens
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        splitter = ThinkSplitter()
        calls: dict[int, dict] = {}
        finish = None
        try:
            async with self.http.stream("POST", self.base_url + "/chat/completions", json=body,
                                        headers=self._headers()) as response:
                if response.status_code != 200:
                    raw = await response.aread()
                    raise classify_http(response.status_code, raw[:8000].decode("utf-8", "replace"),
                                        tools=bool(tools), model=model)
                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line or line.startswith(":") or line.startswith("event:"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if not isinstance(chunk, dict):
                        continue
                    if chunk.get("error"):
                        error = chunk["error"]
                        status = error.get("code") if isinstance(error, dict) and isinstance(error.get("code"), int) else 500
                        raise classify_http(status, json.dumps(chunk), tools=bool(tools), model=model)
                    if isinstance(chunk.get("usage"), dict) and chunk["usage"]:
                        usage = chunk["usage"]
                        yield {"type": "usage", "prompt_tokens": usage.get("prompt_tokens"),
                               "completion_tokens": usage.get("completion_tokens")}
                    for choice in chunk.get("choices") or []:
                        if not isinstance(choice, dict):
                            continue
                        delta = choice.get("delta") or choice.get("message") or {}
                        reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                        if isinstance(reasoning, str) and reasoning:
                            yield {"type": "reasoning", "text": reasoning}
                        content = delta.get("content")
                        if isinstance(content, str) and content:
                            for kind, piece in splitter.feed(content):
                                yield {"type": kind, "text": piece}
                        for position, call in enumerate(delta.get("tool_calls") or []):
                            if not isinstance(call, dict):
                                continue
                            index = call.get("index", position) if isinstance(call.get("index", position), int) else position
                            slot = calls.setdefault(index, {"id": None, "name": "", "arguments": ""})
                            if call.get("id"):
                                slot["id"] = call["id"]
                            function = call.get("function") or {}
                            if function.get("name"):
                                slot["name"] += function["name"] if not slot["name"].endswith(function["name"]) else ""
                            arguments = function.get("arguments")
                            if isinstance(arguments, dict):
                                slot["arguments"] = json.dumps(arguments)
                            elif isinstance(arguments, str):
                                slot["arguments"] += arguments
                        if choice.get("finish_reason"):
                            finish = choice["finish_reason"]
        except ModelError:
            raise
        except httpx.ConnectError as exc:
            raise ModelError(f"Cannot reach the model server at {self.base_url}. Is it running?",
                             kind="connection", retryable=True) from exc
        except httpx.TimeoutException as exc:
            raise ModelError("The model took too long to respond.", kind="timeout", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ModelError(f"Network error talking to the model: {exc.__class__.__name__}.",
                             kind="network", retryable=True) from exc
        for kind, piece in splitter.flush():
            yield {"type": kind, "text": piece}
        if calls:
            normalised = []
            for index in sorted(calls):
                slot = calls[index]
                if not slot["name"]:
                    continue
                normalised.append({"id": slot["id"] or f"call_{index}_{int(time.time() * 1000) % 100000}",
                                   "name": slot["name"], "arguments": slot["arguments"] or "{}"})
            if normalised:
                yield {"type": "tool_calls", "calls": normalised}
        yield {"type": "done", "finish_reason": finish or ("tool_calls" if calls else "stop")}

    async def _get_json(self, url: str) -> dict | list | None:
        try:
            response = await self.http.get(url, headers=self._headers(), timeout=_timeout(15.0))
            if response.status_code != 200:
                return None
            return response.json()
        except (httpx.HTTPError, ValueError):
            return None

    async def list_models(self) -> list[dict]:
        models: list[dict] = []
        if self.discovery == "lmstudio":
            data = await self._get_json(self.root + "/api/v0/models")
            if isinstance(data, dict) and isinstance(data.get("data"), list):
                for item in data["data"]:
                    if not isinstance(item, dict) or not item.get("id"):
                        continue
                    kind = item.get("type", "llm")
                    models.append({"id": item["id"], "context": item.get("max_context_length"),
                                   "vision": kind == "vlm", "type": "embedding" if kind == "embeddings" else "chat",
                                   "loaded": item.get("state") == "loaded"})
                if models:
                    return models
        data = await self._get_json(self.base_url + "/models")
        if data is None:
            raise ModelError(f"Could not list models at {self.base_url}.", kind="connection", retryable=True)
        items = data.get("data", data.get("models", [])) if isinstance(data, dict) else data
        context_default = None
        if self.discovery == "llamacpp":
            props = await self._get_json(self.root + "/props")
            if isinstance(props, dict):
                context_default = props.get("n_ctx") or (props.get("default_generation_settings") or {}).get("n_ctx")
        for item in items if isinstance(items, list) else []:
            if isinstance(item, str):
                item = {"id": item}
            if not isinstance(item, dict):
                continue
            model_id = str(item.get("id") or item.get("name") or "")
            if model_id.startswith("models/"):
                model_id = model_id[len("models/"):]
            if not model_id:
                continue
            lowered = model_id.lower()
            if any(word in lowered for word in ("whisper", "tts", "dall-e", "imagen", "veo", "lyria")):
                continue
            pricing = item.get("pricing") or {}
            free = model_id.endswith(":free") or (
                bool(pricing) and str(pricing.get("prompt", "1")) in {"0", "0.0"} and str(pricing.get("completion", "1")) in {"0", "0.0"})
            if self.free_filter and not free:
                continue
            architecture = item.get("architecture") or {}
            parameters = item.get("supported_parameters") or []
            info = {"id": model_id, "context": item.get("context_length") or item.get("context_window")
                    or item.get("max_context_length") or context_default,
                    "type": "embedding" if "embed" in lowered else "chat"}
            if parameters:
                info["tools"] = "tools" in parameters
                info["reasoning"] = "reasoning" in parameters or "include_reasoning" in parameters
            if architecture.get("input_modalities"):
                info["vision"] = "image" in architecture["input_modalities"]
            if free:
                info["free"] = True
            models.append(info)
        models.sort(key=lambda m: m["id"].lower())
        return models

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        try:
            response = await self.http.post(self.base_url + "/embeddings", headers=self._headers(),
                                            json={"model": model, "input": texts})
        except httpx.HTTPError as exc:
            raise ModelError("The embedding server could not be reached.", kind="connection", retryable=True) from exc
        if response.status_code != 200:
            raise classify_http(response.status_code, response.text, model=model)
        try:
            data = response.json()["data"]
            ordered = sorted(data, key=lambda item: item.get("index", 0))
            vectors = [item["embedding"] for item in ordered]
        except (ValueError, KeyError, TypeError) as exc:
            raise ModelError("The embedding server returned an invalid response.", kind="bad_response") from exc
        if len(vectors) != len(texts):
            raise ModelError("The embedding server omitted some inputs.", kind="bad_response")
        return vectors

    async def aclose(self) -> None:
        await self.http.aclose()


def _ollama_messages(messages: list[dict]) -> list[dict]:
    """Translate OpenAI-style history into Ollama's native chat format."""
    names: dict[str, str] = {}
    out: list[dict] = []
    for message in messages:
        role = message.get("role")
        content = message.get("content")
        item: dict = {"role": role}
        if isinstance(content, list):
            texts, images = [], []
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    texts.append(part.get("text", ""))
                elif part.get("type") == "image_url":
                    url = (part.get("image_url") or {}).get("url", "")
                    if url.startswith("data:") and "," in url:
                        images.append(url.split(",", 1)[1])
            item["content"] = "\n".join(texts)
            if images:
                item["images"] = images
        else:
            item["content"] = content or ""
        if role == "assistant" and message.get("tool_calls"):
            converted = []
            for call in message["tool_calls"]:
                function = call.get("function", {})
                names[call.get("id", "")] = function.get("name", "")
                try:
                    arguments = json.loads(function.get("arguments") or "{}")
                except ValueError:
                    arguments = {}
                converted.append({"function": {"name": function.get("name", ""), "arguments": arguments}})
            item["tool_calls"] = converted
        if role == "tool":
            item["tool_name"] = names.get(message.get("tool_call_id", ""), "")
        out.append(item)
    return out


class OllamaClient(BaseClient):
    """Ollama's native API: lets Maria set ``num_ctx`` so long chats are not silently cut."""

    kind = "ollama"

    def __init__(self, base_url: str, *, timeout: float = 300.0, transport: httpx.AsyncBaseTransport | None = None,
                 headers: dict | None = None):
        self.base_url = re.sub(r"/(api|v1)/?$", "", base_url.rstrip("/"))
        self.http = httpx.AsyncClient(timeout=_timeout(timeout), trust_env=False, follow_redirects=False,
                                      transport=transport, headers=headers or None)

    async def stream(self, model, messages, *, tools=None, temperature=None, max_tokens=None, num_ctx=None):
        options: dict = {}
        if num_ctx:
            options["num_ctx"] = int(num_ctx)
        if temperature is not None:
            options["temperature"] = temperature
        if max_tokens:
            options["num_predict"] = int(max_tokens)
        body: dict = {"model": model, "messages": _ollama_messages(messages), "stream": True}
        if options:
            body["options"] = options
        if tools:
            body["tools"] = tools
        splitter = ThinkSplitter()
        calls: list[dict] = []
        finish = None
        try:
            async with self.http.stream("POST", self.base_url + "/api/chat", json=body) as response:
                if response.status_code != 200:
                    raw = (await response.aread())[:8000].decode("utf-8", "replace")
                    if response.status_code == 404 and "not found" in raw.lower():
                        raise ModelError(f"Ollama does not have '{model}'. Pull it with: ollama pull {model}",
                                         kind="not_found", status=404, retryable=True)
                    raise classify_http(response.status_code, raw, tools=bool(tools), model=model)
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                    except ValueError:
                        continue
                    if chunk.get("error"):
                        raise classify_http(500, json.dumps(chunk), tools=bool(tools), model=model)
                    message = chunk.get("message") or {}
                    if message.get("thinking"):
                        yield {"type": "reasoning", "text": message["thinking"]}
                    if message.get("content"):
                        for kind, piece in splitter.feed(message["content"]):
                            yield {"type": kind, "text": piece}
                    for call in message.get("tool_calls") or []:
                        function = call.get("function") or {}
                        arguments = function.get("arguments", {})
                        calls.append({"id": call.get("id") or f"ollama_{len(calls)}_{int(time.time() * 1000) % 100000}",
                                      "name": function.get("name", ""),
                                      "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments)})
                    if chunk.get("done"):
                        finish = chunk.get("done_reason") or "stop"
                        if chunk.get("prompt_eval_count") is not None:
                            yield {"type": "usage", "prompt_tokens": chunk.get("prompt_eval_count"),
                                   "completion_tokens": chunk.get("eval_count")}
        except ModelError:
            raise
        except httpx.ConnectError as exc:
            raise ModelError("Cannot reach Ollama. Start it (ollama serve) or check the address.",
                             kind="connection", retryable=True) from exc
        except httpx.TimeoutException as exc:
            raise ModelError("Ollama took too long to respond (it may be loading the model).",
                             kind="timeout", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ModelError(f"Network error talking to Ollama: {exc.__class__.__name__}.", kind="network",
                             retryable=True) from exc
        for kind, piece in splitter.flush():
            yield {"type": kind, "text": piece}
        calls = [call for call in calls if call["name"]]
        if calls:
            yield {"type": "tool_calls", "calls": calls}
        yield {"type": "done", "finish_reason": "tool_calls" if calls else (finish or "stop")}

    async def list_models(self) -> list[dict]:
        try:
            response = await self.http.get(self.base_url + "/api/tags", timeout=_timeout(10.0))
            response.raise_for_status()
            tags = response.json().get("models", [])
        except (httpx.HTTPError, ValueError) as exc:
            raise ModelError("Cannot list Ollama models. Is Ollama running?", kind="connection", retryable=True) from exc
        semaphore = asyncio.Semaphore(4)

        async def describe(tag: dict) -> dict:
            name = tag.get("name") or tag.get("model")
            info: dict = {"id": name, "type": "chat", "size": tag.get("size"),
                          "params": (tag.get("details") or {}).get("parameter_size")}
            async with semaphore:
                try:
                    shown = (await self.http.post(self.base_url + "/api/show", json={"model": name},
                                                  timeout=_timeout(10.0))).json()
                except (httpx.HTTPError, ValueError):
                    return info
            capabilities = shown.get("capabilities") or []
            if capabilities:
                info["tools"] = "tools" in capabilities
                info["vision"] = "vision" in capabilities
                info["reasoning"] = "thinking" in capabilities
                if "embedding" in capabilities and "completion" not in capabilities:
                    info["type"] = "embedding"
            for key, value in (shown.get("model_info") or {}).items():
                if key.endswith(".context_length") and isinstance(value, int):
                    info["context"] = value
            if "embed" in str(name).lower():
                info["type"] = "embedding"
            return info

        models = await asyncio.gather(*(describe(tag) for tag in tags if isinstance(tag, dict)))
        return sorted((m for m in models if m.get("id")), key=lambda m: m["id"].lower())

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        try:
            response = await self.http.post(self.base_url + "/api/embed", json={"model": model, "input": texts})
        except httpx.HTTPError as exc:
            raise ModelError("Cannot reach Ollama for embeddings.", kind="connection", retryable=True) from exc
        if response.status_code != 200:
            raise classify_http(response.status_code, response.text, model=model)
        vectors = response.json().get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise ModelError("Ollama returned an invalid embedding response.", kind="bad_response")
        return vectors

    async def aclose(self) -> None:
        await self.http.aclose()


_DEMO_LINES = {
    "greeting": [
        "Ah. A visitor, at this hour. Sit, if you wish; the clock keeps its own counsel and so shall I. "
        "This is but an *echo* of me, a dream with no true vessel behind it. Open the **Workshop** and "
        "bind me to a real model (local or free cloud), and I shall answer you properly.",
    ],
    "identity": [
        "I am **Maria**. Once a huntress; now a keeper of your secrets and a blade at your service.\n\n"
        "Once a true vessel is bound to me, I can:\n\n"
        "- **Remember** what matters to you, and keep my own journal of it\n"
        "- **Consult your notes**, and quote them faithfully, with sources\n"
        "- **Search the web** and read pages, when you permit it\n"
        "- **Wield covenants (MCP tools)** you grant me: files, git, browsers and more\n"
        "- **Keep your secrets veiled**, by staying with local models when you ask\n\n"
        "For now I am only a dream. Bind me in the Workshop.",
    ],
    "code": [
        "Very well. A small rite, written plainly:\n\n```python\nfrom datetime import datetime\n\n"
        "def hour_of_the_hunt() -> str:\n    hour = datetime.now().hour\n    return \"night\" if hour >= 19 or hour < 6 else \"day\"\n\n"
        "print(f\"The {hour_of_the_hunt()} is upon us.\")\n```\n\nShort, honest code. The best kind.",
    ],
    "default": [
        "You said: “{q}”. I hear you, though only as an echo in a dream. A true answer needs a true "
        "vessel; choose one in the **Workshop**: Ollama or LM Studio on this machine, or a free cloud model.",
        "A fair question. In this dream I can only reflect your words back: “{q}”. "
        "Bind me to a model and I shall give it the answer it deserves.",
    ],
}


class DemoClient(BaseClient):
    """Offline, scripted Maria. Lets people explore the interface with no model at all."""

    kind = "demo"

    def __init__(self, delay: float = 0.012):
        self.delay = delay

    async def stream(self, model, messages, *, tools=None, temperature=None, max_tokens=None, num_ctx=None):
        last_user = next((m for m in reversed(messages) if m.get("role") == "user"), {})
        content = last_user.get("content")
        if isinstance(content, list):
            content = " ".join(p.get("text", "") for p in content if isinstance(p, dict))
        question = (content or "").strip()
        lowered = question.lower()
        if messages and messages[-1].get("role") == "tool":
            result = messages[-1].get("content", "")
            try:
                data = json.loads(result)
                when = data.get("local") or data.get("iso") or result
            except ValueError:
                when = result
            text = f"The clock reads **{when}**. Time moves strangely in dreams, but that much is true."
        elif tools and re.search(r"\b(time|date|day is it|hour)\b", lowered) and any(
                t.get("function", {}).get("name") == "get_datetime" for t in tools):
            yield {"type": "reasoning", "text": "They ask the hour. I shall consult the clock rather than guess."}
            await asyncio.sleep(self.delay * 4)
            yield {"type": "tool_calls", "calls": [{"id": "demo_time", "name": "get_datetime", "arguments": "{}"}]}
            yield {"type": "done", "finish_reason": "tool_calls"}
            return
        elif re.fullmatch(r"(hi|hello|hey|good (morning|evening|afternoon|night)|greetings)[!. ]*", lowered):
            text = random.choice(_DEMO_LINES["greeting"])
        elif re.search(r"who are you|what can you do|help|your name", lowered):
            text = random.choice(_DEMO_LINES["identity"])
        elif re.search(r"\b(code|python|example|script)\b", lowered):
            text = random.choice(_DEMO_LINES["code"])
        else:
            text = random.choice(_DEMO_LINES["default"]).format(q=question[:160] or "…")
        if re.search(r"\bwhy\b|\bthink\b|\bexplain\b", lowered):
            for word in "Let me consider this carefully, as a hunter studies her quarry.".split(" "):
                yield {"type": "reasoning", "text": word + " "}
                await asyncio.sleep(self.delay)
        for token in re.findall(r"\S+\s*|\s+", text):
            yield {"type": "text", "text": token}
            await asyncio.sleep(self.delay)
        yield {"type": "done", "finish_reason": "stop"}

    async def list_models(self) -> list[dict]:
        return [{"id": "maria-echo", "context": 8192, "tools": True, "type": "chat"}]

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        """Deterministic toy embeddings (hashing trick) for offline tests and demos."""
        vectors = []
        for text in texts:
            vector = [0.0] * 64
            for word in re.findall(r"\w+", text.lower()):
                digest = base64.b16encode(word.encode("utf-8")).decode()
                vector[sum(ord(c) for c in digest) % 64] += 1.0
            vectors.append(vector)
        return vectors
