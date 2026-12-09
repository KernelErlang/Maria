"""The Archive (Kira parity): guarded paths, approvals, stale checks, backups, hybrid search, grounding."""
from __future__ import annotations

import asyncio
import json
import os

import pytest

from maria.llm.client import DemoClient
from maria.vault.grounding import GroundingError, excerpts, locate, messages_for, parse_answer, render
from maria.vault.retrieval import NoteIndex, RetrievalError, chunk
from maria.vault.vault import Vault, VaultError


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "notes"
    (root / "Reading").mkdir(parents=True)
    (root / "Transformers.md").write_text("# Transformers\n\nSelf-attention lets each token weigh other tokens.\n")
    (root / "Reading" / "Krishnamurti.md").write_text("# Krishnamurti\n\n- Observe a thought without judging it.\n")
    (root / "AI Agents.md").write_text("# AI Agents\n\nAn agent loop validates tool arguments before running tools.\n")
    (root / ".obsidian").mkdir()
    (root / ".obsidian" / "hidden.md").write_text("secret")
    (root / "passwords.md").write_text("nope")
    return Vault(root, tmp_path / "backups")


def test_listing_skips_hidden_sensitive_and_links(vault, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("outside")
    if hasattr(os, "symlink"):
        os.symlink(outside, vault.root / "link.md")
        # A hard link inside the folder could alias a file outside it: both names are refused.
        os.link(outside, vault.root / "alias.md")
    notes = vault.list_notes()
    assert notes == ["AI Agents.md", "Reading/Krishnamurti.md", "Transformers.md"]
    assert vault.tree()[0]["type"] == "folder"


@pytest.mark.parametrize("bad", ["../escape.md", "/etc/passwd.md", "C:/x.md", "a/../../b.md", ".env.md",
                                 "secrets.md", "CON.md", "note.exe", "x\x00.md", "Reading//x.md", "id_rsa.md"])
def test_unsafe_paths_are_refused(vault, bad):
    with pytest.raises(VaultError):
        vault.clean(bad)


def test_read_page_and_search_modes(vault):
    page = vault.read_page("Transformers.md", 0, 10)
    assert page["next_offset"] == 10 and page["total_chars"] > 10
    exact = vault.search("self-attention")
    assert exact[0]["path"] == "Transformers.md" and exact[0]["matches"][0]["line"] == 3
    fallback = vault.search("validates agent arguments")
    assert fallback[0]["path"] == "AI Agents.md" and fallback[0]["match"] == "keywords"
    assert vault.search("validates agent arguments", literal_only=True) == []
    assert vault.last_search["complete"]


def test_create_never_overwrites_and_creates_folders_after_commit(vault):
    proposal = vault.propose_create("Plans/New Moon.md", "# New Moon\n")
    assert "+# New Moon" in proposal.diff and not (vault.root / "Plans").exists()
    assert vault.commit(proposal)["status"] == "created"
    assert (vault.root / "Plans" / "New Moon.md").read_text() == "# New Moon\n"
    with pytest.raises(VaultError):
        vault.propose_create("Transformers.md", "x")
    clash = vault.propose_create("Late.md", "a")
    (vault.root / "Late.md").write_text("someone else")
    with pytest.raises(VaultError):
        vault.commit(clash)
    assert (vault.root / "Late.md").read_text() == "someone else"


def test_edit_operations_backups_and_stale_rejection(vault, tmp_path):
    original = (vault.root / "AI Agents.md").read_bytes()
    proposal = vault.propose_edit("AI Agents.md", "insert_after", "\nAlways ask before writing.", old_text="before running tools.")
    result = vault.commit(proposal)
    assert result["status"] == "edited"
    assert open(result["backup"], "rb").read() == original
    assert "Always ask before writing." in (vault.root / "AI Agents.md").read_text()
    with pytest.raises(VaultError):
        vault.propose_edit("AI Agents.md", "replace", "x", old_text="not present anywhere")
    stale = vault.propose_edit("Transformers.md", "append", "\nMore.\n")
    (vault.root / "Transformers.md").write_text("changed by hand")
    with pytest.raises(VaultError):
        vault.commit(stale)
    assert (vault.root / "Transformers.md").read_text() == "changed by hand"
    crlf = vault.root / "Windows.md"
    crlf.write_bytes(b"line one\r\nline two\r\n")
    vault.commit(vault.propose_edit("Windows.md", "append", "line three\n"))
    assert crlf.read_bytes() == b"line one\r\nline two\r\nline three\r\n"


def test_backup_must_be_outside_root(tmp_path):
    root = tmp_path / "n"
    root.mkdir()
    with pytest.raises(VaultError):
        Vault(root, root / "backups")
    with pytest.raises(VaultError):
        Vault(tmp_path / "missing", tmp_path / "b")


def test_chunking_keeps_exact_offsets_and_lines():
    content = "# Title\n\n" + ("A sentence about clocks. " * 60) + "\n\n## Second\n\nTail text.\n"
    pieces = list(chunk(content, size=300))
    assert "".join(p[5] for p in pieces) == content
    for start, end, first, last, heading, text in pieces:
        assert content[start:end] == text and first <= last
    assert pieces[-1][4] == "Second"


def _embedder():
    demo = DemoClient(0)

    async def embed(texts, task):
        return await demo.embed("toy", texts)
    return embed


@pytest.mark.parametrize("hybrid", [False, True])
def test_index_search_refreshes_and_verifies(vault, tmp_path, hybrid):
    index = NoteIndex(vault, tmp_path / "index", embed=_embedder() if hybrid else None, identity="toy")
    result = asyncio.run(index.search("How does self-attention weigh tokens?"))
    assert result.passages and result.passages[0].path == "Transformers.md"
    assert result.stats["mode"] == ("hybrid" if hybrid else "lexical")
    index.verify(result)
    (vault.root / "Transformers.md").write_text("# Transformers\n\nRewritten entirely.\n")
    with pytest.raises(RetrievalError):
        index.verify(result)
    again = asyncio.run(index.search("rewritten"))
    assert again.stats["changed"] == 1 and again.passages[0].text.startswith("# Transformers")
    (vault.root / "Transformers.md").unlink()
    gone = asyncio.run(index.search("rewritten"))
    assert all(p.path != "Transformers.md" for p in gone.passages) and gone.stats["removed"] == 1
    index.clear()
    assert not index.path.exists()


def test_index_must_live_outside_notes(vault):
    with pytest.raises(RetrievalError):
        NoteIndex(vault, vault.root / "index")


def test_grounded_answers_verify_quotes(vault, tmp_path):
    index = NoteIndex(vault, tmp_path / "index")
    result = asyncio.run(index.search("agent loop tool arguments"))
    source = result.passages[0]
    assert source.path == "AI Agents.md"
    good = json.dumps({"claims": [{"text": "Agent loops validate arguments first.", "sources": [source.id],
                                   "quotes": ["validates  tool arguments before running tools"]}], "insufficient": False})
    claims = parse_answer(good, result)
    assert claims[0]["citations"][0]["start_line"] == 3
    assert "AI Agents.md:L3" in render(claims)
    with pytest.raises(GroundingError):
        parse_answer(json.dumps({"claims": [{"text": "x", "sources": [source.id], "quotes": ["invented words entirely"]}]}), result)
    with pytest.raises(GroundingError):
        parse_answer(json.dumps({"claims": [{"text": "x", "sources": ["S9"], "quotes": ["validates tool"]}]}), result)
    assert parse_answer('{"claims": [], "insufficient": true}', result) is None
    assert "do not answer" in render(None)
    assert "AI Agents.md:L" in excerpts(result, "test")
    assert messages_for("q", result)[1]["content"].startswith("{")
    assert locate("weigh \u201cother\u201d", 'weigh "other"') == (0, 13)
