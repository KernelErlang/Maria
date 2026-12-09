import asyncio
import copy
import json
from pathlib import Path
import sys

import pytest

from maria.agent.runner import TurnRequest, compact_conversation, parse_json_calls
from maria.agent.tools import calculate, parse_arguments, validate_arguments
from maria.config import ProviderSettings
from maria.core import Maria
from maria.llm.client import BaseClient, ModelError
from maria.paths import Paths
from maria.rituals import next_run

FAKE_MCP = str(Path(__file__).with_name("fake_mcp_server.py"))


class Scripted(BaseClient):
    """A fake model: plays back scripted events, and answers background chores on its own."""

    kind = "scripted"

    def __init__(self, *scripts):
        self.scripts = list(scripts)
        self.calls: list[dict] = []
        self.chores: list[str] = []

    async def stream(self, model, messages, *, tools=None, temperature=None, max_tokens=None, num_ctx=None):
        system = messages[0]["content"] if messages and messages[0]["role"] == "system" else ""
        chores = {"Give this conversation a short": "Moonlit Test", "Suggest exactly three": '["One?", "Two?", "Three?"]',
                  "You keep the long-term memory journal": '{"episode": "They tested Maria.", "operations": []}',
                  "Condense the earlier part": "- Earlier, they discussed many numbered things."}
        for marker, reply in chores.items():
            if isinstance(system, str) and system.startswith(marker):
                self.chores.append(marker)
                yield {"type": "text", "text": reply}
                yield {"type": "done", "finish_reason": "stop"}
                return
        self.calls.append({"model": model, "messages": copy.deepcopy(messages), "tools": tools})
        script = self.scripts.pop(0) if self.scripts else [{"type": "text", "text": "(unscripted)"}]
        if isinstance(script, Exception):
            raise script
        for event in script:
            if isinstance(event, Exception):
                raise event
            if event.get("type") == "sleep":
                await asyncio.sleep(event["seconds"])
                continue
            yield event
        yield {"type": "done", "finish_reason": "stop"}


def text(value):
    return {"type": "text", "text": value}


def call(name, arguments, ident="c1"):
    return {"type": "tool_calls", "calls": [{"id": ident, "name": name, "arguments": json.dumps(arguments)}]}


@pytest.fixture
def make_app(tmp_path):
    apps = []

    def factory(clients: dict | None = None, **settings_patch):
        app = Maria(Paths.resolve(home=tmp_path / "home"))
        app.settings.providers.append(ProviderSettings(id="local", name="Local", kind="openai",
                                                       base_url="http://127.0.0.1:9/v1", locality="local",
                                                       custom=True, models=["m"]))
        app.settings.providers.append(ProviderSettings(id="cloudy", name="Cloudy", kind="openai",
                                                       base_url="https://cloud.example/v1", locality="cloud",
                                                       custom=True, models=["big"]))
        patch = {"active_model": "local/m", "ui": {"suggestions": False}, "memory": {"reflect": False}}
        for key, value in settings_patch.items():
            patch[key] = value if not isinstance(value, dict) else {**patch.get(key, {}), **value}
        app.update_settings(patch)
        if clients is not None:
            real = app.router.client
            app.router.client = lambda provider: clients.get(provider.id) or real(provider)
        apps.append(app)
        return app

    yield factory
    for app in apps:
        try:
            asyncio.run(app.close())
        except RuntimeError:
            pass


async def turn(app, conversation_id, message="", *, approve=None, **kwargs):
    run = app.start_run(TurnRequest(conversation_id, text=message, **kwargs))
    watcher = None
    if approve is not None:
        async def watch():
            async for event in run.follow():
                if event["type"] == "approval":
                    app.approvals.resolve(event["id"], approve(event) if callable(approve) else approve)
        watcher = asyncio.ensure_future(watch())
    await run.task
    if watcher:
        watcher.cancel()
    await asyncio.gather(*list(app._background), return_exceptions=True)
    return run


def types(run):
    return [e["type"] for e in run.events]


def test_demo_conversation(make_app):
    app = make_app(active_model="demo/maria-echo")

    async def scenario():
        await app.start(mcp=False, rituals=False)
        conversation = app.new_conversation()
        run = await turn(app, conversation["id"], "Who are you?")
        assert run.status == "ok"
        assert {"start", "user_message", "model", "text", "message"} <= set(types(run))
        path = app.store.active_path(conversation["id"])
        assert [m["role"] for m in path] == ["user", "assistant"]
        assert "Maria" in path[1]["content"]
        assert app.store.get_conversation(conversation["id"])["title"]   # fallback title for the demo
        run = await turn(app, conversation["id"], "What time is it?")
        message = app.store.active_path(conversation["id"])[-1]
        assert message["meta"]["steps"][0]["tools"][0]["name"] == "get_datetime"
        assert "clock reads" in message["content"]
    asyncio.run(scenario())


def test_native_tool_loop(make_app):
    client = Scripted([call("calculate", {"expression": "6*7"})], [text("It is 42, hunter.")])
    app = make_app({"local": client})

    async def scenario():
        conversation = app.new_conversation()
        run = await turn(app, conversation["id"], "What is six times seven? Use the tool.")
        assert run.status == "ok"
        second = client.calls[1]["messages"]
        assert second[-1]["role"] == "tool" and second[-1]["content"] == "6*7 = 42"
        assert second[-2]["tool_calls"][0]["function"]["name"] == "calculate"
        assert any(t["function"]["name"] == "calculate" for t in client.calls[0]["tools"])
        final = app.store.active_path(conversation["id"])[-1]
        assert final["content"] == "It is 42, hunter."
        assert final["meta"]["steps"][0]["tools"][0]["ok"] is True
        assert final["meta"]["tool_mode"] == "native"
        assert app.store.get_conversation(conversation["id"])["title"] == "Moonlit Test"
    asyncio.run(scenario())


def test_json_protocol_and_auto_switch(make_app):
    client = Scripted(ModelError("no tools", kind="tools_unsupported", status=400),
                      [text('```json\n{"tool": "calculate", "arguments": {"expression": "2**10"}}\n```')],
                      [text("1024, exactly.")])
    app = make_app({"local": client})

    async def scenario():
        conversation = app.new_conversation()
        run = await turn(app, conversation["id"], "Compute two to the tenth with the calculator.")
        assert run.status == "ok"
        assert app.store.get_caps("local/m")["native_tools"] is False
        assert client.calls[1]["tools"] is None
        assert "## Tools" in client.calls[1]["messages"][0]["content"]
        result = client.calls[2]["messages"][-1]
        assert result["role"] == "user" and "2**10 = 1024" in result["content"]
        assert "step_text" in types(run) and "reset" in types(run)
        assert app.store.active_path(conversation["id"])[-1]["content"] == "1024, exactly."
        streamed = "".join(e["text"] for e in run.events if e["type"] == "text")
        assert '"tool"' not in streamed      # the call itself never flashed on screen
    asyncio.run(scenario())


def test_invalid_arguments_are_repaired(make_app):
    client = Scripted([call("calculate", {"expr": "1+1"})], [call("calculate", {"expression": "1+1"}, "c2")],
                      [text("Two.")])
    app = make_app({"local": client})

    async def scenario():
        conversation = app.new_conversation()
        await turn(app, conversation["id"], "Add one and one with the calculator")
        first_result = client.calls[1]["messages"][-1]["content"]
        assert "Unknown argument 'expr'" in first_result and "Missing required argument 'expression'" in first_result
        assert client.calls[2]["messages"][-1]["content"] == "1+1 = 2"
    asyncio.run(scenario())


def test_fallback_within_route(make_app):
    failing = Scripted(ModelError("Rate limited", kind="rate_limit", status=429, retryable=True))
    backup = Scripted([text("The backup vessel answers.")])
    app = make_app({"local": failing, "cloudy": backup}, routes={"general": ["local/m", "cloudy/big"]},
                   privacy={"default_veil": "open"})

    async def scenario():
        conversation = app.new_conversation()
        run = await turn(app, conversation["id"], "Tell me something")
        message = app.store.active_path(conversation["id"])[-1]
        assert message["content"] == "The backup vessel answers." and message["model"] == "cloudy/big"
        assert any(e["type"] == "notice" and "local/m" in e["text"] for e in run.events)
    asyncio.run(scenario())


def test_veil_and_consent(make_app):
    cloud = Scripted([text("From the cloud.")], [text("Again from the cloud.")])
    app = make_app({"cloudy": cloud}, active_model="cloudy/big")

    async def scenario():
        veiled = app.new_conversation(veil="veiled")
        run = await turn(app, veiled["id"], "secret plans")
        assert run.status == "error" and not cloud.calls
        assert any(e["type"] == "error" and e["kind"] == "veiled" for e in run.events)

        asking = app.new_conversation(veil="ask")
        run = await turn(app, asking["id"], "hello there friend", approve="deny")
        assert not cloud.calls and run.status == "error"
        run = await turn(app, asking["id"], "please answer", approve="allow")
        assert any(e["type"] == "approval" and e["kind"] == "consent" for e in run.events)
        assert cloud.calls and app.has_consent(asking["id"], "cloudy")
        run = await turn(app, asking["id"], "and again")      # consent remembered: no new question
        assert not any(e["type"] == "approval" for e in run.events)
        other = app.new_conversation(veil="ask")
        assert not app.has_consent(other["id"], "cloudy")
    asyncio.run(scenario())


def test_note_embeddings_stay_local_unless_notes_may_go_to_the_cloud(make_app, tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "garden.md").write_text("The moonflowers bloom only at night.\n", encoding="utf-8")
    app = make_app(vault={"root": str(notes), "retrieval": "hybrid", "embedding_model": "cloudy/embedder"})
    index = app.note_index()
    assert index is not None and index.embed is None          # keyword search only: no passage leaves
    assert "cloud model" in app.index_notice
    app.update_settings({"vault": {"embedding_model": "local/embedder"}})
    assert app.note_index().embed is not None and app.index_notice == ""
    app.update_settings({"vault": {"embedding_model": "cloudy/embedder"}, "privacy": {"share_notes_with_cloud": True}})
    assert app.note_index().embed is not None and app.index_notice == ""


def test_secrets_are_redacted_for_cloud(make_app):
    cloud = Scripted([text("Noted.")])
    app = make_app({"cloudy": cloud}, active_model="cloudy/big", privacy={"default_veil": "open"})

    async def scenario():
        conversation = app.new_conversation()
        await turn(app, conversation["id"], "my key is sk-abcdefghijklmnopqrstuvwxyz123456 keep it")
        sent = client_text(cloud.calls[0]["messages"])
        assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in sent
    asyncio.run(scenario())


def client_text(messages):
    return json.dumps(messages)


def test_local_commands_skip_the_model(make_app):
    client = Scripted()
    app = make_app({"local": client})

    async def scenario():
        conversation = app.new_conversation()
        run = await turn(app, conversation["id"], "remember that I prefer tea over coffee")
        assert run.status == "ok" and not client.calls
        memories = app.store.list_memories()
        assert memories and "tea" in memories[0]["text"]
        run = await turn(app, conversation["id"], "/memory list")
        assert "tea" in app.store.active_path(conversation["id"])[-1]["content"]
        dream = app.new_conversation(dream=True)
        await turn(app, dream["id"], "remember that I am secretly a cat")
        assert len(app.store.list_memories()) == 1
        assert app.store.get_conversation(dream["id"]) is None and app.dream_store.get_conversation(dream["id"])
    asyncio.run(scenario())


def test_memories_reach_the_prompt(make_app):
    client = Scripted([text("Of course.")])
    app = make_app({"local": client})

    async def scenario():
        app.bank.remember("They are building a gothic AI companion called Maria.", kind="project", importance=0.9)
        conversation = app.new_conversation()
        await turn(app, conversation["id"], "How is my companion project going?")
        system = client.calls[0]["messages"][0]["content"]
        assert "gothic AI companion" in system
        assert app.store.active_path(conversation["id"])[-1]["meta"]["memories"]
    asyncio.run(scenario())


def test_note_writes_need_approval(make_app, tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "plan.md").write_text("# Plan\n- moonlight\n")
    create = call("create_note", {"path": "ideas/new.md", "content": "# New\n"})
    client = Scripted([create], [text("Declined, then.")], [create], [text("Written.")])
    app = make_app({"local": client}, vault={"root": str(notes)})

    async def scenario():
        conversation = app.new_conversation()
        await turn(app, conversation["id"], "create a note for my ideas", approve="deny")
        assert not (notes / "ideas" / "new.md").exists()
        assert "NOT changed" in client.calls[1]["messages"][-1]["content"]
        run = await turn(app, conversation["id"], "create it now please", approve="allow")
        assert (notes / "ideas" / "new.md").read_text() == "# New\n"
        approval = next(e for e in run.events if e["type"] == "approval")
        assert approval["kind"] == "note_write" and "+# New" in approval["payload"]["diff"]
    asyncio.run(scenario())


def test_notes_listing_fast_path_and_grounded_answer(make_app, tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "tower.md").write_text("# Tower\nThe clocktower bell rings at midnight.\n")
    grounded = json.dumps({"claims": [{"text": "The bell rings at midnight.", "sources": ["S1"],
                                       "quotes": ["The clocktower bell rings at midnight."]}]})
    client = Scripted([text(grounded)])
    app = make_app({"local": client}, vault={"root": str(notes)})

    async def scenario():
        conversation = app.new_conversation()
        await turn(app, conversation["id"], "list my notes")
        assert not client.calls and "tower.md" in app.store.active_path(conversation["id"])[-1]["content"]
        await turn(app, conversation["id"], "/notes when does the clocktower bell ring?")
        answer = app.store.active_path(conversation["id"])[-1]
        assert "tower.md:L2" in answer["content"] and answer["meta"]["grounded"]["verified"] is True
    asyncio.run(scenario())


def test_notes_answer_with_weak_evidence_says_nothing_was_found(make_app, tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "garden.md").write_text("# Garden\nThe roses need water every morning.\n")
    # The model "answers" from an unrelated note with an invented quotation (Kira's L07 failure).
    wrong = json.dumps({"claims": [{"text": "Your passport number is in the garden note.", "sources": ["S1"],
                                    "quotes": ["passport number 12345 is kept here"]}]})
    client = Scripted([text(wrong)])
    app = make_app({"local": client}, vault={"root": str(notes)})

    async def scenario():
        conversation = app.new_conversation()
        await turn(app, conversation["id"], "/notes what is my passport number for the morning flight?")
        answer = app.store.active_path(conversation["id"])[-1]
        assert "found nothing in your notes" in answer["content"]
        assert "most relevant passages" not in answer["content"]
        sent = client.calls[0]["messages"][1]["content"]
        assert "evidence_strength" in sent
    asyncio.run(scenario())


def test_mcp_tool_permission(make_app, tmp_path):
    client = Scripted([call("mcp_fake__echo", {"text": "bells"})], [text("It echoed.")],
                      [call("mcp_fake__echo", {"text": "again"})], [text("Fine.")])
    app = make_app({"local": client})
    app.mcp.upsert("fake", {"command": sys.executable, "args": [FAKE_MCP], "offline": True})

    async def scenario():
        await app.mcp.start("fake")
        conversation = app.new_conversation()
        run = await turn(app, conversation["id"], "use the echo tool", approve="always")
        assert client.calls[1]["messages"][-1]["content"] == "bells"
        assert app.settings.tools.permissions["mcp_fake__echo"] == "allow"
        run = await turn(app, conversation["id"], "once more")
        assert not any(e["type"] == "approval" for e in run.events)
        await app.mcp.stop_all()
    asyncio.run(scenario())


def test_cancel_saves_partial_answer(make_app):
    client = Scripted([text("The hunt begins"), {"type": "sleep", "seconds": 5}, text(" and never ends")])
    app = make_app({"local": client})

    async def scenario():
        conversation = app.new_conversation()
        run = app.start_run(TurnRequest(conversation["id"], text="Tell me a long story"))
        while "text" not in types(run):
            await asyncio.sleep(0.01)
        assert app.cancel_run(run.id)
        try:
            await run.task
        except asyncio.CancelledError:
            pass
        assert run.status == "stopped"
        last = app.store.active_path(conversation["id"])[-1]
        assert last["status"] == "stopped" and last["content"].startswith("The hunt begins")
    asyncio.run(scenario())


def test_regenerate_makes_a_branch(make_app):
    client = Scripted([text("First answer.")], [text("Second answer.")])
    app = make_app({"local": client})

    async def scenario():
        conversation = app.new_conversation()
        await turn(app, conversation["id"], "Give me an answer")
        first = app.store.active_path(conversation["id"])[-1]
        await turn(app, conversation["id"], regenerate=first["id"])
        path = app.store.active_path(conversation["id"])
        assert path[-1]["content"] == "Second answer." and len(path[-1]["siblings"]) == 2
        assert path[-1]["parent_id"] == first["parent_id"]
    asyncio.run(scenario())


def test_compaction_keeps_long_conversations_in_window(make_app):
    client = Scripted(*[[text(f"Reply {i} " + "lorem ipsum " * 60)] for i in range(12)])
    app = make_app({"local": client}, context={"default_window": 2048, "keep_recent": 4, "reserve_output": 256})

    async def scenario():
        conversation = app.new_conversation()
        for i in range(10):
            await turn(app, conversation["id"], f"Message number {i} " + "dolor sit amet " * 40)
        stored = app.store.get_conversation(conversation["id"])
        assert stored["summary"].startswith("- Earlier")
        last_system = client.calls[-1]["messages"][0]["content"]
        assert "Earlier in this conversation" in last_system
        report = await compact_conversation(app, conversation["id"])
        assert report["compacted"] in {True, False}
    asyncio.run(scenario())


def test_rituals_run_unattended(make_app):
    client = Scripted([text("Good morning. Three things await you.")])
    app = make_app({"local": client})

    async def scenario():
        ritual = app.rituals.save({"title": "Morning briefing", "prompt": "Brief me", "schedule": "daily@07:30"})
        assert ritual["next_run"] == pytest.approx(next_run("daily@07:30"), abs=2)
        app.store.save_ritual({"id": ritual["id"], "next_run": 1})
        started = await app.rituals.tick()
        assert started == [ritual["id"]]
        await asyncio.gather(*list(app._background), return_exceptions=True)
        done = app.store.get_ritual(ritual["id"])
        assert done["last_status"].startswith("ok") and done["next_run"] > 1
        conversation = app.store.get_conversation(done["conversation_id"])
        assert conversation["origin"] == "ritual"
    asyncio.run(scenario())


def test_parsers_and_calculator():
    calls, visible = parse_json_calls('Let me check.\n```json\n{"tool": "web_search", "arguments": {"query": "moon"}}\n```')
    assert calls[0]["name"] == "web_search" and visible == "Let me check."
    assert parse_json_calls('{"name": "John", "age": 3}')[0] == []
    assert parse_arguments('{"a": 1,}')[0] == {"a": 1}
    assert parse_arguments("not json")[0] is None
    schema = {"type": "object", "properties": {"n": {"type": "integer", "minimum": 1}, "flag": {"type": "boolean"}},
              "required": ["n"]}
    assert validate_arguments(schema, {"n": "5", "flag": "true"}) == ({"n": 5, "flag": True}, [])
    assert validate_arguments(schema, {"n": 0})[1]
    assert calculate("2^10") == 1024 and calculate("sqrt(16) + 15%") == 4.15
    for bad in ("__import__('os')", "9**9**9", "factorial(10000)", "open('x')"):
        with pytest.raises((ValueError, SyntaxError)):
            calculate(bad)
