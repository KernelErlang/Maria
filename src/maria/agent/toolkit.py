"""The shapes every tool shares: its spec, the context it runs in, its output and its failure.

They live apart from `tools.py` so that modules defining tools (`crafts.py`) and the registry that gathers them can
both import them without importing each other.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Awaitable, Callable

if TYPE_CHECKING:  # pragma: no cover
    from maria.core import Maria


class ToolFailure(Exception):
    """A tool could not do what was asked. The message is shown to the model and the user."""


@dataclass
class ToolOutput:
    text: str
    ok: bool = True
    summary: str = ""
    sources: list[dict] = field(default_factory=list)
    data: dict = field(default_factory=dict)


@dataclass
class ToolContext:
    app: "Maria"
    conversation_id: str
    veil: str = "ask"
    locality: str = "local"
    dream: bool = False
    unattended: bool = False
    approve: Callable[[str, dict], Awaitable[dict]] | None = None
    model: str = ""                  # the vessel answering this turn (provider/model)
    made: list = field(default_factory=list)       # files made earlier in this turn (an email may attach them)

    async def ask(self, kind: str, payload: dict) -> str:
        """Ask the human. Returns 'allow', 'always' or 'deny'. Nobody present means 'deny'."""
        if self.unattended or self.approve is None:
            return "deny"
        decision = await self.approve(kind, payload)
        return str(decision.get("decision", "deny"))


Handler = Callable[[dict, ToolContext], Awaitable[ToolOutput]]


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    handler: Handler
    group: str
    label: str = ""
    network: bool = False
    writes: bool = False
    strict: bool = True
    server: str | None = None
    remote_name: str | None = None
    read_only: bool = False
    timeout: float = 90.0

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": self.parameters}}

    def brief(self) -> str:
        """One line for the JSON tool protocol."""
        props = self.parameters.get("properties", {})
        required = set(self.parameters.get("required", []))
        args = ", ".join(f"{key}{'' if key in required else '?'}: {_type_name(value)}" for key, value in props.items())
        return f"- {self.name}({args}): {self.description}"


def _type_name(schema: dict) -> str:
    kind = schema.get("type", "any")
    if schema.get("enum"):
        return "|".join(map(str, schema["enum"][:8]))
    if isinstance(kind, list):
        return "|".join(map(str, kind))
    return str(kind)


def _schema(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}
