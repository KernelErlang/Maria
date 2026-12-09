"""Granted folders: she uses only what is granted, read only or read and write, enforced on every operation."""
import asyncio
import json
import os

import pytest
from starlette.testclient import TestClient

from maria.config import VaultSettings
from maria.server.app import create_app
from maria.vault.library import Library
from maria.vault.retrieval import NoteIndex
from maria.vault.vault import Vault, VaultError

from test_agent import Scripted, call, text, turn


@pytest.fixture
def folders(tmp_path):
    notes = tmp_path / "Notes"
    research = tmp_path / "Research"
    (notes / "Daily").mkdir(parents=True)
    research.mkdir()
    (notes / "Plan.md").write_text("# Plan\nThe lanterns are lit at dusk.\n")
    (notes / "Daily" / "Monday.md").write_text("Walked to the tower.\n")
    (research / "Paper.md").write_text("# Paper\nThe lanterns burn whale oil.\n")
    return notes, research, tmp_path / "backups"


# -- one folder ---------------------------------------------------------------------------------------------------------
def test_a_read_only_folder_can_be_read_but_never_changed(folders):
    notes, _, backups = folders
    vault = Vault(notes, backups, access="read")
    assert vault.read("Plan.md")["content"].startswith("# Plan") and "Plan.md" in vault.list_notes()
    assert not vault.writable and "read only" in vault.access_note
    for attempt in (lambda: vault.propose_create("New.md", "x"),
                    lambda: vault.propose_edit("Plan.md", "append", "more")):
        with pytest.raises(VaultError, match="read-only"):
            attempt()
    assert sorted(p.name for p in notes.iterdir()) == ["Daily", "Plan.md"]


def test_a_grant_taken_back_while_the_user_decides_writes_nothing(folders):
    notes, _, backups = folders
    proposal = Vault(notes, backups, access="write").propose_edit("Plan.md", "append", "Extra line.\n")
    with pytest.raises(VaultError, match="read-only"):
        Vault(notes, backups, access="read").commit(proposal)        # the grant became read only meanwhile
    assert "Extra" not in (notes / "Plan.md").read_text()


def test_a_change_is_written_only_into_the_folder_it_was_previewed_in(folders):
    notes, research, backups = folders
    proposal = Library([Vault(notes, backups, access="write")]).propose_create("Ideas.md", "# Ideas\n")
    swapped = Library([Vault(research, backups, access="write")])        # the grant was replaced meanwhile
    with pytest.raises(VaultError, match="changed since this change was previewed"):
        swapped.commit(proposal)
    assert not (research / "Ideas.md").exists() and not (notes / "Ideas.md").exists()


def test_a_write_grant_the_system_refuses_is_treated_as_read_only(folders, monkeypatch):
    notes, _, backups = folders
    monkeypatch.setattr(os, "access", lambda path, mode: mode != os.W_OK)
    vault = Vault(notes, backups, access="write")
    assert not vault.writable and "no write permission" in vault.access_note
    with pytest.raises(VaultError, match="no permission to write"):
        vault.propose_create("New.md", "x")


# -- several folders ------------------------------------------------------------------------------------------------------
def test_several_folders_each_keep_their_own_access(folders):
    notes, research, backups = folders
    library = Library([Vault(notes, backups, access="write"), Vault(research, backups, access="read")])
    assert library.list_notes() == ["Notes/Daily/Monday.md", "Notes/Plan.md", "Research/Paper.md"]
    assert library.read("Research/Paper.md")["path"] == "Research/Paper.md"
    assert [f["writable"] for f in library.folders()] == [True, False] and library.writable
    tree = library.tree()
    assert [(n["name"], n["access"]) for n in tree] == [("Notes", "write"), ("Research", "read")]
    assert tree[1]["children"][0]["path"] == "Research/Paper.md"
    assert "'Research': read only" in library.describe_for_model()

    with pytest.raises(VaultError, match="begin with one of the granted folders"):
        library.read("Elsewhere/Paper.md")
    with pytest.raises(VaultError, match="read-only"):
        library.propose_edit("Research/Paper.md", "append", "x")

    proposal = library.propose_create("Notes/Ideas.md", "# Ideas\n")
    assert proposal.public()["path"] == "Notes/Ideas.md" and "b/Notes/Ideas.md" in proposal.diff
    assert library.commit(proposal) == {"status": "created", "path": "Notes/Ideas.md"}
    assert (notes / "Ideas.md").read_text() == "# Ideas\n" and not (research / "Ideas.md").exists()


def test_search_spans_every_granted_folder(folders):
    notes, research, backups = folders
    library = Library([Vault(notes, backups, access="write"), Vault(research, backups, access="read")])
    results = library.search("lanterns")
    assert {r["path"] for r in results} == {"Notes/Plan.md", "Research/Paper.md"}
    assert library.last_search["mode"] == "exact" and library.last_search["total"] == 3


def test_the_passage_index_covers_every_folder_and_lives_outside_them(folders, tmp_path):
    notes, research, backups = folders
    library = Library([Vault(notes, backups), Vault(research, backups, access="read")])
    index = NoteIndex(library, tmp_path / "index")
    result = asyncio.run(index.search("what do the lanterns burn"))
    assert any(p.path == "Research/Paper.md" for p in result.passages)
    with pytest.raises(Exception, match="outside the notes folders"):
        NoteIndex(library, research / "index")


# -- settings and the application ----------------------------------------------------------------------------------------
def test_the_older_single_folder_setting_becomes_a_read_and_write_grant():
    settings = VaultSettings.model_validate({"root": "/tmp/notes", "folders": [{"path": "/tmp/research"}]})
    assert [(g.path, g.access) for g in settings.folders] == [("/tmp/notes", "write"), ("/tmp/research", "read")]
    assert settings.root is None
    kept = VaultSettings.model_validate({"root": "/tmp/notes", "folders": [{"path": "/tmp/notes"}]})
    assert [(g.path, g.access) for g in kept.folders] == [("/tmp/notes", "read")]     # an explicit grant wins
    with pytest.raises(Exception):
        VaultSettings.model_validate({"folders": [{"path": "/tmp/x", "label": "a/b"}]})


def test_her_own_folders_and_overlapping_grants_are_refused(make_app, folders):
    notes, research, _ = folders
    app = make_app(vault={"folders": [{"path": str(notes), "access": "write"},
                                      {"path": str(notes / "Daily"), "access": "read"},
                                      {"path": str(app_data := notes.parent / "home" / "data")},
                                      {"path": str(research), "access": "read"},
                                      {"path": str(notes.parent / "missing")}]})
    app_data.mkdir(parents=True, exist_ok=True)
    library = app.vault
    assert [v.label for v in library.vaults] == ["Notes", "Research"]            # the good grants still work
    errors = {p["path"]: p["error"] for p in app.folder_problems}
    assert "overlaps another granted folder" in errors[str(notes / "Daily")]
    assert "Maria's own private folders" in errors[str(app_data)]
    assert "does not exist" in errors[str(notes.parent / "missing")]
    status = app.status()["vault"]
    assert status["ok"] and [f["access"] for f in status["folders"]] == ["write", "read"]


def test_write_tools_are_not_offered_when_every_folder_is_read_only(make_app, folders):
    notes, research, _ = folders
    app = make_app(vault={"folders": [{"path": str(notes)}, {"path": str(research)}]})
    names = {spec.name for spec in app.tools.available(veil="open", locality="local")}
    assert {"list_notes", "read_note", "search_notes"} <= names and not {"create_note", "edit_note"} & names
    app.update_settings({"vault": {"folders": [{"path": str(notes), "access": "write"}, {"path": str(research)}]}})
    names = {spec.name for spec in app.tools.available(veil="open", locality="local")}
    assert {"create_note", "edit_note"} <= names


def test_a_model_cannot_write_into_a_read_only_folder(make_app, folders):
    notes, research, _ = folders
    attempt = call("edit_note", {"path": "Research/Paper.md", "operation": "append", "text": "Forged."})
    client = Scripted([attempt], [text("I may not change that folder.")])
    app = make_app({"local": client}, vault={"folders": [{"path": str(notes), "access": "write"},
                                                          {"path": str(research), "access": "read"}]})

    async def scenario():
        conversation = app.new_conversation()
        run = await turn(app, conversation["id"], "add a line to my paper", approve="allow")
        assert not any(e["type"] == "approval" for e in run.events)                 # nothing even reached approval
        assert "read-only" in client.calls[1]["messages"][-1]["content"]
        assert "Forged" not in (research / "Paper.md").read_text()
        system = client.calls[0]["messages"][0]["content"]
        assert "'Research': read only" in system and "'Notes': read and write" in system
    asyncio.run(scenario())


def test_the_archive_api_follows_each_folders_grant(make_app, folders):
    notes, research, _ = folders
    app = make_app(vault={"folders": [{"path": str(notes), "access": "write"},
                                      {"path": str(research), "access": "read"}]})
    token = "t" * 43
    application = create_app(app, token=token, port=7777, hosts={"127.0.0.1:7777"}, manage_lifecycle=False)
    with TestClient(application, base_url="http://127.0.0.1:7777") as client:
        headers = {"X-Maria-Token": token}
        tree = client.get("/api/notes/tree", headers=headers).json()
        assert [g["access"] for g in tree["grants"]] == ["write", "read"] and tree["writable"]
        note = client.get("/api/notes/read", params={"path": "Research/Paper.md"}, headers=headers).json()
        assert note["writable"] is False and note["folder"] == "Research"
        refused = client.post("/api/notes/save", json={"path": "Research/Paper.md", "content": "Forged."},
                              headers=headers)
        assert refused.status_code == 403 and "read only" in refused.json()["detail"]
        assert "Forged" not in (research / "Paper.md").read_text()
        saved = client.post("/api/notes/save", json={"path": "Notes/Plan.md", "content": "# Plan\nRevised.\n"},
                            headers=headers)
        assert saved.status_code == 200 and (notes / "Plan.md").read_text() == "# Plan\nRevised.\n"
        assert json.loads(json.dumps(tree))["single"] is False


def test_only_hidden_or_sensitive_folders_are_refused_not_ordinary_parents(tmp_path):
    for folder in (tmp_path / "Private" / "Notes", tmp_path / "secrets" / "Journal"):   # e.g. macOS's /private/tmp
        folder.mkdir(parents=True)
        assert Vault(folder, tmp_path / "backups").root == folder
    for refused in (tmp_path / ".config" / "Notes", tmp_path / "Work" / "secrets", tmp_path / ".hidden"):
        refused.mkdir(parents=True)
        with pytest.raises(VaultError, match="Hidden or sensitive"):
            Vault(refused, tmp_path / "backups")
