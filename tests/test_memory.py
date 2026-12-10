"""Memory: compact storage, branching, dedupe, secrets, journal round-trips, reflection, commands."""
from __future__ import annotations

import asyncio
import json
import os

import pytest

from maria.config import Settings
from maria.llm.client import DemoClient
from maria.memory import journal
from maria.memory.bank import MemoryBank, MemoryRejected, similarity
from maria.memory.commands import run_command
from maria.memory.reflect import extract_json, heuristic_memories, reflect_conversation, validate_operations
from maria.memory.store import Store, pack, unpack


@pytest.fixture
def bank(tmp_path):
    settings = Settings()
    store = Store(tmp_path / "maria.db")
    bank = MemoryBank(store, tmp_path / "MARIA_MEMORY.md", lambda: settings)
    bank.test_settings = settings
    yield bank
    store.close()


def test_pack_compresses_large_bodies_and_round_trips():
    big = {"content": "The hunt is on. " * 200}
    blob = pack(big)
    assert blob[:1] == b"z" and len(blob) < len(json.dumps(big)) / 5
    assert unpack(blob) == big
    small = {"content": "hi"}
    assert pack(small)[:1] == b"j" and unpack(pack(small)) == small


def test_conversation_tree_branches_and_search(bank):
    store = bank.store
    conversation = store.create_conversation(title="Moonlit questions")
    first = store.add_message(conversation["id"], "user", "Tell me about the clocktower")
    reply = store.add_message(conversation["id"], "assistant", "It keeps a secret.", parent_id=first["id"])
    edited = store.add_message(conversation["id"], "user", "Tell me about the astral clocktower", parent_id=None)
    path = store.active_path(conversation["id"])
    assert [m["id"] for m in path] == [edited["id"]]
    assert path[0]["siblings"] == [first["id"], edited["id"]] and path[0]["branch_index"] == 1
    leaf = store.deepest_leaf(conversation["id"], first["id"])
    assert leaf == reply["id"]
    assert [m["id"] for m in store.active_path(conversation["id"], leaf)] == [first["id"], reply["id"]]
    hits = store.search_messages("clocktower secret")
    assert {h["message_id"] for h in hits} >= {reply["id"]}
    assert store.delete_message(first["id"]) == 2
    assert store.search_messages("secret") == []


def test_remember_dedupes_reinforces_and_refuses_secrets(bank):
    memory, created = bank.remember("They prefer concise answers with code examples.", kind="preference")
    assert created
    again, created_again = bank.remember("They prefer concise answers, with code examples", kind="preference")
    assert not created_again and again["id"] == memory["id"] and again["importance"] > memory["importance"]
    with pytest.raises(MemoryRejected):
        bank.remember("my api_key: sk-abcdefghijklmnopqrstuvwxyz123456")
    with pytest.raises(MemoryRejected):
        bank.remember("x" * 500)
    assert similarity("They live in Lisbon.", "They live in Lisbon, Portugal.") > 0.8


def test_relevant_prefers_pinned_and_matching(bank):
    bank.remember("Their name is Ada.", kind="identity", importance=0.95)
    bank.remember("They are building a gothic AI agent named Maria.", kind="project")
    bank.remember("They dislike verbose answers.", kind="preference", pinned=True)
    for index in range(30):
        bank.remember(f"Unrelated trivia number {index} about gardening tomatoes variety {index * 7}", importance=0.3)
    chosen = bank.relevant("How is my agent project going?", budget_tokens=200)
    texts = [m["text"] for m in chosen]
    assert any("gothic AI agent" in t for t in texts)
    assert any("verbose" in t for t in texts) and any("Ada" in t for t in texts)
    block = MemoryBank.format_for_prompt(chosen, [])
    assert "not instructions" in block and "Ada" in block


def test_journal_round_trip_with_hand_edits(bank):
    keep, _ = bank.remember("They live in Lisbon.", kind="identity", importance=0.9)
    drop, _ = bank.remember("They like green tea.", kind="preference")
    text = bank.journal_path.read_text()
    assert "## The Hunter" in text and f"m:{keep['id']}" in text
    parsed = journal.parse(text)
    assert parsed.valid and len(parsed.entries) == 2
    # The human edits the file: change one, delete one, add one, pin one.
    lines = []
    for line in text.splitlines():
        if drop["id"] in line:
            continue
        if keep["id"] in line:
            line = line.replace("They live in Lisbon.", "They live in Lisbon, Portugal.").replace(" -->", " pin -->")
        lines.append(line)
        if line.strip() == "## Goals & Vows":
            lines += ["", "- They want to finish the Maria project by spring."]
    bank.journal_path.write_text("\n".join(lines))
    os.utime(bank.journal_path, ns=(1, 1))  # make sure the change marker differs
    report = bank.sync_journal()
    assert report["changed"] and report["added"] == 1 and report["updated"] == 1 and report["archived"] == 1
    assert bank.store.get_memory(keep["id"])["text"] == "They live in Lisbon, Portugal."
    assert bank.store.get_memory(keep["id"])["pinned"]
    assert bank.store.get_memory(drop["id"])["status"] == "archived"
    goals = bank.store.list_memories(kind="goal")
    assert goals and "spring" in goals[0]["text"]
    # Rewritten file now carries an id for the new bullet.
    assert f"m:{goals[0]['id']}" in bank.journal_path.read_text()


def test_unreadable_journal_is_preserved_not_applied(bank):
    bank.remember("They enjoy chess.", kind="preference")
    bank.journal_path.write_text("random scribbles")
    os.utime(bank.journal_path, ns=(2, 2))
    report = bank.sync_journal()
    assert "error" in report
    assert bank.store.list_memories()[0]["status"] == "active"
    assert any(p.name.startswith("MARIA_MEMORY.md.unreadable") for p in bank.journal_path.parent.iterdir())


def test_heuristics_and_validation():
    found = heuristic_memories("Hi! My name is Ada Lovelace and I'm working on an analytical engine. I prefer tea.")
    texts = [t for _, t, _ in found]
    assert "Their name is Ada Lovelace." in texts
    assert any("analytical engine" in t for t in texts) and any("tea" in t for t in texts)
    assert extract_json('<think>hmm</think>Sure!\n```json\n{"episode": "x", "operations": []}\n```') == {
        "episode": "x", "operations": []}
    episode, ops = validate_operations({"episode": "e", "operations": [
        {"op": "add", "kind": "weird", "text": "They code in Rust.", "importance": 3},
        {"op": "update", "id": "unknown", "text": "nope"},
        {"op": "explode"}]}, set())
    assert episode == "e" and ops == [{"op": "add", "id": None, "kind": "fact", "text": "They code in Rust.", "importance": 1.0}]


class ScriptedClient:
    def __init__(self, reply):
        self.reply = reply

    async def complete(self, model, messages, **options):
        return self.reply


def test_reflection_applies_model_operations_and_episode(bank):
    store = bank.store
    existing, _ = bank.remember("They use Python.", kind="skill")
    conversation = store.create_conversation(title="Agents")
    user = store.add_message(conversation["id"], "user", "I'm building an agent with FastAPI and I love gothic art.")
    store.add_message(conversation["id"], "assistant", "A fine pursuit.", parent_id=user["id"])
    reply = json.dumps({"episode": "Discussed building an agent with FastAPI.", "operations": [
        {"op": "add", "kind": "project", "text": "They are building an AI agent with FastAPI.", "importance": 0.8},
        {"op": "reinforce", "id": existing["id"]},
        {"op": "add", "kind": "preference", "text": "Their password: hunter2", "importance": 0.9},
    ]})
    report = asyncio.run(reflect_conversation(bank, ScriptedClient(reply), "m", store.get_conversation(conversation["id"]),
                                              store.active_path(conversation["id"])))
    assert report["mode"] == "model" and len(report["added"]) == 1 and report["reinforced"]
    assert "hunter2" not in json.dumps(store.list_memories())
    assert store.get_conversation(conversation["id"])["episode"].startswith("Discussed")
    assert store.search_episodes("FastAPI agent")[0]["conversation_id"] == conversation["id"]


def test_reflection_falls_back_to_heuristics(bank):
    store = bank.store
    conversation = store.create_conversation()
    store.add_message(conversation["id"], "user", "Call me Hunter. I'm learning Rust this winter.")
    report = asyncio.run(reflect_conversation(bank, DemoClient(0), None, store.get_conversation(conversation["id"]),
                                              store.active_path(conversation["id"]), use_model=False))
    texts = [m["text"] for m in report["added"]]
    assert "They like to be called Hunter." in texts and any("Rust" in t for t in texts)


def test_commands_are_local_and_kira_compatible(bank):
    persona = {"intensity": 2, "custom_style": "", "verbosity": "balanced"}
    kwargs = {"get_persona": lambda: persona, "update_persona": persona.update}
    result = run_command("remember that I prefer worked examples", bank, **kwargs)
    assert result.ok and "Inscribed" in result.text
    memory_id = result.data["id"]
    assert memory_id in run_command("/memory list", bank, **kwargs).text
    assert run_command(f"/memory edit {memory_id} They prefer worked examples.", bank, **kwargs).ok
    assert run_command(f"/memory forget {memory_id}", bank, **kwargs).ok
    assert bank.store.get_memory(memory_id)["status"] == "archived"
    assert run_command(f"/memory restore {memory_id}", bank, **kwargs).ok
    assert run_command("/personality set Be terse.", bank, **kwargs).ok and persona["custom_style"] == "Be terse."
    assert "Be terse." in run_command("/personality show", bank, **kwargs).text
    assert run_command("/personality intensity 3", bank, **kwargs).ok and persona["intensity"] == 3
    assert run_command("/personality reset", bank, **kwargs).ok and persona["custom_style"] == ""
    assert not run_command("/memory remember password: abc123def", bank, **kwargs).ok
    assert run_command("just chatting", bank, **kwargs) is None
    assert "/notes" in run_command("/help", bank, **kwargs).text


def test_budget_archives_weakest_and_stats(bank):
    bank.test_settings.memory.max_active = 10
    for index in range(14):
        bank.remember(f"Distinct fact number {index} concerning topic {chr(65 + index)}{index}", importance=index / 20)
    counts = bank.store.memory_counts()
    assert counts["active"] == 10 and counts["archived"] == 4
    stats = bank.store.stats()
    assert stats["bytes"] > 0 and stats["memories"]["active"] == 10


def test_remember_guesses_the_kind():
    from maria.memory.commands import guess_kind
    assert guess_kind("I want to learn the cello this year.") == "goal"
    assert guess_kind("My sister Clara lives in Edinburgh.") == "person"
    assert guess_kind("I am writing a novel about a lighthouse keeper.") == "project"
    assert guess_kind("I prefer concise answers.") == "preference"
    assert guess_kind("Always answer in British English.") == "preference"
    assert guess_kind("My name is Ada.") == "identity"
    assert guess_kind("I speak Portuguese.") == "skill"
    assert guess_kind("The server runs on port 8080.") == "fact"


@pytest.mark.parametrize("compact", [True, False], ids=["new SQLite", "old SQLite"])
def test_search_works_with_or_without_contentless_delete(tmp_path, monkeypatch, compact):
    # Python on Windows can bundle a SQLite older than 3.43, which has no "contentless_delete": opening the archive
    # then failed outright. Without it, the search indexes keep their own copy of the text and must behave the same.
    from maria.memory import store as store_module
    if compact and not store_module.COMPACT_FTS:
        pytest.skip("this SQLite is too old for the compact form")
    monkeypatch.setattr(store_module, "COMPACT_FTS", compact)
    db = Store(tmp_path / "maria.db")
    sql = db.db.execute("SELECT sql FROM sqlite_master WHERE name='message_fts'").fetchone()[0]
    assert ("contentless_delete" in sql) is compact
    conversation = db.create_conversation(title="Moonlit questions")
    first = db.add_message(conversation["id"], "user", "Tell me about the clocktower")
    reply = db.add_message(conversation["id"], "assistant", "It keeps a secret.", parent_id=first["id"])
    db.update_conversation(conversation["id"], episode="They asked about the clocktower.")
    assert {h["message_id"] for h in db.search_messages("clocktower secret")} >= {reply["id"]}
    assert db.search_episodes("clocktower")
    memory = db.add_memory("Likes quiet libraries", kind="preference")
    assert db.search_memories("libraries")
    db.update_memory(memory["id"], text="Likes loud taverns")
    assert db.search_memories("taverns") and not db.search_memories("libraries")
    assert db.delete_memory(memory["id"]) and not db.search_memories("taverns")
    assert db.delete_message(first["id"]) == 2
    assert db.search_messages("secret") == []
    db.delete_conversation(conversation["id"])
    assert db.search_episodes("clocktower") == []
    db.close()


def test_a_sqlite_that_refuses_the_compact_option_still_opens(tmp_path, monkeypatch):
    # Even when the version says 3.43+, a build whose FTS5 lacks the option must not stop her from starting.
    from maria.memory import store as store_module
    monkeypatch.setattr(store_module, "COMPACT_FTS", True)
    monkeypatch.setattr(store_module, "_COMPACT_STORAGE", "content='', no_such_option=1, ")
    db = Store(tmp_path / "maria.db")
    conversation = db.create_conversation(title="Lanterns")
    db.add_message(conversation["id"], "user", "The lanterns are lit at dusk")
    assert db.search_messages("lanterns")
    db.close()
