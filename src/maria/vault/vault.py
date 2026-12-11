"""The Archive: guarded access to one folder of notes you explicitly authorise.

Each folder is granted with an access level: ``read`` (she may list, search and
read it, and nothing else) or ``write`` (she may also propose changes, which a
human approves). The level is enforced here, on every operation, not merely
described to the model. A ``write`` grant on a folder that the operating system
does not let this account write to is treated as ``read``.

Everything Kira guaranteed is kept, in a fresh implementation:

* only relative paths inside the chosen folder; no ``..``, absolute or drive
  paths, hidden or sensitive names, Windows device names, symlinks, junctions
  or hard-linked aliases; UTF-8 notes up to 1 MiB; at most 10,000 notes;
* writes are *proposals* with a unified diff that a human approves (default:
  no); a stale proposal (the file changed since the preview) is refused;
* the original bytes of every edited note are backed up outside the folder;
  new notes never overwrite an existing file.

Writes are two-step (``propose_*`` then ``commit``) so an async interface can
wait for the human's decision between them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import difflib
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import uuid

from maria.paths import ensure_private_dir

MAX_NOTE_BYTES = 1024 * 1024
MAX_NOTES = 10_000
NOTE_SUFFIXES = (".md", ".markdown", ".txt")
# Documents she makes (never reads as notes): only new files, only in folders granted read and write, with approval.
CREATION_SUFFIXES = (".pptx", ".docx", ".xlsx", ".html")
MAX_CREATION_BYTES = 64 * 1024 * 1024
_IS_WINDOWS = os.name == "nt"
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_BINARY = getattr(os, "O_BINARY", 0)
_REPARSE = 0x400

_SENSITIVE = frozenset({
    "credentials", "credential", "secret", "secrets", "password", "passwords", "passwd", "token", "tokens",
    "private", "private_key", "private-key", "privatekey", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
    "api_key", "api-key", "apikey", "access_token", "access-token", "keychain", "wallet", "seed", "mnemonic",
})
_RESERVED = frozenset({"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))})
_STOPWORDS = frozenset("a an and are as at be been by can could did do does for from had has have how i in into is it "
                       "its me my of on or our please search show so tell that the their them then there these this "
                       "those to was were what when where which who why will with would you your note notes find".split())


class VaultError(Exception):
    """A rejected path, an unsafe file, or a failed operation. Nothing was changed."""


@dataclass
class ChangeProposal:
    """A previewed change awaiting human approval."""

    path: str
    operation: str
    before: str | None
    after: str
    diff: str
    fingerprint: tuple | None = None
    original: bytes | None = None
    folder: str = ""                 # the granted folder's label, when several folders are granted
    root: str = ""                   # the folder it was previewed in: it may be committed there and nowhere else
    blob: bytes | None = None        # a document she made (written as bytes), instead of note text
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @property
    def full_path(self) -> str:
        return f"{self.folder}/{self.path}" if self.folder else self.path

    def public(self) -> dict:
        return {"id": self.id, "path": self.full_path, "operation": self.operation, "diff": self.diff,
                "new_file": self.before is None,
                "bytes": len(self.blob) if self.blob is not None else len(self.after.encode("utf-8"))}


def blocked_name(name: str) -> bool:
    lowered = name.casefold()
    stem = lowered.split(".", 1)[0]
    return (not name or lowered.startswith(".") or stem in _SENSITIVE or stem in _RESERVED
            or any(c in '<>:"|?*' or ord(c) < 32 or ord(c) == 127 or "‪" <= c <= "‮"
                   or "⁦" <= c <= "⁩" for c in name)
            or lowered.endswith((" ", "."))
            or re.search(r"\.(key|pem|p12|pfx|kdbx|env)(\.|$)", lowered) is not None)


def _is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & _REPARSE)


def _fingerprint(info: os.stat_result) -> tuple:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def _diff(path: str, before: str | None, after: str) -> str:
    lines = difflib.unified_diff((before or "").splitlines(keepends=True), after.splitlines(keepends=True),
                                 fromfile="/dev/null" if before is None else f"a/{path}", tofile=f"b/{path}")
    out = []
    for line in lines:
        out.append(line if line.endswith(("\n", "\r")) else line + "\n\\ No newline at end of file\n")
    return "".join(out)


def search_terms(query: str) -> tuple[str, ...]:
    terms: list[str] = []
    for word in re.findall(r"\w+", query.casefold()):
        if 3 <= len(word) <= 40 and word not in _STOPWORDS and word not in terms:
            terms.append(word)
        if len(terms) == 24:
            break
    return tuple(terms)


ACCESS_LEVELS = ("read", "write")


class Vault:
    def __init__(self, root: str | os.PathLike, backup_dir: str | os.PathLike, *,
                 suffixes: tuple[str, ...] = NOTE_SUFFIXES, access: str = "write", label: str = ""):
        if access not in ACCESS_LEVELS:
            raise VaultError("A folder's access must be 'read' or 'write'.")
        self.root = Path(os.path.abspath(Path(root).expanduser()))
        self.backup_dir = Path(os.path.abspath(Path(backup_dir).expanduser()))
        self.suffixes = tuple(s.casefold() for s in suffixes)
        self.access = access
        self.label = label or self.root.name
        self.last_listing: dict = {}
        self.last_search: dict = {}
        if self.root == Path(self.root.anchor):
            raise VaultError("Choose a specific folder, not the root of a drive.")
        try:
            info = self.root.lstat()
        except OSError as exc:
            raise VaultError("The notes folder does not exist or cannot be opened.") from exc
        if _is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise VaultError("The notes folder must be a real directory, not a link.")
        # The folder itself may not have a hidden or sensitive name (".ssh", "secrets"), and no folder above it may be
        # hidden (".config"). Ordinary names above it are fine: macOS keeps /tmp and /var under /private, and many
        # people keep notes in a folder called "Private".
        if blocked_name(self.root.name) or any(part.startswith(".") for part in self.root.parts[1:-1]):
            raise VaultError("Hidden or sensitive folders cannot be authorised.")
        if self.backup_dir == self.root or self.root in self.backup_dir.parents:
            raise VaultError("Backups must live outside the notes folder.")
        if self.backup_dir == Path(self.backup_dir.anchor):
            raise VaultError("Choose a dedicated backup folder.")
        self._identity = (info.st_dev, info.st_ino)
        # What the operating system allows this account, checked now and again before every write.
        self.disk_writable = os.access(self.root, os.W_OK)

    # -- access ------------------------------------------------------------
    @property
    def writable(self) -> bool:
        """May she propose changes here? Only with a write grant on a folder the system lets her write to."""
        return self.access == "write" and self.disk_writable

    @property
    def access_note(self) -> str:
        if self.access == "read":
            return f"'{self.label}' is read only: she may read it, but never change it."
        if not self.disk_writable:
            return f"'{self.label}' may be written, but this account has no write permission there, so it is read only."
        return f"'{self.label}' may be read and changed (each change needs your approval)."

    def describe(self) -> dict:
        return {"label": self.label, "path": str(self.root), "access": self.access, "writable": self.writable,
                "disk_writable": self.disk_writable, "note": self.access_note}

    def _require_write(self) -> None:
        if self.access != "write":
            raise VaultError(f"'{self.label}' is a read-only folder: Maria may read it but never change it. "
                             "Grant it read and write access in the Archive first.")
        self.disk_writable = os.access(self.root, os.W_OK)
        if not self.disk_writable:
            raise VaultError(f"This account has no permission to write in '{self.label}', so nothing was changed.")

    # -- paths -----------------------------------------------------------
    def clean(self, path: str, suffixes: tuple[str, ...] | None = None) -> tuple[str, ...]:
        if not isinstance(path, str) or not path.strip() or "\x00" in path or len(path) > 4096:
            raise VaultError("Give a relative note path, such as 'Projects/Plan.md'.")
        normalised = path.strip().replace("\\", "/")
        windows = PureWindowsPath(path)
        parts = tuple(normalised.split("/"))
        if (normalised.startswith("/") or windows.drive or windows.root or ":" in path
                or any(part in {"", ".", ".."} for part in parts) or any(blocked_name(part) for part in parts)):
            raise VaultError("Only plain relative paths inside the notes folder are allowed.")
        allowed = suffixes or self.suffixes
        if Path(parts[-1]).suffix.casefold() not in allowed:
            raise VaultError(f"Only note files ({', '.join(allowed)}) can be used.")
        return parts

    def _check_root(self) -> None:
        try:
            info = self.root.lstat()
        except OSError as exc:
            raise VaultError("The notes folder is no longer available.") from exc
        if _is_link(info) or (info.st_dev, info.st_ino) != self._identity:
            raise VaultError("The notes folder changed identity; re-select it in the Workshop.")

    def _walk_dirs(self, parts: tuple[str, ...], *, create: bool = False) -> Path:
        """Check every directory between the root and the file; create only when asked."""
        self._check_root()
        current = self.root
        for part in parts[:-1]:
            current = current / part
            try:
                info = current.lstat()
            except FileNotFoundError:
                if not create:
                    raise VaultError("That folder does not exist inside the notes folder.")
                current.mkdir(mode=0o700)
                info = current.lstat()
            if _is_link(info) or not stat.S_ISDIR(info.st_mode):
                raise VaultError("A folder on that path is a link or not a folder.")
        return current / parts[-1]

    def _check_file(self, info: os.stat_result) -> None:
        if _is_link(info) or not stat.S_ISREG(info.st_mode):
            raise VaultError("Notes must be ordinary files (no links or special files).")
        if info.st_nlink > 1:
            raise VaultError("Hard-linked notes are refused (they could alias files outside the folder).")
        if info.st_size > MAX_NOTE_BYTES:
            raise VaultError("This note is larger than the 1 MiB limit.")

    def _read_bytes(self, target: Path) -> tuple[bytes, tuple]:
        info = target.lstat()
        self._check_file(info)
        descriptor = os.open(target, os.O_RDONLY | _NOFOLLOW | _BINARY)
        with os.fdopen(descriptor, "rb") as handle:
            opened = os.fstat(handle.fileno())
            if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
                raise VaultError("The note was swapped while opening; try again.")
            self._check_file(opened)
            data = handle.read(MAX_NOTE_BYTES + 1)
            if len(data) > MAX_NOTE_BYTES:
                raise VaultError("This note is larger than the 1 MiB limit.")
            after = os.fstat(handle.fileno())
        if _fingerprint(after) != _fingerprint(opened):
            raise VaultError("The note changed while it was being read; try again.")
        return data, _fingerprint(opened)

    @staticmethod
    def _decode(data: bytes) -> str:
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise VaultError("The note is not UTF-8 text.") from exc

    # -- reading -----------------------------------------------------------
    def list_notes(self) -> list[str]:
        self._check_root()
        found: list[str] = []
        skipped = 0

        def visit(directory: Path, prefix: tuple[str, ...]) -> None:
            nonlocal skipped
            try:
                entries = sorted(os.scandir(directory), key=lambda e: e.name.casefold())
            except OSError:
                skipped += 1
                return
            for entry in entries:
                if blocked_name(entry.name):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                    if _is_link(info):
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        visit(Path(entry.path), prefix + (entry.name,))
                    elif Path(entry.name).suffix.casefold() in self.suffixes:
                        info = Path(entry.path).lstat()   # full metadata (link count) on every platform
                        self._check_file(info)
                        found.append("/".join(prefix + (entry.name,)))
                        if len(found) > MAX_NOTES:
                            raise VaultError(f"More than {MAX_NOTES:,} notes; choose a smaller folder.")
                except VaultError:
                    if len(found) > MAX_NOTES:
                        raise
                    skipped += 1
                except OSError:
                    skipped += 1

        visit(self.root, ())
        self.last_listing = {"notes": len(found), "skipped": skipped}
        return sorted(found, key=str.casefold)

    def tree(self) -> list[dict]:
        """Nested folders/files for the Archive panel."""
        root: dict = {"name": "", "children": {}}
        for path in self.list_notes():
            node = root
            parts = path.split("/")
            for part in parts[:-1]:
                node = node["children"].setdefault(part, {"name": part, "children": {}})
            node["children"][parts[-1]] = {"name": parts[-1], "path": path}

        def convert(node: dict) -> list[dict]:
            items = []
            for name, child in sorted(node["children"].items(), key=lambda kv: ("path" in kv[1], kv[0].casefold())):
                if "path" in child:
                    items.append({"type": "note", "name": name, "path": child["path"]})
                else:
                    items.append({"type": "folder", "name": name, "children": convert(child)})
            return items

        return convert(root)

    def read(self, path: str) -> dict:
        parts = self.clean(path)
        target = self._walk_dirs(parts)
        try:
            data, _ = self._read_bytes(target)
        except FileNotFoundError as exc:
            raise VaultError(f"No note at '{'/'.join(parts)}'.") from exc
        except OSError as exc:
            raise VaultError("The note could not be read.") from exc
        return {"path": "/".join(parts), "content": self._decode(data)}

    def read_page(self, path: str, offset: int = 0, limit: int = 16000) -> dict:
        note = self.read(path)
        content = note["content"]
        if offset < 0 or (content and offset >= len(content)) or (not content and offset):
            raise VaultError("That offset is past the end of the note; start at 0 or use next_offset.")
        chunk = content[offset:offset + limit]
        return {"path": note["path"], "content": chunk, "offset": offset, "total_chars": len(content),
                "next_offset": offset + limit if offset + limit < len(content) else None}

    def search(self, query: str, *, max_results: int = 20, literal_only: bool = False) -> list[dict]:
        """Exact (case-insensitive) matches first; else notes sharing 2+ distinctive words."""
        if not isinstance(query, str) or not query.strip():
            raise VaultError("Search text must not be empty.")
        max_results = max(1, min(100, int(max_results)))
        needle = query.casefold().strip()
        terms = () if literal_only else search_terms(query)
        matcher = re.compile(r"\b(?:" + "|".join(map(re.escape, terms)) + r")\b") if len(terms) >= 2 else None
        exact: list[dict] = []
        fallback: list[tuple[int, dict]] = []
        paths = self.list_notes()
        unreadable = checked = 0
        for path in paths:
            checked += 1
            try:
                content = self.read(path)["content"]
            except VaultError:
                unreadable += 1
                continue
            lines = content.splitlines()
            hits = [{"line": n, "text": line[:400]} for n, line in enumerate(lines, 1) if needle in line.casefold()][:8]
            if hits or needle in path.casefold():
                exact.append({"path": path, "matches": hits, "match": "exact"})
                if len(exact) >= max_results:
                    break
                continue
            if matcher is not None:
                words = set(matcher.findall(path.casefold()))
                snippets = []
                for n, line in enumerate(lines, 1):
                    found = set(matcher.findall(line.casefold()))
                    if found:
                        words |= found
                        if len(snippets) < 8:
                            snippets.append({"line": n, "text": line[:400]})
                if len(words) >= 2:
                    fallback.append((len(words), {"path": path, "matches": snippets, "match": "keywords",
                                                  "terms": sorted(words)}))
        results = exact or [item for _, item in sorted(fallback, key=lambda x: (-x[0], x[1]["path"].casefold()))][:max_results]
        self.last_search = {"checked": checked, "total": len(paths), "unreadable": unreadable,
                            "complete": checked == len(paths), "mode": "exact" if exact else "keywords"}
        return results

    # -- proposing changes ---------------------------------------------------
    def propose_create(self, path: str, content: str) -> ChangeProposal:
        self._require_write()
        parts = self.clean(path)
        self._encode(content)
        target = self.root.joinpath(*parts)
        self._check_root()
        probe = self.root
        for part in parts[:-1]:       # existing ancestors must be real folders
            probe = probe / part
            try:
                info = probe.lstat()
            except FileNotFoundError:
                break
            if _is_link(info) or not stat.S_ISDIR(info.st_mode):
                raise VaultError("A folder on that path is a link or not a folder.")
        try:
            target.lstat()
            raise VaultError("A note already exists there; edit it instead.")
        except FileNotFoundError:
            pass
        normalised = "/".join(parts)
        return ChangeProposal(normalised, "create", None, content, _diff(normalised, None, content),
                              root=str(self.root))

    def propose_file(self, path: str, data: bytes, description: str) -> ChangeProposal:
        """A new document she made (a presentation), to be written as bytes once approved. Never overwrites."""
        self._require_write()
        parts = self.clean(path, CREATION_SUFFIXES)
        if not isinstance(data, bytes) or not data or len(data) > MAX_CREATION_BYTES:
            raise VaultError("That document is empty or larger than 64 MB.")
        self._check_root()
        probe = self.root
        for part in parts[:-1]:
            probe = probe / part
            try:
                info = probe.lstat()
            except FileNotFoundError:
                break
            if _is_link(info) or not stat.S_ISDIR(info.st_mode):
                raise VaultError("A folder on that path is a link or not a folder.")
        try:
            self.root.joinpath(*parts).lstat()
            raise VaultError("A file already exists there; choose another name.")
        except FileNotFoundError:
            pass
        normalised = "/".join(parts)
        summary = description.strip() + "\n"
        return ChangeProposal(normalised, "create", None, summary, _diff(normalised, None, summary),
                              root=str(self.root), blob=data)

    def propose_edit(self, path: str, operation: str, text: str, old_text: str | None = None) -> ChangeProposal:
        self._require_write()
        parts = self.clean(path)
        self._encode(text)
        target = self._walk_dirs(parts)
        try:
            original, fingerprint = self._read_bytes(target)
        except FileNotFoundError as exc:
            raise VaultError("No such note; create it instead.") from exc
        before = self._decode(original)
        newline = "\r\n" if "\r\n" in before and "\n" not in before.replace("\r\n", "") else "\n"
        inserted = text.replace("\r\n", "\n").replace("\n", newline)
        if operation == "append":
            after = before + inserted
        elif operation == "prepend":
            after = ("﻿" + inserted + before[1:]) if before.startswith("﻿") else inserted + before
        elif operation in {"replace", "insert_before", "insert_after"}:
            if not isinstance(old_text, str) or not old_text or before.count(old_text) != 1:
                raise VaultError("old_text must match exactly one passage of the note (copy it exactly).")
            replacement = {"replace": inserted, "insert_before": inserted + old_text,
                           "insert_after": old_text + inserted}[operation]
            after = before.replace(old_text, replacement, 1)
        elif operation == "rewrite":
            after = inserted
        else:
            raise VaultError("Unknown edit operation.")
        self._encode(after)
        normalised = "/".join(parts)
        return ChangeProposal(normalised, operation, before, after, _diff(normalised, before, after),
                              fingerprint=fingerprint, original=original, root=str(self.root))

    # -- committing approved changes ----------------------------------------
    def commit(self, proposal: ChangeProposal) -> dict:
        """Apply an approved proposal; refuse if the note changed since the preview."""
        self._require_write()          # checked again: the grant may have changed while the user decided
        if proposal.root and proposal.root != str(self.root):
            raise VaultError("The granted folders changed since this change was previewed; nothing was written.")
        if proposal.blob is not None:
            if proposal.before is not None:
                raise VaultError("Documents she makes are only ever new files.")
            parts, data = self.clean(proposal.path, CREATION_SUFFIXES), proposal.blob
        else:
            parts = self.clean(proposal.path)
            data = self._encode(proposal.after)
        try:
            if proposal.before is None:
                target = self._walk_dirs(parts, create=True)
                self._publish_new(target, data)
                return {"status": "created", "path": proposal.path}
            if proposal.after == proposal.before:
                return {"status": "unchanged", "path": proposal.path}
            target = self._walk_dirs(parts)
            current, fingerprint = self._read_bytes(target)
            if current != proposal.original or fingerprint != proposal.fingerprint:
                raise VaultError("The note changed after the preview; nothing was written. Ask again for a fresh diff.")
            mode = stat.S_IMODE(target.lstat().st_mode)
            backup = self._backup(parts, current)
            current, fingerprint = self._read_bytes(target)
            if current != proposal.original or fingerprint != proposal.fingerprint:
                raise VaultError("The note changed while its backup was made; nothing was overwritten.")
            self._replace(target, data, mode)
            return {"status": "edited", "path": proposal.path, "backup": backup}
        except FileExistsError as exc:
            raise VaultError("A note appeared at that path meanwhile; nothing was overwritten.") from exc
        except OSError as exc:
            raise VaultError("The note could not be saved; check permissions and free space.") from exc

    @staticmethod
    def _encode(content: str) -> bytes:
        if not isinstance(content, str):
            raise VaultError("Note content must be text.")
        try:
            data = content.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise VaultError("The text contains invalid Unicode.") from exc
        if len(data) > MAX_NOTE_BYTES:
            raise VaultError("The note would exceed the 1 MiB limit.")
        return data

    def _temporary(self, directory: Path, data: bytes, mode: int = 0o600) -> Path:
        temporary = directory / f".maria-{uuid.uuid4().hex}.tmp"
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _BINARY, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if not _IS_WINDOWS:
            os.chmod(temporary, mode)
        return temporary

    def _publish_new(self, target: Path, data: bytes) -> None:
        temporary = self._temporary(target.parent, data, 0o644 if not _IS_WINDOWS else 0o600)
        try:
            if _IS_WINDOWS:
                os.rename(temporary, target)       # refuses an existing destination on Windows
            else:
                os.link(temporary, target)         # atomic, and fails if the name exists
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass

    def _replace(self, target: Path, data: bytes, mode: int) -> None:
        temporary = self._temporary(target.parent, data, mode)
        try:
            os.replace(temporary, target)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass

    def _backup(self, parts: tuple[str, ...], data: bytes) -> str:
        ensure_private_dir(self.backup_dir)
        label = re.sub(r"[^\w.-]+", "_", "__".join(parts))[:100]
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        destination = self.backup_dir / f"{stamp}-{uuid.uuid4().hex[:8]}-{label}.bak"
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _BINARY, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        return str(destination)
