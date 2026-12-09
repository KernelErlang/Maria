import io
import json
import zipfile

import pytest
from starlette.testclient import TestClient

from maria.core import Maria
from maria.paths import Paths
from maria.server.app import create_app

TOKEN = "t" * 43
BASE = "http://127.0.0.1:7777"


@pytest.fixture
def client(tmp_path):
    maria = Maria(Paths.resolve(home=tmp_path / "home"))
    maria.update_settings({"ui": {"suggestions": False}, "memory": {"reflect": False}})
    application = create_app(maria, token=TOKEN, port=7777, hosts={"127.0.0.1:7777", "localhost:7777"})
    with TestClient(application, base_url=BASE) as test_client:
        test_client.maria = maria
        yield test_client


def auth(extra=None):
    return {"X-Maria-Token": TOKEN, **(extra or {})}


def test_requires_token_and_known_host(client):
    assert client.get("/api/ping").json()["maria"] is True
    assert client.get("/api/bootstrap").status_code == 401
    assert client.get("/api/bootstrap", headers={"X-Maria-Token": "wrong"}).status_code == 401
    assert client.get("/api/bootstrap", headers=auth({"Host": "evil.example:7777"})).status_code == 421
    assert client.get("/api/bootstrap", headers=auth()).status_code == 200


def test_cookie_login_and_csrf_header(client):
    page = client.get("/")
    assert page.status_code == 401 and "locked" in page.text.lower()
    response = client.get(f"/?token={TOKEN}", follow_redirects=False)
    assert response.status_code == 303 and "maria_7777" in response.headers["set-cookie"]
    assert "httponly" in response.headers["set-cookie"].lower() and "samesite=strict" in response.headers["set-cookie"].lower()
    client.cookies.set("maria_7777", TOKEN)
    page = client.get("/")
    assert page.status_code == 200 and TOKEN in page.text
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert client.get("/api/status").status_code == 200                     # cookie is enough to read
    assert client.post("/api/conversations", json={}).status_code == 403     # writes need X-Maria
    assert client.post("/api/conversations", json={}, headers={"X-Maria": "1"}).status_code == 200
    blocked = client.post("/api/conversations", json={}, headers={"X-Maria": "1", "Origin": "https://evil.example"})
    assert blocked.status_code == 403
    client.cookies.clear()


def read_events(client, run_id):
    events = []
    with client.stream("GET", f"/api/runs/{run_id}/events", headers=auth()) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("data:"):
                event = json.loads(line[5:])
                events.append(event)
                if event["type"] == "done":
                    break
    return events


def test_chat_round_trip_with_sse(client):
    started = client.post("/api/chat", json={"text": "Who are you?"}, headers=auth()).json()
    events = read_events(client, started["run_id"])
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done" and "text" in kinds
    conversation = client.get(f"/api/conversations/{started['conversation_id']}", headers=auth()).json()
    assert [m["role"] for m in conversation["messages"]] == ["user", "assistant"]
    exported = client.get(f"/api/conversations/{started['conversation_id']}/export?format=md", headers=auth())
    assert exported.status_code == 200 and "Who are you?" in exported.text
    as_json = client.get(f"/api/conversations/{started['conversation_id']}/export?format=json", headers=auth()).json()
    imported = client.post("/api/conversations/import", json=as_json, headers=auth()).json()
    copy = client.get(f"/api/conversations/{imported['id']}", headers=auth()).json()
    assert len(copy["messages"]) == 2
    search = client.get("/api/search?q=huntress", headers=auth()).json()
    assert search["messages"]


def test_attachments_and_dream(client):
    conversation = client.post("/api/conversations", json={"dream": True}, headers=auth()).json()
    assert conversation["id"].startswith("dream-")
    upload = client.post(f"/api/attachments?name=notes.md&conversation_id={conversation['id']}",
                         content=b"# Ledger\nThe moon is full.", headers=auth({"Content-Type": "text/markdown"}))
    assert upload.status_code == 200 and upload.json()["text_chars"] > 0
    started = client.post("/api/chat", json={"conversation_id": conversation["id"], "text": "Summarise the file",
                                             "attachments": [upload.json()["id"]]}, headers=auth()).json()
    read_events(client, started["run_id"])
    messages = client.get(f"/api/conversations/{conversation['id']}", headers=auth()).json()["messages"]
    assert messages[0]["meta"]["attachments"][0]["name"] == "notes.md"
    assert client.get("/api/conversations", headers=auth()).json()["conversations"] == []   # dreams are not listed
    bad = client.post("/api/attachments?name=evil.bin", content=b"\x00\x01\x02" * 10,
                      headers=auth({"Content-Type": "application/octet-stream"}))
    assert bad.status_code == 400


def test_memory_api(client):
    created = client.post("/api/memories", json={"text": "They love gothic architecture.", "kind": "preference"},
                          headers=auth()).json()
    memory_id = created["memory"]["id"]
    secret = client.post("/api/memories", json={"text": "my key is sk-abcdefghijklmnopqrstuvwxyz123456"}, headers=auth())
    assert secret.status_code == 400 and "secret" in secret.json()["detail"]
    listed = client.get("/api/memories", headers=auth()).json()
    assert any(m["id"] == memory_id for m in listed["memories"])
    client.patch(f"/api/memories/{memory_id}", json={"pinned": True}, headers=auth())
    assert client.get("/api/memories", headers=auth()).json()["memories"][0]["pinned"] is True
    journal = client.get("/api/memory/journal", headers=auth()).json()
    assert "gothic architecture" in journal["text"]
    assert client.delete(f"/api/memories/{memory_id}", headers=auth()).json()["ok"]
    exported = client.get("/api/memory/export", headers=auth()).json()
    assert exported["maria_memories"] == 1


def test_settings_validation_and_models(client):
    bad = client.patch("/api/settings", json={"persona": {"intensity": 9}}, headers=auth())
    assert bad.status_code == 422
    good = client.patch("/api/settings", json={"persona": {"intensity": 3}, "user_name": "Hunter"}, headers=auth())
    assert good.json()["persona"]["intensity"] == 3 and good.json()["user_name"] == "Hunter"
    models = client.get("/api/models", headers=auth()).json()
    assert any(m["ref"] == "demo/maria-echo" and m["available"] for m in models["models"])
    added = client.post("/api/providers", json={"name": "My Box", "base_url": "http://192.168.1.20:11434",
                                                "kind": "ollama", "models": ["llama3.2"]}, headers=auth()).json()
    assert added["id"] == "my-box"
    provider = next(p for p in added["settings"]["providers"] if p["id"] == "my-box")
    assert provider["locality_effective"] == "local"
    assert client.delete("/api/providers/ollama", headers=auth()).status_code == 400
    assert client.delete("/api/providers/my-box", headers=auth()).status_code == 200
    key = client.put("/api/providers/groq/key", json={"key": "gsk_testkey_1234567890"}, headers=auth()).json()
    groq = next(p for p in key["settings"]["providers"] if p["id"] == "groq")
    assert groq["key"]["present"] and "gsk_testkey" not in json.dumps(groq) and groq["enabled"]


def test_rituals_prompts_and_backup(client):
    ritual = client.post("/api/rituals", json={"title": "Evening", "prompt": "Summarise my day",
                                               "schedule": "daily@21:00"}, headers=auth()).json()
    assert ritual["next_run"] > 0
    assert client.post("/api/rituals", json={"title": "x", "prompt": "y", "schedule": "whenever"},
                       headers=auth()).status_code == 400
    listed = client.get("/api/rituals", headers=auth()).json()["rituals"]
    assert listed[0]["description"] == "every day at 21:00"
    prompt = client.post("/api/prompts", json={"title": "Critique", "body": "Critique this:"}, headers=auth()).json()
    assert client.get("/api/prompts", headers=auth()).json()["prompts"][0]["id"] == prompt["id"]
    client.maria.secrets.set("groq", "gsk_secret_value_123456")
    archive = zipfile.ZipFile(io.BytesIO(client.get("/api/backup", headers=auth()).content))
    assert "maria.db" in archive.namelist() and "secrets.json" not in archive.namelist()
    assert b"gsk_secret_value" not in b"".join(archive.read(n) for n in archive.namelist())


def test_notes_api(client, tmp_path):
    notes = tmp_path / "vault"
    notes.mkdir()
    (notes / "moon.md").write_text("# Moon\nThe blood moon rises.\n")
    client.patch("/api/settings", json={"vault": {"root": str(notes)}}, headers=auth())
    tree = client.get("/api/notes/tree", headers=auth()).json()
    assert tree["connected"] and tree["tree"][0]["path"] == "moon.md"
    assert "blood moon" in client.get("/api/notes/read?path=moon.md", headers=auth()).json()["content"]
    assert client.get("/api/notes/read?path=../etc/passwd.md", headers=auth()).status_code == 400
    saved = client.post("/api/notes/save", json={"path": "new/idea.md", "content": "# Idea\n"}, headers=auth()).json()
    assert saved["status"] == "created" and (notes / "new" / "idea.md").exists()
    edited = client.post("/api/notes/save", json={"path": "moon.md", "content": "# Moon\nChanged.\n"}, headers=auth()).json()
    assert edited["status"] == "edited" and edited["backup"]
    stats = client.post("/api/notes/index/rebuild", headers=auth()).json()
    assert isinstance(stats, dict)


def test_approvals_endpoint(client):
    assert client.post("/api/approvals/nope", json={"decision": "allow"}, headers=auth()).status_code == 404
    assert client.get("/api/approvals", headers=auth()).json() == {"approvals": []}


def test_bare_maria_serves_without_rotating_the_token(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from maria import cli
    import maria.server.launch as launch

    seen = {}

    def fake_serve(paths, **options):
        seen.update(options)
        return 0

    def no_rotation(*args, **kwargs):
        raise AssertionError("a bare `maria` must not forge a new token")

    monkeypatch.setattr(launch, "serve", fake_serve)
    monkeypatch.setattr(launch, "load_token", no_rotation)
    result = CliRunner().invoke(cli.app, ["--home", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert seen["port"] == 7777 and seen["desktop"] is False and seen["lan"] is False


def test_index_rebuild_explains_why_a_cloud_embedder_was_not_used(client, tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "garden.md").write_text("The moonflowers bloom only at night.\n", encoding="utf-8")
    client.maria.update_settings({"vault": {"root": str(notes), "retrieval": "hybrid",
                                            "embedding_model": "openrouter/some-embedder"}})
    result = client.post("/api/notes/index/rebuild", headers=auth({"X-Maria": "1"})).json()
    assert result["mode"] == "lexical" and result["embedded"] == 0
    assert "cloud model" in result["notice"]


def test_divide_mode_and_tier_suggestion(client):
    suggested = client.get("/api/divide/suggest", headers=auth()).json()
    assert set(suggested["tiers"]) == {"strong", "standard", "light"}
    assert all(isinstance(refs, list) for refs in suggested["tiers"].values())
    saved = client.patch("/api/settings", json={"divide": {"strong": ["demo/maria-echo"], "parallel": 3}},
                         headers=auth()).json()
    assert saved["divide"]["strong"] == ["demo/maria-echo"] and saved["divide"]["parallel"] == 3
    assert client.patch("/api/settings", json={"divide": {"parallel": 9}}, headers=auth()).status_code == 422
    started = client.post("/api/chat", json={"text": "Plan a small feast for four", "mode": "divide"}, headers=auth())
    assert started.status_code == 200
    events = read_events(client, started.json()["run_id"])
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done" and "division" in kinds


def test_let_her_rest_stops_only_a_server_started_by_maria(client):
    assert client.post("/api/rest", headers={"X-Maria": "1"}).status_code == 401          # never without the token
    assert client.post("/api/rest", headers=auth()).status_code == 409                    # no launcher: nothing to stop
    stopped = []
    client.app.state.rest = lambda: stopped.append(True)
    assert client.post("/api/rest", headers=auth()).json() == {"resting": True}
    import time
    deadline = time.time() + 3
    while not stopped and time.time() < deadline:
        client.get("/api/ping")
        time.sleep(0.1)
    assert stopped == [True]
