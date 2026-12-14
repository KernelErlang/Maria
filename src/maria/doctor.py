"""`maria doctor`: a quick examination with a remedy for every ailment."""

from __future__ import annotations

import asyncio
import os
import platform
import shutil
import sys
from typing import TYPE_CHECKING

from maria.config import save_settings
from maria.paths import privacy_problems

if TYPE_CHECKING:  # pragma: no cover
    from maria.core import Maria


async def diagnose(maria: "Maria", *, probe_network: bool = True) -> list[dict]:
    checks: list[dict] = []

    def add(name: str, ok: bool | None, detail: str, fix: str = "") -> None:
        checks.append({"name": name, "ok": ok, "detail": detail, "fix": fix})

    add("Python", sys.version_info >= (3, 11), f"{platform.python_version()} on {platform.system()} {platform.machine()}",
        "Maria needs Python 3.11 or newer.")
    for label, path in (("Configuration folder", maria.paths.config_dir), ("Data folder", maria.paths.data_dir)):
        add(label, os.access(path, os.W_OK), str(path), "Check the folder's permissions or set MARIA_HOME.")
    # The slow parts run off her event loop, so she keeps answering while she examines herself.
    maria.privacy_problems = problems = await asyncio.to_thread(privacy_problems, maria.paths)
    windows = os.name == "nt"
    add("Private folders", not problems,
        " ".join(problems) if problems else
        ("Only you, SYSTEM and Administrators can open Maria's folders." if windows
         else "Only you can open Maria's folders."),
        "Run `maria doctor --repair` to make Maria's own folders private again"
        + (", or set MARIA_HOME to a folder inside your user profile." if windows else "."))
    try:
        exam = await asyncio.to_thread(maria.store.examine)
        add("Archive database", exam["verdict"] == "ok",
            f"{exam['verdict']}; {exam['conversations']} conversations, {exam['messages']} messages, "
            f"{exam['bytes'] / 1024 / 1024:.1f} MB", "Restore a backup (maria restore) if the database is damaged.")
    except Exception as exc:
        add("Archive database", False, str(exc), "Restore a backup (maria restore).")
    memory = maria.bank.stats()
    add("Memory journal", True, f"{memory['active']} active memories, Insight {memory['insight']} · {memory['journal']}")

    active = maria.settings.active_model
    ok, reason = maria.router.availability(active)

    async def ask_active():
        provider, _ = maria.router.resolve(active)
        return provider, await asyncio.wait_for(maria.router.client(provider).list_models(), 8)

    # The two network questions are asked side by side: each may wait seconds for a server that is not there.
    asked = await asyncio.gather(ask_active() if ok and probe_network else asyncio.sleep(0),
                                 maria.router.discover_local(timeout=1.2) if probe_network else asyncio.sleep(0),
                                 return_exceptions=True)
    if ok and probe_network:
        if isinstance(asked[0], BaseException):
            exc = asked[0]
            add("Active vessel", False, f"{active}: {exc or 'no answer'}",
                "Start the model server, or choose another model in Workshop → Vessels.")
        else:
            provider, models = asked[0]
            add("Active vessel", True, f"{active} ({provider.effective_locality()}); the server answers "
                                       f"({len(models)} models listed)")
    else:
        add("Active vessel", ok, active if ok else f"{active}: {reason}", "Choose a model in Workshop → Vessels.")
    if active.startswith("demo/"):
        add("Real model", None, "Maria is using the offline demo echo.",
            "Install Ollama (ollama.com) or LM Studio, or add a free cloud key, then run: maria setup")
    if probe_network:
        found = asked[1] if isinstance(asked[1], list) else []
        save_settings(maria.paths, maria.settings)
        add("Local model servers", bool(found) or None,
            ", ".join(f"{f['name']} ({len(f['models'])} models)" for f in found) or "none found on the usual ports",
            "" if found else "Optional: Ollama (11434), LM Studio (1234), llama.cpp (8080), Jan (1337)…")

    if maria.settings.vault.folders:
        vault = maria.vault
        for problem in maria.folder_problems:
            add(f"Folder · {problem['path'] or 'grants'}", False, problem["error"],
                "Grant the folder again in the Archive (Folders), or remove the grant.")
        for folder in (vault.vaults if vault else []):
            level = "read and write" if folder.access == "write" else "read only"
            try:
                count = len(await asyncio.to_thread(folder.list_notes))
            except Exception as exc:
                add(f"Folder · {folder.label}", False, f"{folder.root} ({level}): {exc}",
                    "Choose a smaller or readable folder.")
                continue
            if folder.access == "write" and not folder.disk_writable:
                add(f"Folder · {folder.label}", None, f"{folder.root}: granted {level}, but this account may not "
                    f"write there, so she treats it as read only ({count} notes)",
                    "Change the folder's permissions, or grant it read only.")
            else:
                add(f"Folder · {folder.label}", True, f"{folder.root} ({level}, {count} notes)")
        if vault:
            maria.note_index()
            if maria.index_notice:
                add("Passage search", None, maria.index_notice)
    else:
        add("Notes folders", None, "none granted (optional)",
            "The Archive (Folders) lets you grant Maria folders of notes, read only or read and write.")

    for runtime, purpose in (("npx", "Node-based covenants"), ("uvx", "Python-based covenants")):
        where = shutil.which(runtime)
        add(f"{runtime} for {purpose}", bool(where) or None, where or "not found",
            "" if where else ("Install Node.js (nodejs.org)" if runtime == "npx" else "Install uv (docs.astral.sh/uv)"))
    for server in maria.mcp.status():
        add(f"Covenant · {server['name']}", server["state"] in {"ready", "stopped"} and not server["error"],
            f"{server['state']} · {len(server['tools'])} tools" + (f" · {server['error']}" if server["error"] else ""),
            "Check the command in Workshop → Covenants." if server["error"] else "")
    return checks
