"""Hybrid passage retrieval over the Archive (Kira's hybrid search, rebuilt).

* Notes are split into short passages with exact offsets and line numbers.
* SQLite FTS5 (BM25) always runs; local embeddings join in when configured,
  combined by reciprocal-rank fusion with relevance floors and a preference
  for distinct source files.
* The index is derived, private and rebuildable: one file per notes folder,
  outside it. Each search re-hashes notes so external edits and deletions are
  picked up, and every selected passage is re-read from the source and checked
  before it is used as evidence.
* Vectors are stored as float16 to keep the index small.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import os
from pathlib import Path
import re
import sqlite3
import struct
import time
from typing import Awaitable, Callable

from maria.paths import ensure_private_dir
from maria.vault.vault import Vault, VaultError, search_terms

CHUNK_CHARS = 600
MAX_INDEX_BYTES = 64 * 1024 * 1024
MAX_PASSAGES = 50_000
DENSE_MARGIN = 0.20
LEXICAL_RATIO = 0.25

Embedder = Callable[[list[str], str], Awaitable[list[list[float]]]]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes (path TEXT PRIMARY KEY, digest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS passages (
    id INTEGER PRIMARY KEY, path TEXT NOT NULL, digest TEXT NOT NULL,
    start_offset INTEGER NOT NULL, end_offset INTEGER NOT NULL,
    start_line INTEGER NOT NULL, end_line INTEGER NOT NULL,
    heading TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, vector BLOB);
CREATE INDEX IF NOT EXISTS passages_path ON passages(path);
CREATE VIRTUAL TABLE IF NOT EXISTS passage_fts USING fts5(
    text, path, content='passages', content_rowid='id', tokenize='porter unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS passages_ai AFTER INSERT ON passages BEGIN
    INSERT INTO passage_fts(rowid, text, path) VALUES (new.id, new.text, new.path); END;
CREATE TRIGGER IF NOT EXISTS passages_ad AFTER DELETE ON passages BEGIN
    INSERT INTO passage_fts(passage_fts, rowid, text, path) VALUES ('delete', old.id, old.text, old.path); END;
"""


class RetrievalError(Exception):
    """Retrieval cannot currently provide trustworthy evidence."""


@dataclass(frozen=True)
class Passage:
    id: str
    path: str
    start_line: int
    end_line: int
    text: str
    digest: str
    score: float
    similarity: float

    def public(self) -> dict:
        return {"id": self.id, "path": self.path, "start_line": self.start_line, "end_line": self.end_line,
                "text": self.text, "score": round(self.score, 4), "similarity": round(self.similarity, 3)}


@dataclass(frozen=True)
class RetrievalResult:
    passages: tuple[Passage, ...]
    warnings: tuple[str, ...]
    stats: dict


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chunk(content: str, size: int = CHUNK_CHARS):
    """Yield exact slices ``(start, end, first_line, last_line, heading, text)``.

    Breaks prefer blank lines, then line ends, then spaces, so passages read naturally.
    """
    heading = ""
    headings = [(m.start(), m.group(2).strip()) for m in re.finditer(r"^(#{1,6})\s+(.+)$", content, re.M)]
    start = 0
    while start < len(content):
        end = min(start + size, len(content))
        while len(content[start:end].encode("utf-8")) > size * 4:
            end -= 1
        next_heading = next((position for position, _ in headings if start < position < end), None)
        if next_heading is not None:
            end = next_heading                  # a new section starts a new passage
        elif end < len(content):
            window = content[start:end]
            for pattern in ("\n\n", "\n", " "):
                cut = window.rfind(pattern, len(window) // 2)
                if cut > 0:
                    end = start + cut + len(pattern)
                    break
        text = content[start:end]
        for position, title in headings:
            if position <= start:
                heading = title
        if text.strip():
            first = content.count("\n", 0, start) + 1
            last = content.count("\n", 0, max(start, end - 1)) + 1
            yield start, end, first, last, heading, text
        start = end


def _pack(vector: list[float]) -> bytes:
    norm = math.sqrt(sum(v * v for v in vector))
    if not math.isfinite(norm) or norm <= 0:
        raise RetrievalError("The embedding model returned an empty or invalid vector.")
    return struct.pack(f"<{len(vector)}e", *(v / norm for v in vector))


def _unpack(blob: bytes) -> list[float]:
    return list(struct.unpack(f"<{len(blob) // 2}e", blob))


class NoteIndex:
    def __init__(self, vault: Vault, index_dir: Path, *, embed: Embedder | None = None, identity: str = "",
                 nomic_prefixes: bool = False):
        self.vault = vault
        self.embed = embed
        self.identity = f"v1|{CHUNK_CHARS}|{identity if embed else 'lexical'}|{int(nomic_prefixes)}"
        self.nomic = nomic_prefixes
        index_dir = Path(index_dir)
        roots = list(getattr(vault, "roots", None) or [vault.root])     # one Vault, or a Library of granted folders
        if any(index_dir == root or root in index_dir.parents for root in roots):
            raise RetrievalError("The search index must live outside the notes folders.")
        ensure_private_dir(index_dir)
        identity_of_folders = "\n".join(os.path.normcase(str(root)) for root in roots)
        key = hashlib.sha256(identity_of_folders.encode("utf-8")).hexdigest()[:32]
        self.path = index_dir / f"{key}.sqlite3"
        self.last_stats: dict = {}

    def _connect(self) -> sqlite3.Connection:
        fresh = not self.path.exists()
        db = sqlite3.connect(str(self.path), timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        if fresh and os.name != "nt":
            os.chmod(self.path, 0o600)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.executescript(_SCHEMA)
        return db

    def _prefix(self, text: str, task: str) -> str:
        return f"{task}: {text}" if self.nomic else text

    async def refresh(self) -> tuple[dict, list[str]]:
        started = time.perf_counter()
        warnings = ["Retrieval covers selected passages of readable notes, not every fact in the folder."]
        db = self._connect()
        try:
            row = db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()
            if not row or row[0] != self.identity:
                db.execute("DELETE FROM passages")
                db.execute("DELETE FROM notes")
                db.execute("INSERT OR REPLACE INTO meta VALUES ('identity', ?)", (self.identity,))
            previous = dict(db.execute("SELECT path, digest FROM notes").fetchall())
            current: dict[str, tuple[str, str]] = {}
            total_bytes = unreadable = 0
            paths = self.vault.list_notes()
            for path in paths:
                try:
                    content = self.vault.read(path)["content"]
                except VaultError:
                    unreadable += 1
                    continue
                total_bytes += len(content.encode("utf-8"))
                if total_bytes > MAX_INDEX_BYTES:
                    raise RetrievalError("This folder exceeds the 64 MiB search-index budget; choose a smaller folder.")
                current[path] = (digest(content), content)
            changed = sorted(p for p, (d, _) in current.items() if previous.get(p) != d)
            removed = set(previous) - set(current)
            db.execute("BEGIN")
            for path in removed | set(changed):
                db.execute("DELETE FROM passages WHERE path=?", (path,))
                db.execute("DELETE FROM notes WHERE path=?", (path,))
            pending = []
            for path in changed:
                note_digest, content = current[path]
                title = Path(path).stem
                for start, end, first, last, heading, text in chunk(content):
                    pending.append((path, note_digest, start, end, first, last, heading, text,
                                    f"{title} > {heading}\n{text}" if heading else f"{title}\n{text}"))
            count = db.execute("SELECT count(*) FROM passages").fetchone()[0]
            if count + len(pending) > MAX_PASSAGES:
                raise RetrievalError("This folder exceeds the 50,000-passage search-index budget.")
            embed_seconds = 0.0
            for offset in range(0, len(pending), 16):
                batch = pending[offset:offset + 16]
                vectors: list = [None] * len(batch)
                if self.embed:
                    begun = time.perf_counter()
                    vectors = await self.embed([self._prefix(item[-1][:1500], "search_document") for item in batch],
                                               "document")
                    embed_seconds += time.perf_counter() - begun
                    if len(vectors) != len(batch):
                        raise RetrievalError("The embedding model skipped some passages.")
                for item, vector in zip(batch, vectors):
                    db.execute("INSERT INTO passages(path, digest, start_offset, end_offset, start_line, end_line, heading, "
                               "text, vector) VALUES (?,?,?,?,?,?,?,?,?)",
                               (*item[:-1], _pack(vector) if vector is not None else None))
            for path in changed:
                db.execute("INSERT INTO notes VALUES (?, ?)", (path, current[path][0]))
            db.execute("COMMIT")
            if unreadable:
                warnings.append(f"{unreadable} note(s) could not be read and were left out.")
            if self.vault.last_listing.get("skipped"):
                warnings.append(f"{self.vault.last_listing['skipped']} entr(ies) were skipped while listing.")
            stats = {"notes": len(paths), "readable": len(current), "changed": len(changed), "removed": len(removed),
                     "passages": count + len(pending), "embedded": len(pending) if self.embed else 0,
                     "embed_seconds": round(embed_seconds, 2), "refresh_seconds": round(time.perf_counter() - started, 2),
                     "mode": "hybrid" if self.embed else "lexical"}
            self.last_stats = stats
            return stats, warnings
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    async def search(self, query: str, *, limit: int = 6, min_similarity: float = 0.45) -> RetrievalResult:
        if not isinstance(query, str) or not query.strip() or len(query) > 2000:
            raise RetrievalError("Ask a non-empty question (under 2,000 characters).")
        stats, warnings = await self.refresh()
        started = time.perf_counter()
        db = self._connect()
        try:
            rows = db.execute("SELECT * FROM passages").fetchall()
            if not rows:
                return RetrievalResult((), tuple(warnings), {**stats, "selected": 0})
            lexical: dict[int, int] = {}
            best_lexical = 0.0
            terms = search_terms(query) or tuple(w for w in re.findall(r"\w+", query.casefold()) if len(w) > 1)[:12]
            if terms:
                expression = " OR ".join('"' + t.replace('"', "") + '"' for t in terms)
                hits = db.execute("SELECT rowid, bm25(passage_fts, 2.0, 1.0) AS rank FROM passage_fts "
                                  "WHERE passage_fts MATCH ? ORDER BY rank LIMIT 200", (expression,)).fetchall()
                best_lexical = max((-h["rank"] for h in hits), default=0.0)
                floor = best_lexical * LEXICAL_RATIO
                lexical = {h["rowid"]: rank for rank, h in enumerate(hits, 1) if -h["rank"] >= floor}
            similarities: dict[int, float] = {}
            if self.embed and any(r["vector"] for r in rows):
                query_vector = (await self.embed([self._prefix(query, "search_query")], "query"))[0]
                norm = math.sqrt(sum(v * v for v in query_vector)) or 1.0
                query_vector = [v / norm for v in query_vector]
                for row in rows:
                    if row["vector"]:
                        vector = _unpack(row["vector"])
                        if len(vector) == len(query_vector):
                            similarities[row["id"]] = sum(a * b for a, b in zip(vector, query_vector))
            best_dense = max(similarities.values(), default=0.0)
            dense_floor = max(min_similarity, best_dense - DENSE_MARGIN)
            dense = {pid: rank for rank, (pid, value) in enumerate(
                sorted(similarities.items(), key=lambda kv: -kv[1]), 1) if value >= dense_floor}
            needle = query.casefold().strip()
            scored = []
            for row in rows:
                exact = len(needle) > 3 and needle in row["text"].casefold()
                if not exact and row["id"] not in lexical and row["id"] not in dense:
                    continue
                score = (1.0 if exact else 0.0)
                score += 1 / (60 + lexical[row["id"]]) if row["id"] in lexical else 0.0
                score += 1 / (60 + dense[row["id"]]) if row["id"] in dense else 0.0
                scored.append((score, row))
            scored.sort(key=lambda item: (-item[0], item[1]["path"], item[1]["start_offset"]))
            chosen, seen_paths, chosen_ids = [], set(), set()
            for item in scored:                       # distinct files first
                if item[1]["path"] not in seen_paths:
                    chosen.append(item)
                    seen_paths.add(item[1]["path"])
                    chosen_ids.add(item[1]["id"])
                    if len(chosen) == limit:
                        break
            for item in scored:
                if len(chosen) >= limit:
                    break
                if item[1]["id"] not in chosen_ids:
                    chosen.append(item)
                    chosen_ids.add(item[1]["id"])
            passages: list[Passage] = []
            fresh: dict[str, str] = {}
            for score, row in chosen:
                path = row["path"]
                if path not in fresh:
                    fresh[path] = self.vault.read(path)["content"]
                content = fresh[path]
                start, end = row["start_offset"], row["end_offset"]
                if digest(content) != row["digest"] or content[start:end] != row["text"]:
                    raise RetrievalError("A note changed during the search; nothing stale was used. Please ask again.")
                passages.append(Passage(f"S{len(passages) + 1}", path, row["start_line"], row["end_line"],
                                        row["text"], row["digest"], score, similarities.get(row["id"], 0.0)))
            result_stats = {**stats, "selected": len(passages), "lexical_candidates": len(lexical),
                            "dense_candidates": len(dense), "dense_floor": round(dense_floor, 3),
                            "search_seconds": round(time.perf_counter() - started, 3)}
            self.last_stats = result_stats
            return RetrievalResult(tuple(passages), tuple(warnings), result_stats)
        except VaultError as exc:
            raise RetrievalError(f"A note could not be re-read: {exc}") from exc
        finally:
            db.close()

    def verify(self, result: RetrievalResult) -> None:
        """Before showing an answer: every cited note must be unchanged since retrieval."""
        checked: dict[str, str] = {}
        for passage in result.passages:
            try:
                if passage.path not in checked:
                    checked[passage.path] = digest(self.vault.read(passage.path)["content"])
            except VaultError as exc:
                raise RetrievalError("A source note became unavailable; the answer was withheld.") from exc
            if checked[passage.path] != passage.digest:
                raise RetrievalError("A source note changed while Maria was answering; the answer was withheld. Ask again.")

    def clear(self) -> None:
        for suffix in ("", "-wal", "-shm", "-journal"):
            target = Path(str(self.path) + suffix)
            try:
                if target.is_file() and not target.is_symlink():
                    target.unlink()
            except OSError as exc:
                raise RetrievalError("Could not clear the search index; close other Maria windows and retry.") from exc

    async def rebuild(self) -> dict:
        self.clear()
        stats, _ = await self.refresh()
        return stats
