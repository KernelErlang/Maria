"""Settings and secrets.

Settings are a single JSON document (validated with pydantic) that the GUI and
CLI both edit. API keys never live in it: they come from environment variables
or a separate private ``secrets.json`` (mode 0600), and are only ever shown masked.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from maria.llm.providers import ALL_PRESETS, PRESETS_BY_ID, ProviderPreset
from maria.paths import Paths, atomic_write
from maria.safety import is_private_url, valid_http_url


class ConfigError(Exception):
    """Settings are missing, malformed or unsafe."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", validate_assignment=True)


class ProviderSettings(_Model):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["openai", "ollama", "demo"] = "openai"
    base_url: str
    locality: Literal["auto", "local", "cloud"] = "auto"
    key_env: str | None = None
    enabled: bool = True
    custom: bool = False
    models: list[str] = Field(default_factory=list)
    model_info: dict[str, dict] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    discovered_at: float = 0.0

    @field_validator("base_url")
    @classmethod
    def _url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith("demo://") and not valid_http_url(value):
            raise ValueError("base_url must be an http(s) URL without credentials or fragment")
        return value

    @field_validator("key_env")
    @classmethod
    def _env(cls, value: str | None) -> str | None:
        if value and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", value):
            raise ValueError("key_env must be an environment variable name")
        return value or None

    def effective_locality(self) -> str:
        """Where prompts go. LAN servers you run count as local; gateways can be overridden."""
        if self.locality != "auto":
            return self.locality
        if self.kind == "demo":
            return "local"
        return "local" if is_private_url(self.base_url) else "cloud"

    @classmethod
    def from_preset(cls, preset: ProviderPreset) -> "ProviderSettings":
        return cls(id=preset.id, name=preset.name, kind=preset.kind, base_url=preset.base_url,
                   locality=preset.locality if preset.id == "litellm" else "auto",
                   key_env=preset.key_env, enabled=preset.id in {"demo"} or preset.locality == "local",
                   headers=dict(preset.headers), models=list(preset.suggested))


class PersonaSettings(_Model):
    intensity: int = Field(2, ge=0, le=3)
    custom_style: str = Field("", max_length=1600)
    address_as: str = Field("", max_length=60)
    verbosity: Literal["concise", "balanced", "detailed"] = "balanced"
    voice_name: str = ""
    voice_rate: float = Field(0.95, ge=0.5, le=2.0)
    voice_pitch: float = Field(0.9, ge=0.0, le=2.0)
    auto_speak: bool = False


class MemorySettings(_Model):
    enabled: bool = True
    autonomy: Literal["auto", "ask", "off"] = "auto"
    reflect: bool = True
    reflect_every: int = Field(6, ge=2, le=100)
    max_active: int = Field(300, ge=10, le=5000)
    max_archived: int = Field(2000, ge=0, le=50000)
    context_share: float = Field(0.12, ge=0.02, le=0.4)
    use_episodes: bool = True
    transcript_retention_days: int = Field(0, ge=0, le=36500)
    journal_sync: bool = True


class PrivacySettings(_Model):
    default_veil: Literal["open", "ask", "veiled"] = "ask"
    share_memories_with_cloud: bool = True
    share_notes_with_cloud: bool = False
    redact_secrets_to_cloud: bool = True
    allow_private_network_fetch: bool = False


class ContextSettings(_Model):
    default_window: int = Field(8192, ge=1024, le=2_000_000)
    max_window: int = Field(131072, ge=2048, le=2_000_000)
    reserve_output: int = Field(2048, ge=256, le=65536)
    keep_recent: int = Field(6, ge=2, le=100)
    auto_compact: bool = True
    compact_at: float = Field(0.85, ge=0.5, le=0.98)
    ollama_num_ctx: int = Field(16384, ge=2048, le=1_048_576)


class FolderGrant(_Model):
    """One folder Maria may use, and how: read only, or read and write (each change still needs approval)."""

    path: str = Field(min_length=1, max_length=4096)
    access: Literal["read", "write"] = "read"
    label: str | None = Field(None, max_length=60)     # the name paths use; default: the folder's own name

    @field_validator("path")
    @classmethod
    def _path(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("a folder path is required")
        return value

    @field_validator("label")
    @classmethod
    def _label(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        if value and (re.search(r'[\\/<>:"|?*\x00-\x1f]', value) or value.startswith(".")):
            raise ValueError("a folder's name may not contain slashes or special characters")
        return value or None


class VaultSettings(_Model):
    root: str | None = None              # older single-folder setting: moved into `folders` (read and write)
    folders: list[FolderGrant] = Field(default_factory=list, max_length=12)
    backup_dir: str | None = None
    access_mode: Literal["folder", "vault"] = "folder"
    retrieval: Literal["lexical", "hybrid"] = "lexical"
    embedding_model: str | None = None
    hybrid_max_passages: int = Field(6, ge=1, le=12)
    hybrid_min_similarity: float = Field(0.45, ge=0.0, le=1.0)
    grounded_answers: bool = True

    @model_validator(mode="before")
    @classmethod
    def _one_list_of_folders(cls, data):
        if not isinstance(data, dict):
            return data
        data = dict(data)
        folders = [dict(g) if isinstance(g, dict) else g.model_dump() if isinstance(g, BaseModel) else g
                   for g in (data.get("folders") or [])]
        root = data.pop("root", None)
        if isinstance(root, str) and root.strip():
            # The older setting granted one folder that she could also change (with approval); keep that meaning.
            if not any(isinstance(g, dict) and _same_path(str(g.get("path", "")), root) for g in folders):
                folders.insert(0, {"path": root.strip(), "access": "write"})
        unique: list = []
        for grant in folders:
            path = grant.get("path") if isinstance(grant, dict) else None
            if isinstance(path, str) and path.strip() and any(
                    isinstance(o, dict) and _same_path(str(o.get("path", "")), path) for o in unique):
                continue
            unique.append(grant)
        data["folders"] = unique
        data["root"] = None
        return data


def _same_path(a: str, b: str) -> bool:
    def norm(value: str) -> str:
        return os.path.normcase(os.path.abspath(os.path.expanduser(value.strip())))
    return norm(a) == norm(b)


class ToolSettings(_Model):
    notes: bool = True
    memory: bool = True
    web_search: bool = True
    search_engine: Literal["duckduckgo", "searxng"] = "duckduckgo"
    searxng_url: str = ""
    fetch: bool = True
    calculator: bool = True
    presentations: bool = True          # make PowerPoint decks (offered when a conversation is about slides)
    documents: bool = True              # Word documents
    spreadsheets: bool = True           # Excel workbooks
    quizzes: bool = True                # quizzes taken in the chat
    email_drafts: bool = True           # email drafts (never sent by her)
    calendar_events: bool = True        # calendar events (.ics)
    judge_pictures: bool = True         # let a vision vessel choose pictures by looking at them
    picture_judge: str = ""             # that vessel; empty: the Images route, then her own vessel if it can see
    max_iterations: int = Field(12, ge=1, le=50)
    tool_mode: Literal["auto", "native", "json"] = "auto"
    mcp_default: Literal["ask", "allow"] = "ask"
    permissions: dict[str, Literal["allow", "ask", "deny"]] = Field(default_factory=dict)


class DivideSettings(_Model):
    """Dividing large requests into subtasks, each run on a vessel suited to its complexity."""
    enabled: bool = True
    auto: bool = True                    # divide large multi-part requests without being asked
    strong: list[str] = Field(default_factory=list)     # empty: the 'reasoning' route
    standard: list[str] = Field(default_factory=list)   # empty: the 'general' route
    light: list[str] = Field(default_factory=list)      # empty: the 'fast' route
    planner: str = ""                    # empty: the conversation's vessel
    max_subtasks: int = Field(6, ge=2, le=12)
    strong_at: int = Field(4, ge=2, le=5)              # complexity at or above this goes to the strong tier
    parallel: int = Field(2, ge=1, le=4)               # independent light/standard subtasks run together


class UISettings(_Model):
    theme: str = "clocktower"
    lunar_theme: bool = True
    reduce_motion: bool = False
    particles: bool = True
    sounds: bool = False
    ambience: bool = False
    readable_font: bool = False
    font_scale: float = Field(1.0, ge=0.75, le=1.6)
    density: Literal["cozy", "compact"] = "cozy"
    enter_to_send: bool = True
    show_reasoning: bool = True
    suggestions: bool = True
    notifications: bool = True


class ServerSettings(_Model):
    host: str = "127.0.0.1"
    port: int = Field(7777, ge=1, le=65535)
    allow_lan: bool = False
    open_browser: bool = True


ROUTE_NAMES = ("general", "reasoning", "agentic", "vision", "fast")


class Settings(_Model):
    version: int = 1
    user_name: str = Field("", max_length=80)
    onboarded: bool = False
    active_model: str = "demo/maria-echo"
    utility_model: str = ""
    think_first: bool = True          # off: models that think by choice (Qwen3) answer at once, much faster
    routing: Literal["manual", "auto"] = "manual"
    routes: dict[str, list[str]] = Field(default_factory=lambda: {name: [] for name in ROUTE_NAMES})
    providers: list[ProviderSettings] = Field(default_factory=lambda: [ProviderSettings.from_preset(p) for p in ALL_PRESETS])
    persona: PersonaSettings = Field(default_factory=PersonaSettings)
    memory: MemorySettings = Field(default_factory=MemorySettings)
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
    context: ContextSettings = Field(default_factory=ContextSettings)
    vault: VaultSettings = Field(default_factory=VaultSettings)
    tools: ToolSettings = Field(default_factory=ToolSettings)
    divide: DivideSettings = Field(default_factory=DivideSettings)
    ui: UISettings = Field(default_factory=UISettings)
    server: ServerSettings = Field(default_factory=ServerSettings)

    def provider(self, provider_id: str) -> ProviderSettings | None:
        for provider in self.providers:
            if provider.id == provider_id:
                return provider
        return None

    def merge_presets(self) -> "Settings":
        """Add presets introduced by newer versions without touching user edits."""
        known = {provider.id for provider in self.providers}
        for preset in ALL_PRESETS:
            if preset.id not in known:
                self.providers.append(ProviderSettings.from_preset(preset))
        for name in ROUTE_NAMES:
            self.routes.setdefault(name, [])
        return self


def load_settings(paths: Paths) -> Settings:
    path = paths.settings_file
    try:
        if path.stat().st_size > 2 * 1024 * 1024:
            raise ConfigError("Settings file is unexpectedly large.")
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings().merge_presets()
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Could not read settings at {path}: {exc.__class__.__name__}. "
                          "Fix or delete the file to start fresh.") from exc
    if not isinstance(data, dict):
        raise ConfigError("Settings must be a JSON object.")
    try:
        return Settings.model_validate(data).merge_presets()
    except ValidationError as exc:
        raise ConfigError("Settings are invalid: " + "; ".join(
            ".".join(str(p) for p in error["loc"]) + ": " + error["msg"] for error in exc.errors()[:5])) from exc


def save_settings(paths: Paths, settings: Settings) -> None:
    payload = settings.model_dump(mode="json")
    atomic_write(paths.settings_file, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def deep_update(model: BaseModel, patch: dict) -> BaseModel:
    """Apply a nested partial update, validating every leaf."""
    data = model.model_dump(mode="json")

    def merge(target: dict, changes: dict) -> None:
        for key, value in changes.items():
            if isinstance(value, dict) and isinstance(target.get(key), dict) and key not in {"permissions", "headers", "model_info", "routes"}:
                merge(target[key], value)
            else:
                target[key] = value

    merge(data, patch)
    return type(model).model_validate(data)


class SecretStore:
    """API keys: environment variables first, then a private JSON file."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def _read(self) -> dict[str, str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(data, dict) else {}
        except (FileNotFoundError, OSError, ValueError):
            return {}

    def get(self, provider_id: str, env_name: str | None = None) -> str | None:
        if env_name and os.environ.get(env_name):
            return os.environ[env_name].strip()
        return self._read().get(provider_id) or None

    def source(self, provider_id: str, env_name: str | None = None) -> str | None:
        if env_name and os.environ.get(env_name):
            return "env"
        return "file" if self._read().get(provider_id) else None

    def set(self, provider_id: str, value: str) -> None:
        value = (value or "").strip()
        if not value or any(c.isspace() for c in value) or len(value) > 4096:
            raise ConfigError("An API key must be a single non-empty token.")
        with self._lock:
            data = self._read()
            data[provider_id] = value
            atomic_write(self.path, json.dumps(data, indent=2) + "\n", mode=0o600)

    def delete(self, provider_id: str) -> None:
        with self._lock:
            data = self._read()
            if data.pop(provider_id, None) is not None:
                atomic_write(self.path, json.dumps(data, indent=2) + "\n", mode=0o600)

    @staticmethod
    def mask(value: str | None) -> str:
        if not value:
            return ""
        return value[:4] + "…" + value[-4:] if len(value) > 12 else "••••"


def preset_for(provider_id: str) -> ProviderPreset | None:
    return PRESETS_BY_ID.get(provider_id)


def now() -> float:
    return time.time()
