"""The folders Maria may use: each granted on its own, read only or read and write.

A ``Library`` holds one ``Vault`` per granted folder and offers the same interface as a single vault, so every
caller (tools, the passage index, the server, the MCP server) goes through the same guards. With one folder, note
paths are relative to it, exactly as before. With several, a path begins with the folder's label
(``Research/Plan.md``), and each operation is checked against that folder's own grant.
"""

from __future__ import annotations

from maria.vault.vault import ChangeProposal, Vault, VaultError, _diff, blocked_name


class Library:
    def __init__(self, vaults: list[Vault]):
        if not vaults:
            raise VaultError("No folder is granted.")
        seen: dict[str, Vault] = {}
        for vault in vaults:
            label = vault.label
            if not label or "/" in label or "\\" in label or blocked_name(label):
                raise VaultError(f"'{label}' cannot name a folder (no slashes, hidden or sensitive names).")
            if label.casefold() in seen:
                raise VaultError(f"Two folders are both called '{label}'; give one of them another name.")
            seen[label.casefold()] = vault
        self.vaults = list(vaults)
        self._by_label = seen
        self.last_listing: dict = {}
        self.last_search: dict = {}

    # -- what is granted -----------------------------------------------------------
    @property
    def single(self) -> bool:
        return len(self.vaults) == 1

    @property
    def roots(self) -> list:
        return [vault.root for vault in self.vaults]

    @property
    def root(self):
        """The folder's path when only one is granted (kept for callers that show a single location)."""
        return self.vaults[0].root

    @property
    def writable(self) -> bool:
        """True when at least one folder may be changed (with the user's approval)."""
        return any(vault.writable for vault in self.vaults)

    def folders(self) -> list[dict]:
        return [vault.describe() for vault in self.vaults]

    def describe_for_model(self) -> str:
        """The grants in words, for her system prompt and for list_notes."""
        def level(vault: Vault) -> str:
            return "read and write (each change needs the user's approval)" if vault.writable else "read only"
        if self.single:
            return f"one notes folder, {level(self.vaults[0])}; note paths are relative to it"
        names = "; ".join(f"'{vault.label}': {level(vault)}" for vault in self.vaults)
        return (f"{len(self.vaults)} notes folders ({names}). Every note path begins with its folder's name, "
                f"for example '{self.vaults[0].label}/Plan.md'")

    # -- routing --------------------------------------------------------------------
    def _split(self, path: str) -> tuple[Vault, str]:
        if self.single:
            return self.vaults[0], path
        if not isinstance(path, str) or not path.strip():
            raise VaultError("Give a note path that begins with its folder's name, such as "
                             f"'{self.vaults[0].label}/Plan.md'.")
        head, _, rest = path.strip().replace("\\", "/").partition("/")
        vault = self._by_label.get(head.casefold())
        if vault is None or not rest:
            names = ", ".join(f"'{v.label}'" for v in self.vaults)
            raise VaultError(f"A note path must begin with one of the granted folders ({names}), "
                             f"such as '{self.vaults[0].label}/Plan.md'.")
        return vault, rest

    def _full(self, vault: Vault, path: str) -> str:
        return path if self.single else f"{vault.label}/{path}"

    def access_of(self, path: str) -> dict:
        """Which folder a path belongs to, and whether she may change it."""
        vault, _ = self._split(path)
        return {"folder": vault.label, "access": vault.access, "writable": vault.writable, "note": vault.access_note}

    # -- reading --------------------------------------------------------------------
    def list_notes(self) -> list[str]:
        found: list[str] = []
        skipped = 0
        for vault in self.vaults:
            found += [self._full(vault, path) for path in vault.list_notes()]
            skipped += vault.last_listing.get("skipped", 0)
        self.last_listing = {"notes": len(found), "skipped": skipped}
        return found

    def tree(self) -> list[dict]:
        if self.single:
            return self.vaults[0].tree()

        def prefix(items: list[dict], label: str) -> list[dict]:
            out = []
            for item in items:
                if item["type"] == "note":
                    out.append({**item, "path": f"{label}/{item['path']}"})
                else:
                    out.append({**item, "children": prefix(item["children"], label)})
            return out

        return [{"type": "folder", "name": vault.label, "granted": True, "access": vault.access,
                 "writable": vault.writable, "children": prefix(vault.tree(), vault.label)} for vault in self.vaults]

    def read(self, path: str) -> dict:
        vault, inner = self._split(path)
        note = vault.read(inner)
        return {**note, "path": self._full(vault, note["path"])}

    def read_page(self, path: str, offset: int = 0, limit: int = 16000) -> dict:
        vault, inner = self._split(path)
        page = vault.read_page(inner, offset=offset, limit=limit)
        return {**page, "path": self._full(vault, page["path"])}

    def search(self, query: str, *, max_results: int = 20, literal_only: bool = False) -> list[dict]:
        if self.single:
            results = self.vaults[0].search(query, max_results=max_results, literal_only=literal_only)
            self.last_search = dict(self.vaults[0].last_search)
            return results
        exact: list[dict] = []
        related: list[dict] = []
        info = {"checked": 0, "total": 0, "unreadable": 0, "complete": True}
        for vault in self.vaults:
            results = vault.search(query, max_results=max_results, literal_only=literal_only)
            stats = vault.last_search
            for key in ("checked", "total", "unreadable"):
                info[key] += stats.get(key, 0)
            info["complete"] = info["complete"] and stats.get("complete", True)
            labelled = [{**item, "path": f"{vault.label}/{item['path']}"} for item in results]
            (exact if stats.get("mode") == "exact" and results else related).extend(labelled)
        if exact:
            results, info["mode"] = exact[:max_results], "exact"
        else:
            related.sort(key=lambda item: (-len(item.get("terms", ())), item["path"].casefold()))
            results, info["mode"] = related[:max_results], "keywords"
        self.last_search = info
        return results

    # -- changing (each folder's own grant decides) -----------------------------------
    def _labelled(self, vault: Vault, proposal: ChangeProposal) -> ChangeProposal:
        if not self.single:
            proposal.folder = vault.label
            proposal.diff = _diff(proposal.full_path, proposal.before, proposal.after)
        return proposal

    def propose_create(self, path: str, content: str) -> ChangeProposal:
        vault, inner = self._split(path)
        return self._labelled(vault, vault.propose_create(inner, content))

    def propose_file(self, path: str, data: bytes, description: str) -> ChangeProposal:
        vault, inner = self._split(path)
        return self._labelled(vault, vault.propose_file(inner, data, description))

    def propose_edit(self, path: str, operation: str, text: str, old_text: str | None = None) -> ChangeProposal:
        vault, inner = self._split(path)
        return self._labelled(vault, vault.propose_edit(inner, operation, text, old_text))

    def commit(self, proposal: ChangeProposal) -> dict:
        if self.single:
            vault = self.vaults[0]
        else:
            vault = self._by_label.get(proposal.folder.casefold())
            if vault is None:
                raise VaultError(f"The folder '{proposal.folder}' is no longer granted; nothing was written.")
        result = vault.commit(proposal)
        return {**result, "path": self._full(vault, result["path"])}
