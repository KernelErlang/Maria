"""Maria's archive: one compact SQLite file for conversations and memories.

Storage is kept small on purpose:

* message bodies are JSON, zlib-compressed when that helps (about 1.6x for ordinary prose, more for code
  and tool output; all in, about 0.8 KB per message with the search index);
* full-text search uses a *contentless* FTS5 index (the words are indexed but
  the text is not stored twice);
* memories are short (<= 400 chars) and capped; old, unimportant ones are
  archived and eventually dropped;
* ``secure_delete`` overwrites forgotten data and the file is vacuumed when
  much of it is free space.

Conversations form a tree (``parent_id``) so edits and regenerations become
branches you can switch between, like pages torn from and returned to a journal.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
import uuid
import zlib
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 1

# Search indexes that keep no copy of the text (and can still delete rows) need SQLite 3.43 or newer. Python on
# Windows and older Linux systems can bundle an older SQLite, which fails with "contentless_delete": there the
# indexes are ordinary tables that keep their own copy of the text. They behave the same and cost a little disk.
COMPACT_FTS = sqlite3.sqlite_version_info >= (3, 43, 0)
_COMPACT_STORAGE = "content='', contentless_delete=1, "

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    updated REAL NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0,
    veil TEXT NOT NULL DEFAULT 'ask',
    model TEXT NOT NULL DEFAULT '',
    leaf_id TEXT,
    summary TEXT NOT NULL DEFAULT '',
    summary_upto TEXT,
    episode TEXT NOT NULL DEFAULT '',
    reflected_count INTEGER NOT NULL DEFAULT 0,
    tags TEXT NOT NULL DEFAULT '[]',
    settings TEXT NOT NULL DEFAULT '{}',
    origin TEXT NOT NULL DEFAULT 'chat'
);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    parent_id TEXT,
    role TEXT NOT NULL,
    body BLOB NOT NULL,
    created REAL NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    tokens INTEGER NOT NULL DEFAULT 0,
    pinned INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ok'
);
CREATE INDEX IF NOT EXISTS messages_conversation ON messages(conversation_id, created);
CREATE INDEX IF NOT EXISTS messages_parent ON messages(parent_id);
CREATE VIRTUAL TABLE IF NOT EXISTS message_fts USING fts5(
    text, {fts_storage}tokenize='porter unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE IF NOT EXISTS episode_fts USING fts5(
    text, {fts_storage}tokenize='porter unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'fact',
    text TEXT NOT NULL,
    importance REAL NOT NULL DEFAULT 0.6,
    confidence REAL NOT NULL DEFAULT 0.8,
    created REAL NOT NULL,
    updated REAL NOT NULL,
    last_used REAL NOT NULL DEFAULT 0,
    uses INTEGER NOT NULL DEFAULT 0,
    pinned INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'user',
    status TEXT NOT NULL DEFAULT 'active',
    vector BLOB
);
CREATE INDEX IF NOT EXISTS memories_status ON memories(status, importance);
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    text, kind UNINDEXED, tokenize='porter unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS attachments (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    mime TEXT NOT NULL,
    size INTEGER NOT NULL,
    data BLOB NOT NULL,
    text_preview TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS prompts (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '[]',
    uses INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS rituals (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    prompt TEXT NOT NULL,
    schedule TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    model TEXT NOT NULL DEFAULT '',
    conversation_id TEXT,
    last_run REAL NOT NULL DEFAULT 0,
    next_run REAL NOT NULL DEFAULT 0,
    last_status TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS consents (
    conversation_id TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    created REAL NOT NULL,
    PRIMARY KEY (conversation_id, provider_id)
);
CREATE TABLE IF NOT EXISTS model_caps (ref TEXT PRIMARY KEY, data TEXT NOT NULL, updated REAL NOT NULL);
"""

MEMORY_KINDS = ("identity", "preference", "project", "person", "goal", "skill", "fact", "other")
MAX_MEMORY_TEXT = 400


def new_id(size: int = 16) -> str:
    return uuid.uuid4().hex[:size]


def pack(obj: Any) -> bytes:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > 160:
        compressed = zlib.compress(raw, 6)
        if len(compressed) < len(raw) - 8:
            return b"z" + compressed
    return b"j" + raw


def unpack(blob: bytes | memoryview | None) -> Any:
    if blob is None:
        return None
    blob = bytes(blob)
    if blob[:1] == b"z":
        return json.loads(zlib.decompress(blob[1:]).decode("utf-8"))
    if blob[:1] == b"j":
        return json.loads(blob[1:].decode("utf-8"))
    return json.loads(blob.decode("utf-8"))


def plain_text(content: Any) -> str:
    """Searchable text from string or multi-part (text + image) content."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text")
    return ""


def fts_query(text: str, limit_terms: int = 16) -> str | None:
    """Turn free text into a safe FTS5 OR-query of quoted terms."""
    words: list[str] = []
    for word in re.findall(r"[\w']+", text.casefold()):
        word = word.strip("'")
        if len(word) < 2 or word in _STOP or word in words:
            continue
        words.append(word)
        if len(words) >= limit_terms:
            break
    if not words:
        return None
    return " OR ".join('"' + w.replace('"', "") + '"' for w in words)


_STOP = frozenset(
    "a an and are as at be been but by can could did do does for from had has have how i if in into is it its "
    "just me my of on or our please so tell than that the their them then there these they this those to too "
    "was we were what when where which who why will with would you your yours i'm im it's dont don't".split())


def snippet(text: str, query: str, width: int = 180) -> str:
    """A window of ``text`` around the first query term (FTS5 contentless has no snippet())."""
    terms = [t for t in re.findall(r"\w+", query.casefold()) if len(t) > 2 and t not in _STOP]
    lowered = text.casefold()
    position = min((lowered.find(t[:6]) for t in terms if lowered.find(t[:6]) >= 0), default=0)
    start = max(0, position - width // 3)
    end = min(len(text), start + width)
    piece = re.sub(r"\s+", " ", text[start:end]).strip()
    return ("…" if start else "") + piece + ("…" if end < len(text) else "")


# Files that are zip archives already (Office documents): stored as they are.
ALREADY_PACKED = frozenset({
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/zip",
})


class Store:
    """Thread-safe facade over one SQLite connection. Use ``":memory:"`` for dreams."""

    def __init__(self, path: Path | str):
        self.path = path
        self._lock = threading.RLock()
        memory = str(path) == ":memory:"
        if not memory:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        with self._lock:
            if not memory:
                self.db.execute("PRAGMA auto_vacuum=INCREMENTAL")
                self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA secure_delete=ON")
            self.db.execute("PRAGMA trusted_schema=OFF")
            try:
                self.db.executescript(_SCHEMA.replace("{fts_storage}", _COMPACT_STORAGE if COMPACT_FTS else ""))
            except sqlite3.OperationalError as exc:
                # A SQLite that reports 3.43 but whose FTS5 lacks the option (some builds): use ordinary indexes
                # rather than refuse to start. Tables already made are kept (IF NOT EXISTS).
                if not COMPACT_FTS or "option" not in str(exc):
                    raise
                self.db.executescript(_SCHEMA.replace("{fts_storage}", ""))
            if self.meta("schema_version") is None:
                self.set_meta("schema_version", str(SCHEMA_VERSION))
        if not memory:
            try:
                Path(path).chmod(0o600)
            except OSError:
                pass

    # -- plumbing -------------------------------------------------------
    def _rows(self, sql: str, args: Iterable = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self.db.execute(sql, tuple(args)).fetchall()

    def _one(self, sql: str, args: Iterable = ()) -> sqlite3.Row | None:
        with self._lock:
            return self.db.execute(sql, tuple(args)).fetchone()

    def _exec(self, sql: str, args: Iterable = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.db.execute(sql, tuple(args))

    class _Tx:
        def __init__(self, store: "Store"):
            self.store = store

        def __enter__(self):
            self.store._lock.acquire()
            try:
                self.store.db.execute("BEGIN IMMEDIATE")
            except BaseException:
                self.store._lock.release()
                raise
            return self.store.db

        def __exit__(self, kind, value, trace):
            try:
                self.store.db.execute("COMMIT" if kind is None else "ROLLBACK")
            finally:
                self.store._lock.release()

    def tx(self) -> "_Tx":
        return Store._Tx(self)

    def meta(self, key: str, default: str | None = None) -> str | None:
        row = self._one("SELECT value FROM meta WHERE key=?", (key,))
        return row[0] if row else default

    def set_meta(self, key: str, value: str) -> None:
        self._exec("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))

    def close(self) -> None:
        with self._lock:
            self.db.close()

    # -- conversations --------------------------------------------------
    @staticmethod
    def _conversation(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        data = dict(row)
        data["tags"] = json.loads(data.get("tags") or "[]")
        data["settings"] = json.loads(data.get("settings") or "{}")
        data["pinned"] = bool(data["pinned"])
        data["archived"] = bool(data["archived"])
        return data

    def create_conversation(self, *, title: str = "", veil: str = "ask", model: str = "",
                            settings: dict | None = None, origin: str = "chat", conversation_id: str | None = None) -> dict:
        now = time.time()
        conversation_id = conversation_id or new_id()
        self._exec("INSERT INTO conversations(id, title, created, updated, veil, model, settings, origin) VALUES (?,?,?,?,?,?,?,?)",
                   (conversation_id, title[:200], now, now, veil, model, json.dumps(settings or {}), origin))
        return self.get_conversation(conversation_id)

    def get_conversation(self, conversation_id: str) -> dict | None:
        return self._conversation(self._one("SELECT * FROM conversations WHERE id=?", (conversation_id,)))

    def list_conversations(self, *, archived: bool | None = False, query: str | None = None, limit: int = 300,
                           origin: str | None = None) -> list[dict]:
        clauses, args = [], []
        if archived is not None:
            clauses.append("c.archived=?")
            args.append(int(archived))
        if origin:
            clauses.append("c.origin=?")
            args.append(origin)
        if query:
            clauses.append("(c.title LIKE ? OR c.episode LIKE ?)")
            args += [f"%{query}%", f"%{query}%"]
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._rows(
            f"SELECT c.*, (SELECT count(*) FROM messages m WHERE m.conversation_id=c.id) AS message_count "
            f"FROM conversations c {where} ORDER BY c.pinned DESC, c.updated DESC LIMIT ?", (*args, limit))
        result = []
        for row in rows:
            data = self._conversation(row)
            data.pop("summary", None)
            result.append(data)
        return result

    _CONV_FIELDS = {"title", "pinned", "archived", "veil", "model", "leaf_id", "summary", "summary_upto",
                    "episode", "reflected_count", "tags", "settings", "updated"}

    def update_conversation(self, conversation_id: str, **fields: Any) -> dict | None:
        fields = {k: v for k, v in fields.items() if k in self._CONV_FIELDS}
        if not fields:
            return self.get_conversation(conversation_id)
        if "tags" in fields:
            fields["tags"] = json.dumps(fields["tags"])
        if "settings" in fields:
            fields["settings"] = json.dumps(fields["settings"])
        for key in ("pinned", "archived"):
            if key in fields:
                fields[key] = int(bool(fields[key]))
        if "title" in fields:
            fields["title"] = str(fields["title"])[:200]
        touch = fields.pop("_touch", True)
        if touch and "updated" not in fields and set(fields) - {"pinned", "archived"}:
            fields["updated"] = time.time()
        assignments = ", ".join(f"{key}=?" for key in fields)
        with self.tx() as db:
            db.execute(f"UPDATE conversations SET {assignments} WHERE id=?", (*fields.values(), conversation_id))
            if "episode" in fields:
                row = db.execute("SELECT rowid FROM conversations WHERE id=?", (conversation_id,)).fetchone()
                if row:
                    db.execute("DELETE FROM episode_fts WHERE rowid=?", (row[0],))
                    if fields["episode"]:
                        db.execute("INSERT INTO episode_fts(rowid, text) VALUES (?, ?)", (row[0], fields["episode"]))
        return self.get_conversation(conversation_id)

    def delete_conversation(self, conversation_id: str) -> None:
        with self.tx() as db:
            for row in db.execute("SELECT rowid FROM messages WHERE conversation_id=?", (conversation_id,)).fetchall():
                db.execute("DELETE FROM message_fts WHERE rowid=?", (row[0],))
            row = db.execute("SELECT rowid FROM conversations WHERE id=?", (conversation_id,)).fetchone()
            if row:
                db.execute("DELETE FROM episode_fts WHERE rowid=?", (row[0],))
            db.execute("DELETE FROM messages WHERE conversation_id=?", (conversation_id,))
            db.execute("DELETE FROM consents WHERE conversation_id=?", (conversation_id,))
            db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))

    # -- messages -------------------------------------------------------
    @staticmethod
    def _message(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        body = unpack(row["body"]) or {}
        return {"id": row["id"], "conversation_id": row["conversation_id"], "parent_id": row["parent_id"],
                "role": row["role"], "content": body.get("content", ""), "meta": body.get("meta", {}),
                "created": row["created"], "model": row["model"], "tokens": row["tokens"],
                "pinned": bool(row["pinned"]), "status": row["status"]}

    def add_message(self, conversation_id: str, role: str, content: Any, *, parent_id: str | None = None,
                    meta: dict | None = None, model: str = "", tokens: int = 0, status: str = "ok",
                    set_leaf: bool = True, message_id: str | None = None) -> dict:
        now = time.time()
        message_id = message_id or new_id()
        body = pack({"content": content, "meta": meta or {}})
        text = plain_text(content)
        with self.tx() as db:
            cursor = db.execute(
                "INSERT INTO messages(id, conversation_id, parent_id, role, body, created, model, tokens, status) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (message_id, conversation_id, parent_id, role, body, now, model, tokens, status))
            if text.strip() and role in {"user", "assistant"}:
                db.execute("INSERT INTO message_fts(rowid, text) VALUES (?, ?)", (cursor.lastrowid, text))
            if set_leaf:
                db.execute("UPDATE conversations SET leaf_id=?, updated=? WHERE id=?", (message_id, now, conversation_id))
        return self.get_message(message_id)

    def get_message(self, message_id: str) -> dict | None:
        return self._message(self._one("SELECT * FROM messages WHERE id=?", (message_id,)))

    def update_message(self, message_id: str, *, content: Any = None, meta: dict | None = None,
                       status: str | None = None, pinned: bool | None = None, tokens: int | None = None,
                       model: str | None = None) -> dict | None:
        row = self._one("SELECT rowid, * FROM messages WHERE id=?", (message_id,))
        if row is None:
            return None
        body = unpack(row["body"]) or {}
        if content is not None:
            body["content"] = content
        if meta is not None:
            body["meta"] = {**body.get("meta", {}), **meta}
        with self.tx() as db:
            db.execute("UPDATE messages SET body=?, status=COALESCE(?, status), pinned=COALESCE(?, pinned), "
                       "tokens=COALESCE(?, tokens), model=COALESCE(?, model) WHERE id=?",
                       (pack(body), status, None if pinned is None else int(pinned), tokens, model, message_id))
            if content is not None and row["role"] in {"user", "assistant"}:
                db.execute("DELETE FROM message_fts WHERE rowid=?", (row["rowid"],))
                text = plain_text(content)
                if text.strip():
                    db.execute("INSERT INTO message_fts(rowid, text) VALUES (?, ?)", (row["rowid"], text))
        return self.get_message(message_id)

    def messages(self, conversation_id: str) -> list[dict]:
        rows = self._rows("SELECT * FROM messages WHERE conversation_id=? ORDER BY created, rowid", (conversation_id,))
        return [self._message(row) for row in rows]

    def active_path(self, conversation_id: str, leaf_id: str | None = None) -> list[dict]:
        """Messages from the root to the active leaf, with sibling info for branch navigation."""
        everything = self.messages(conversation_id)
        if not everything:
            return []
        by_id = {m["id"]: m for m in everything}
        children: dict[str | None, list[str]] = {}
        for message in everything:
            children.setdefault(message["parent_id"], []).append(message["id"])
        if leaf_id is None:
            conversation = self.get_conversation(conversation_id)
            leaf_id = conversation and conversation.get("leaf_id")
        if leaf_id not in by_id:
            leaf_id = everything[-1]["id"]
        path: list[dict] = []
        current = by_id.get(leaf_id)
        seen = set()
        while current is not None and current["id"] not in seen:
            seen.add(current["id"])
            path.append(current)
            current = by_id.get(current["parent_id"]) if current["parent_id"] else None
        path.reverse()
        for message in path:
            siblings = children.get(message["parent_id"], [message["id"]])
            message["siblings"] = siblings
            message["branch_index"] = siblings.index(message["id"]) if message["id"] in siblings else 0
        return path

    def deepest_leaf(self, conversation_id: str, message_id: str) -> str:
        """Follow the most recent child from ``message_id`` down to a leaf."""
        rows = self._rows("SELECT id, parent_id FROM messages WHERE conversation_id=? ORDER BY created, rowid",
                          (conversation_id,))
        children: dict[str, list[str]] = {}
        for row in rows:
            if row["parent_id"]:
                children.setdefault(row["parent_id"], []).append(row["id"])
        current = message_id
        guard = 0
        while children.get(current) and guard < 100000:
            current = children[current][-1]
            guard += 1
        return current

    def delete_message(self, message_id: str) -> int:
        """Delete a message and all of its descendants. Returns the number removed."""
        row = self._one("SELECT conversation_id, parent_id FROM messages WHERE id=?", (message_id,))
        if row is None:
            return 0
        conversation_id, parent_id = row["conversation_id"], row["parent_id"]
        rows = self._rows("SELECT rowid, id, parent_id FROM messages WHERE conversation_id=?", (conversation_id,))
        children: dict[str, list[tuple[int, str]]] = {}
        for item in rows:
            children.setdefault(item["parent_id"], []).append((item["rowid"], item["id"]))
        doomed: list[tuple[int, str]] = []
        stack = [next((r["rowid"], r["id"]) for r in rows if r["id"] == message_id)]
        while stack:
            rowid, ident = stack.pop()
            doomed.append((rowid, ident))
            stack.extend(children.get(ident, []))
        with self.tx() as db:
            for rowid, ident in doomed:
                db.execute("DELETE FROM message_fts WHERE rowid=?", (rowid,))
                db.execute("DELETE FROM messages WHERE id=?", (ident,))
            conversation = db.execute("SELECT leaf_id FROM conversations WHERE id=?", (conversation_id,)).fetchone()
            if conversation and conversation[0] in {ident for _, ident in doomed}:
                db.execute("UPDATE conversations SET leaf_id=? WHERE id=?", (parent_id, conversation_id))
        if parent_id:
            self.update_conversation(conversation_id, leaf_id=self.deepest_leaf(conversation_id, parent_id))
        return len(doomed)

    def search_messages(self, query: str, *, limit: int = 12, conversation_id: str | None = None,
                        exclude_conversation: str | None = None) -> list[dict]:
        match = fts_query(query)
        if not match:
            return []
        sql = ("SELECT m.*, c.title AS conversation_title, bm25(message_fts) AS rank FROM message_fts "
               "JOIN messages m ON m.rowid = message_fts.rowid JOIN conversations c ON c.id = m.conversation_id "
               "WHERE message_fts MATCH ?")
        args: list[Any] = [match]
        if conversation_id:
            sql += " AND m.conversation_id=?"
            args.append(conversation_id)
        if exclude_conversation:
            sql += " AND m.conversation_id<>?"
            args.append(exclude_conversation)
        sql += " ORDER BY rank LIMIT ?"
        args.append(limit)
        results = []
        for row in self._rows(sql, args):
            message = self._message(row)
            results.append({"message_id": message["id"], "conversation_id": message["conversation_id"],
                            "conversation_title": row["conversation_title"] or "Untitled", "role": message["role"],
                            "created": message["created"], "snippet": snippet(plain_text(message["content"]), query)})
        return results

    def search_episodes(self, query: str, *, limit: int = 4, exclude: str | None = None) -> list[dict]:
        match = fts_query(query)
        if not match:
            return []
        rows = self._rows(
            "SELECT c.id, c.title, c.episode, c.updated, bm25(episode_fts) AS rank FROM episode_fts "
            "JOIN conversations c ON c.rowid = episode_fts.rowid WHERE episode_fts MATCH ? "
            + ("AND c.id<>? " if exclude else "") + "ORDER BY rank LIMIT ?",
            (match, exclude, limit) if exclude else (match, limit))
        return [{"conversation_id": r["id"], "title": r["title"] or "Untitled", "episode": r["episode"],
                 "updated": r["updated"]} for r in rows]

    # -- memories -------------------------------------------------------
    @staticmethod
    def _memory(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        data = dict(row)
        data.pop("vector", None)
        data["pinned"] = bool(data["pinned"])
        return data

    def add_memory(self, text: str, *, kind: str = "fact", importance: float = 0.6, confidence: float = 0.8,
                   source: str = "user", pinned: bool = False, memory_id: str | None = None,
                   status: str = "active") -> dict:
        text = re.sub(r"\s+", " ", text).strip()[:MAX_MEMORY_TEXT]
        kind = kind if kind in MEMORY_KINDS else "other"
        now = time.time()
        memory_id = memory_id or new_id(12)
        with self.tx() as db:
            cursor = db.execute(
                "INSERT INTO memories(id, kind, text, importance, confidence, created, updated, pinned, source, status) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (memory_id, kind, text, _clamp(importance), _clamp(confidence), now, now, int(pinned), source, status))
            db.execute("INSERT INTO memory_fts(rowid, text, kind) VALUES (?, ?, ?)", (cursor.lastrowid, text, kind))
        return self.get_memory(memory_id)

    def get_memory(self, memory_id: str) -> dict | None:
        return self._memory(self._one("SELECT * FROM memories WHERE id=?", (memory_id,)))

    _MEM_FIELDS = {"kind", "text", "importance", "confidence", "pinned", "status", "source", "last_used", "uses"}

    def update_memory(self, memory_id: str, **fields: Any) -> dict | None:
        fields = {k: v for k, v in fields.items() if k in self._MEM_FIELDS and v is not None}
        row = self._one("SELECT rowid, * FROM memories WHERE id=?", (memory_id,))
        if row is None:
            return None
        if "text" in fields:
            fields["text"] = re.sub(r"\s+", " ", str(fields["text"])).strip()[:MAX_MEMORY_TEXT]
        if "kind" in fields and fields["kind"] not in MEMORY_KINDS:
            fields["kind"] = "other"
        for key in ("importance", "confidence"):
            if key in fields:
                fields[key] = _clamp(float(fields[key]))
        if "pinned" in fields:
            fields["pinned"] = int(bool(fields["pinned"]))
        if not fields:
            return self._memory(row)
        if set(fields) - {"last_used", "uses"}:
            fields["updated"] = time.time()
        assignments = ", ".join(f"{key}=?" for key in fields)
        with self.tx() as db:
            db.execute(f"UPDATE memories SET {assignments}{', vector=NULL' if 'text' in fields else ''} WHERE id=?",
                       (*fields.values(), memory_id))
            if "text" in fields or "kind" in fields:
                db.execute("DELETE FROM memory_fts WHERE rowid=?", (row["rowid"],))
                db.execute("INSERT INTO memory_fts(rowid, text, kind) VALUES (?, ?, ?)",
                           (row["rowid"], fields.get("text", row["text"]), fields.get("kind", row["kind"])))
        return self.get_memory(memory_id)

    def delete_memory(self, memory_id: str) -> bool:
        row = self._one("SELECT rowid FROM memories WHERE id=?", (memory_id,))
        if row is None:
            return False
        with self.tx() as db:
            db.execute("DELETE FROM memory_fts WHERE rowid=?", (row[0],))
            db.execute("DELETE FROM memories WHERE id=?", (memory_id,))
        return True

    def list_memories(self, *, status: str | None = "active", kind: str | None = None, query: str | None = None,
                      limit: int = 2000) -> list[dict]:
        if query:
            return self.search_memories(query, limit=limit, status=status)
        clauses, args = [], []
        if status:
            clauses.append("status=?")
            args.append(status)
        if kind:
            clauses.append("kind=?")
            args.append(kind)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._rows(f"SELECT * FROM memories {where} ORDER BY pinned DESC, importance DESC, updated DESC LIMIT ?",
                          (*args, limit))
        return [self._memory(row) for row in rows]

    def search_memories(self, query: str, *, limit: int = 10, status: str | None = "active") -> list[dict]:
        match = fts_query(query)
        if not match:
            return []
        sql = ("SELECT m.*, bm25(memory_fts) AS rank FROM memory_fts JOIN memories m ON m.rowid = memory_fts.rowid "
               "WHERE memory_fts MATCH ?" + (" AND m.status=?" if status else "") + " ORDER BY rank LIMIT ?")
        rows = self._rows(sql, (match, status, limit) if status else (match, limit))
        out = []
        for row in rows:
            memory = self._memory(row)
            memory["rank"] = row["rank"]
            out.append(memory)
        return out

    def memory_vectors(self, status: str = "active") -> list[tuple[str, bytes | None, str]]:
        return [(r["id"], r["vector"], r["text"]) for r in self._rows(
            "SELECT id, vector, text FROM memories WHERE status=?", (status,))]

    def set_memory_vector(self, memory_id: str, vector: bytes | None) -> None:
        self._exec("UPDATE memories SET vector=? WHERE id=?", (vector, memory_id))

    def touch_memories(self, ids: Iterable[str]) -> None:
        now = time.time()
        with self.tx() as db:
            for memory_id in ids:
                db.execute("UPDATE memories SET uses=uses+1, last_used=? WHERE id=?", (now, memory_id))

    def memory_score(self, memory: dict, now: float | None = None) -> float:
        """Importance decays with a ~120-day half-life unless memories keep being used."""
        now = now or time.time()
        age_days = max(0.0, (now - max(memory["updated"], memory.get("last_used") or 0)) / 86400)
        decay = 0.5 ** (age_days / 120)
        return memory["importance"] * (0.35 + 0.65 * decay) + 0.05 * math.log1p(memory.get("uses") or 0) + (
            2.0 if memory["pinned"] else 0.0)

    def enforce_memory_budget(self, max_active: int, max_archived: int) -> dict:
        """Archive the weakest active memories over budget; drop the oldest archived ones."""
        active = self.list_memories(status="active", limit=100000)
        archived_now = 0
        if len(active) > max_active:
            ranked = sorted(active, key=self.memory_score)
            for memory in ranked[: len(active) - max_active]:
                if not memory["pinned"]:
                    self.update_memory(memory["id"], status="archived")
                    archived_now += 1
        removed = 0
        archived = self._rows("SELECT id FROM memories WHERE status='archived' ORDER BY updated DESC")
        for row in archived[max_archived:]:
            self.delete_memory(row["id"])
            removed += 1
        return {"archived": archived_now, "removed": removed}

    def memory_counts(self) -> dict:
        rows = self._rows("SELECT status, kind, count(*) AS n FROM memories GROUP BY status, kind")
        counts: dict = {"active": 0, "archived": 0, "pending": 0, "by_kind": {}}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + row["n"]
            if row["status"] == "active":
                counts["by_kind"][row["kind"]] = row["n"]
        return counts

    # -- attachments ----------------------------------------------------
    def add_attachment(self, name: str, mime: str, data: bytes, text_preview: str = "") -> dict:
        attachment_id = new_id()
        packed = mime.startswith("image/") or mime in ALREADY_PACKED      # compressing these again gains nothing
        stored = b"r" + data if packed else b"z" + zlib.compress(data, 6)
        self._exec("INSERT INTO attachments(id, name, mime, size, data, text_preview, created) VALUES (?,?,?,?,?,?,?)",
                   (attachment_id, name[:200], mime, len(data), stored, text_preview[:400000], time.time()))
        return {"id": attachment_id, "name": name, "mime": mime, "size": len(data)}

    def get_attachment(self, attachment_id: str) -> dict | None:
        row = self._one("SELECT * FROM attachments WHERE id=?", (attachment_id,))
        if row is None:
            return None
        blob = bytes(row["data"])
        data = zlib.decompress(blob[1:]) if blob[:1] == b"z" else blob[1:]
        return {"id": row["id"], "name": row["name"], "mime": row["mime"], "size": row["size"], "data": data,
                "text": row["text_preview"]}

    # -- prompt library ("incantations") ---------------------------------
    def list_prompts(self) -> list[dict]:
        rows = self._rows("SELECT * FROM prompts ORDER BY uses DESC, updated DESC")
        return [{**dict(r), "tags": json.loads(r["tags"] or "[]")} for r in rows]

    def save_prompt(self, title: str, body: str, tags: list[str] | None = None, prompt_id: str | None = None) -> dict:
        now = time.time()
        prompt_id = prompt_id or new_id(12)
        existing = self._one("SELECT created, uses FROM prompts WHERE id=?", (prompt_id,))
        self._exec("INSERT OR REPLACE INTO prompts(id, title, body, tags, uses, created, updated) VALUES (?,?,?,?,?,?,?)",
                   (prompt_id, title[:120], body[:20000], json.dumps(tags or []), existing["uses"] if existing else 0,
                    existing["created"] if existing else now, now))
        return next(p for p in self.list_prompts() if p["id"] == prompt_id)

    def use_prompt(self, prompt_id: str) -> None:
        self._exec("UPDATE prompts SET uses=uses+1 WHERE id=?", (prompt_id,))

    def delete_prompt(self, prompt_id: str) -> None:
        self._exec("DELETE FROM prompts WHERE id=?", (prompt_id,))

    # -- rituals --------------------------------------------------------
    def list_rituals(self) -> list[dict]:
        return [dict(r) | {"enabled": bool(r["enabled"])} for r in self._rows("SELECT * FROM rituals ORDER BY created")]

    def get_ritual(self, ritual_id: str) -> dict | None:
        row = self._one("SELECT * FROM rituals WHERE id=?", (ritual_id,))
        return dict(row) | {"enabled": bool(row["enabled"])} if row else None

    def save_ritual(self, data: dict) -> dict:
        ritual_id = data.get("id") or new_id(12)
        existing = self.get_ritual(ritual_id) or {}
        merged = {"title": "", "prompt": "", "schedule": "daily@09:00", "enabled": True, "model": "",
                  "conversation_id": None, "last_run": 0, "next_run": 0, "last_status": "", "created": time.time()}
        merged.update(existing)
        merged.update({k: v for k, v in data.items() if k in merged})
        self._exec("INSERT OR REPLACE INTO rituals(id, title, prompt, schedule, enabled, model, conversation_id, "
                   "last_run, next_run, last_status, created) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (ritual_id, merged["title"][:120], merged["prompt"][:8000], merged["schedule"], int(bool(merged["enabled"])),
                    merged["model"], merged["conversation_id"], merged["last_run"], merged["next_run"],
                    merged["last_status"][:500], merged["created"]))
        return self.get_ritual(ritual_id)

    def delete_ritual(self, ritual_id: str) -> None:
        self._exec("DELETE FROM rituals WHERE id=?", (ritual_id,))

    # -- privacy consents -----------------------------------------------
    def has_consent(self, conversation_id: str, provider_id: str) -> bool:
        return self._one("SELECT 1 FROM consents WHERE provider_id=? AND conversation_id IN (?, '*')",
                         (provider_id, conversation_id)) is not None

    def grant_consent(self, conversation_id: str, provider_id: str) -> None:
        self._exec("INSERT OR REPLACE INTO consents(conversation_id, provider_id, created) VALUES (?,?,?)",
                   (conversation_id, provider_id, time.time()))

    def revoke_consents(self, provider_id: str | None = None) -> None:
        if provider_id:
            self._exec("DELETE FROM consents WHERE provider_id=?", (provider_id,))
        else:
            self._exec("DELETE FROM consents")

    def list_consents(self) -> list[dict]:
        return [dict(r) for r in self._rows("SELECT * FROM consents ORDER BY created DESC")]

    # -- model capability cache ------------------------------------------
    def get_caps(self, ref: str) -> dict:
        row = self._one("SELECT data FROM model_caps WHERE ref=?", (ref,))
        return json.loads(row[0]) if row else {}

    def set_caps(self, ref: str, **caps: Any) -> None:
        merged = {**self.get_caps(ref), **caps}
        self._exec("INSERT OR REPLACE INTO model_caps(ref, data, updated) VALUES (?,?,?)",
                   (ref, json.dumps(merged), time.time()))

    # -- housekeeping ---------------------------------------------------
    def prune_transcripts(self, days: int) -> int:
        """Drop raw messages older than ``days`` from conversations that already have an episode summary."""
        if days <= 0:
            return 0
        cutoff = time.time() - days * 86400
        rows = self._rows("SELECT id FROM conversations WHERE updated < ? AND episode <> '' AND pinned = 0", (cutoff,))
        removed = 0
        for row in rows:
            messages = self._rows("SELECT rowid FROM messages WHERE conversation_id=?", (row["id"],))
            with self.tx() as db:
                for message in messages:
                    db.execute("DELETE FROM message_fts WHERE rowid=?", (message[0],))
                db.execute("DELETE FROM messages WHERE conversation_id=?", (row["id"],))
                db.execute("UPDATE conversations SET leaf_id=NULL, summary='' WHERE id=?", (row["id"],))
            removed += len(messages)
        return removed

    def examine(self) -> dict:
        """An integrity check and a few counts, on a read-only connection of its own: a large archive takes a while
        to check, and her conversations go on meanwhile (the database is in WAL mode, so readers never block)."""
        if str(self.path) == ":memory:":
            con, own = self.db, False
        else:
            con, own = sqlite3.connect(Path(self.path).resolve().as_uri() + "?mode=ro", uri=True, timeout=10), True
        try:
            verdict = con.execute("PRAGMA quick_check").fetchone()[0]
            size = con.execute("PRAGMA page_size").fetchone()[0] * con.execute("PRAGMA page_count").fetchone()[0]
            return {"verdict": verdict, "bytes": size,
                    "conversations": con.execute("SELECT count(*) FROM conversations").fetchone()[0],
                    "messages": con.execute("SELECT count(*) FROM messages").fetchone()[0]}
        finally:
            if own:
                con.close()

    def stats(self) -> dict:
        page_size = self._one("PRAGMA page_size")[0]
        pages = self._one("PRAGMA page_count")[0]
        free = self._one("PRAGMA freelist_count")[0]
        counts = {
            "conversations": self._one("SELECT count(*) FROM conversations")[0],
            "messages": self._one("SELECT count(*) FROM messages")[0],
            "attachments": self._one("SELECT count(*) FROM attachments")[0],
            "prompts": self._one("SELECT count(*) FROM prompts")[0],
            "rituals": self._one("SELECT count(*) FROM rituals")[0],
        }
        raw = self._one("SELECT coalesce(sum(length(body)), 0) FROM messages")[0]
        return {"bytes": page_size * pages, "free_bytes": page_size * free, "message_bytes": raw,
                **counts, "memories": self.memory_counts()}

    def maintenance(self) -> dict:
        """Reclaim free pages when they exceed a fifth of the file."""
        stats = self.stats()
        reclaimed = False
        if str(self.path) != ":memory:" and stats["bytes"] and stats["free_bytes"] > stats["bytes"] * 0.2:
            with self._lock:
                self.db.execute("PRAGMA incremental_vacuum")
                self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            reclaimed = True
        return {"reclaimed": reclaimed, **self.stats()}


def _clamp(value: float) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.5
