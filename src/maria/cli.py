"""The `maria` command.

    maria                  open Maria's window (starts the local server)
    maria chat             converse in the terminal
    maria ask "…"          one question, one answer (scriptable; --json)
    maria setup            a guided first binding: name, model, notes, privacy
    maria doctor           check everything and suggest remedies
    maria models           list vessels and which are ready
    maria memory …         list, add, search, forget, journal, export, import
    maria index …          rebuild or clear the notes search index
    maria mcp …            list, catalog, add, remove, serve (Maria as an MCP server)
    maria backup / restore keep or bring back everything except API keys
"""

from __future__ import annotations

import asyncio
import getpass
import json
from pathlib import Path
import sys
import time
from typing import Optional
import zipfile

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from pydantic import ValidationError
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.table import Table

from maria import __version__
from maria.config import ConfigError, save_settings
from maria.paths import Paths
from maria.safety import safe_display

# On Windows, output sent through a pipe uses an old code page that lacks her marks (✓ ✦ ·): replace what cannot be
# written rather than crash. A real console is unaffected.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure") and (getattr(_stream, "encoding", "") or "").lower().replace("-", "") != "utf8":
        try:
            _stream.reconfigure(errors="replace")
        except (ValueError, OSError):
            pass

console = Console(highlight=False)
err = Console(stderr=True, highlight=False)
app = typer.Typer(add_completion=False, invoke_without_command=True, no_args_is_help=False,
                  help="Maria: a moonlit, local-first AI companion with memory, notes and MCP covenants.",
                  rich_markup_mode="rich")
memory_app = typer.Typer(help="Maria's journal of long-term memories.", no_args_is_help=True)
index_app = typer.Typer(help="The search index over your notes.", no_args_is_help=True)
folders_app = typer.Typer(help="Folders Maria may use: read only, or read and write.", no_args_is_help=True)
mcp_app = typer.Typer(help="Covenants: MCP servers Maria may call, and Maria as an MCP server.", no_args_is_help=True)
app.add_typer(memory_app, name="memory")
app.add_typer(index_app, name="index")
app.add_typer(folders_app, name="folders")
app.add_typer(mcp_app, name="mcp")

GOLD = "#d8c48a"
BLOOD = "#b3242e"
_state: dict = {}


def paths() -> Paths:
    return Paths.resolve(home=_state.get("home"), config=_state.get("config"))


def make_maria():
    from maria.core import Maria
    try:
        maria = Maria(paths())
    except ConfigError as exc:
        err.print(f"[{BLOOD}]Configuration problem:[/] {exc}")
        raise typer.Exit(2)
    if _state.get("tool_mode"):
        maria.settings.tools.tool_mode = _state["tool_mode"]
    return maria


def _version(value: bool) -> None:
    if value:
        console.print(f"maria {__version__}")
        raise typer.Exit()


@app.callback()
def main(ctx: typer.Context,
         home: Optional[Path] = typer.Option(None, "--home", help="Keep config and data under this folder (MARIA_HOME)."),
         config: Optional[Path] = typer.Option(None, "--config", help="Settings file to use (MARIA_CONFIG)."),
         tool_mode: Optional[str] = typer.Option(None, "--tool-mode", help="auto, native or json, for this session."),
         version: bool = typer.Option(False, "--version", callback=_version, is_eager=True, help="Show the version.")):
    if tool_mode and tool_mode not in {"auto", "native", "json"}:
        raise typer.BadParameter("--tool-mode must be auto, native or json")
    _state.update(home=home, config=config, tool_mode=tool_mode)
    if ctx.invoked_subcommand is None:
        # A bare `maria` opens her window. Pass every option: invoked this way, Typer would hand serve its
        # unparsed option objects (which once crashed and, worse, rotated the token on every start).
        ctx.invoke(serve, port=None, no_browser=False, desktop=False, lan=False, new_token=False)


@app.command()
def serve(port: int = typer.Option(None, "--port", help="Port (default 7777, or the one in settings)."),
          no_browser: bool = typer.Option(False, "--no-browser", help="Do not open a browser window."),
          desktop: bool = typer.Option(False, "--desktop", help="Open in a native window (needs pywebview)."),
          lan: bool = typer.Option(False, "--lan", help="Also listen on your local network (token required)."),
          new_token: bool = typer.Option(False, "--new-token", help="Rotate the access token first.")):
    """Start Maria's local server and open her window."""
    from maria.config import load_settings
    from maria.server.launch import load_token, serve as run_server

    resolved = paths().ensure()
    if new_token:
        load_token(resolved, rotate=True)
        console.print("A new token was forged; old browser sessions must be reopened with `maria`.")
    try:
        settings = load_settings(resolved)
    except ConfigError as exc:
        err.print(f"[{BLOOD}]Configuration problem:[/] {exc}")
        raise typer.Exit(2)
    code = run_server(resolved, host=settings.server.host, port=port or settings.server.port,
                      open_browser=settings.server.open_browser and not no_browser, desktop=desktop,
                      lan=lan or settings.server.allow_lan, console=console, tool_mode=_state.get("tool_mode"))
    raise typer.Exit(code)


@app.command("open")
def open_window():
    """Open the window of a Maria that is already running."""
    from maria.server.launch import open_running
    if not open_running(paths()):
        console.print("Maria is not running. Start her with [bold]maria[/].")
        raise typer.Exit(1)


@app.command()
def stop():
    """Let a running Maria rest (stop her server), e.g. one started from a desktop shortcut."""
    from maria.server.launch import stop_running
    result = stop_running(paths())
    if result is False:
        console.print("Maria is not running.")
    elif result is None:
        err.print(f"[{BLOOD}]She did not answer the request to rest.[/] Close the window or terminal she runs in.")
        raise typer.Exit(1)
    else:
        console.print("She rests now. Good night, hunter.")


# -- conversation in the terminal ---------------------------------------------------------
async def _cli_approval(record: dict) -> dict:
    payload = record["payload"]
    kind = record["kind"]
    console.print()
    if kind == "note_write":
        console.print(Panel(safe_display(payload.get("diff", ""))[:6000] or "(empty)",
                            title=f"Maria wishes to {payload.get('action', 'change')} {payload.get('path')}",
                            border_style=GOLD))
        question = "Apply this change?"
    elif kind == "tool":
        console.print(Panel(safe_display(payload.get("arguments", "")), title=f"Covenant tool: {payload.get('label')}",
                            border_style=GOLD))
        question = "Allow this tool call?"
    elif kind == "consent":
        question = (f"Send this conversation to {payload.get('provider')} ({payload.get('model')}), a cloud service?")
    elif kind == "memory":
        question = f"May Maria remember: “{payload.get('text')}”?"
    else:
        question = f"Allow {kind}?"
    answer = await asyncio.to_thread(Prompt.ask, f"[bold]{question}[/] [dim](y = once, a = always, N = no)[/]",
                                     choices=["y", "a", "n"], default="n", show_choices=False, console=console)
    return {"decision": {"y": "allow", "a": "always"}.get(answer, "deny")}


async def _stream_turn(maria, conversation_id: str, text: str, *, model: str | None = None, mode: str = "normal",
                       quiet: bool = False) -> dict:
    from maria.agent.runner import TurnRequest

    run = maria.start_run(TurnRequest(conversation_id, text=text, model=model, mode=mode))
    in_reasoning = False
    printed_text = False
    try:
        async for event in run.follow():
            kind = event["type"]
            if quiet:
                continue
            if kind == "reasoning" and maria.settings.ui.show_reasoning:
                if not in_reasoning:
                    console.print("[dim italic]⟡ thinking…[/]")
                    in_reasoning = True
                console.print(safe_display(event["text"]), style="dim italic", end="")
            elif kind == "text":
                if in_reasoning:
                    console.print()
                    in_reasoning = False
                if not printed_text:
                    console.print(f"[bold {GOLD}]Maria ›[/] ", end="")
                    printed_text = True
                console.print(safe_display(event["text"]), end="", markup=False)
            elif kind == "step_text":
                pass
            elif kind == "division":
                stage = event.get("stage")
                if stage == "planning":
                    console.print("[dim]  ⚔ dividing the hunt…[/]")
                elif stage == "plan":
                    tasks = {t["id"]: t for t in event.get("subtasks", [])}
                    console.print(f"[{GOLD}]  ⚔ {len(tasks)} subtasks[/] [dim](planned by {safe_display(event.get('planner') or '?')})[/]")
                    for n, ident in enumerate(event.get("order", []), 1):
                        t = tasks[ident]
                        console.print(f"[dim]    {n}. [{t['tier']}] {safe_display(t['title'])} · complexity {t['complexity']}, "
                                      f"importance {t['importance']} → {safe_display(t['model'] or 'no vessel')}[/]")
                elif stage == "assembling":
                    console.print(f"[dim]  ⚔ {event.get('done', 0)}/{event.get('total', 0)} done; assembling the answer…[/]")
            elif kind == "subtask":
                status = event.get("status")
                if status == "done":
                    console.print(f"[dim]    ✓ {event['id']} by {safe_display(event.get('model', ''))} ({event.get('ms', 0)} ms)[/]")
                elif status in {"retry", "failed"}:
                    console.print(f"[yellow]    ✗ {event['id']} {safe_display(event.get('model', ''))}: "
                                  f"{safe_display(event.get('error', ''))}[/]")
            elif kind == "tool_start":
                console.print(f"\n[dim]  ⚙ {event.get('label') or event['name']} {safe_display(event.get('args', ''))[:120]}[/]")
            elif kind == "tool_end":
                mark = "✓" if event["ok"] else "✗"
                console.print(f"[dim]    {mark} {safe_display(event.get('summary', ''))} ({event.get('ms', 0)} ms)[/]")
            elif kind == "notice":
                color = {"warn": "yellow", "error": BLOOD}.get(event.get("level"), "dim")
                console.print(f"\n[{color}]  ✦ {safe_display(event['text'])}[/]")
            elif kind == "error":
                console.print(f"\n[{BLOOD}]  {safe_display(event['error'])}[/]")
            elif kind == "message" and event["message"]["role"] == "assistant":
                meta = event["message"].get("meta") or {}
                if not printed_text and not meta.get("steps"):
                    console.print(Markdown(safe_display(event["message"]["content"])))
                elif meta.get("local"):
                    pass
                console.print()
                sources = meta.get("sources") or []
                if sources:
                    console.print("[dim]  Sources: " + "; ".join(
                        safe_display(s.get("url") or (s.get("path", "") + (f":L{s['lines']}" if s.get("lines") else ""))
                                     or s.get("title", "")) for s in sources[:8]) + "[/]")
                steps = meta.get("steps") or []
                tools_used = [t for s in steps for t in s.get("tools", [])]
                timing = meta.get("timing") or {}
                if tools_used or timing.get("total_ms"):
                    console.print(f"[dim]  {event['message'].get('model') or ''} · {len(tools_used)} tool call(s) · "
                                  f"{(timing.get('total_ms') or 0) / 1000:.1f}s[/]")
    except (KeyboardInterrupt, asyncio.CancelledError):
        maria.cancel_run(run.id)
        console.print(f"\n[{BLOOD}]  (stopped)[/]")
    if run.task:
        try:
            await run.task
        except asyncio.CancelledError:
            pass
    return run.result or {"status": run.status}


@app.command()
def chat(model: Optional[str] = typer.Option(None, "--model", "-m", help="provider/model for this session."),
         veil: Optional[str] = typer.Option(None, "--veil", help="open, ask or veiled."),
         dream: bool = typer.Option(False, "--dream", help="Incognito: nothing is saved or remembered.")):
    """Converse with Maria in the terminal."""
    from maria.persona import greeting

    async def session() -> None:
        maria = make_maria()
        await maria.start(rituals=False)
        maria.approvals.interactive = _cli_approval
        conversation = maria.new_conversation(veil=veil, dream=dream, model=model or "")
        settings = maria.settings
        console.print(Panel.fit(f"[italic]{greeting(settings.persona.address_as or settings.user_name)}[/]\n\n"
                                f"[dim]Vessel: {model or settings.active_model} · veil: {conversation['veil']}"
                                f"{' · dreaming' if dream else ''}\n/help for commands · /exit to leave[/]",
                                title=f"[bold {GOLD}]✦ Maria[/]", border_style=GOLD))
        current_model = model
        try:
            while True:
                try:
                    text = await asyncio.to_thread(Prompt.ask, f"\n[bold {BLOOD}]You ›[/]", console=console)
                except (EOFError, KeyboardInterrupt):
                    break
                text = text.strip()
                if not text:
                    continue
                lower = text.lower()
                if lower in {"/exit", "/quit", "/q", "exit", "quit"}:
                    break
                if lower == "/new":
                    conversation = maria.new_conversation(veil=conversation["veil"], dream=dream, model=current_model or "")
                    console.print("[dim]A fresh page.[/]")
                    continue
                if lower.startswith("/veil"):
                    parts = lower.split()
                    if len(parts) == 2 and parts[1] in {"open", "ask", "veiled"}:
                        maria.store_for(conversation["id"]).update_conversation(conversation["id"], veil=parts[1])
                        conversation["veil"] = parts[1]
                        console.print(f"[dim]Veil: {parts[1]}.[/]")
                    else:
                        console.print("Usage: /veil open|ask|veiled")
                    continue
                if lower.startswith("/model"):
                    parts = text.split(maxsplit=1)
                    if len(parts) == 2:
                        current_model = parts[1].strip()
                        maria.store_for(conversation["id"]).update_conversation(conversation["id"], model=current_model)
                        console.print(f"[dim]Vessel for this conversation: {current_model}[/]")
                    else:
                        console.print(f"[dim]Current: {current_model or maria.settings.active_model}. "
                                      "Use /model provider/model; `maria models` lists them.[/]")
                    continue
                if lower == "/compact":
                    from maria.agent.runner import compact_conversation
                    report = await compact_conversation(maria, conversation["id"])
                    console.print(f"[dim]{report.get('reason') or 'Older pages condensed.'}[/]")
                    continue
                await _stream_turn(maria, conversation["id"], text, model=current_model)
        finally:
            await maria.close()
        console.print(f"\n[italic {GOLD}]Rest now. The night will keep.[/]")

    asyncio.run(session())


@app.command()
def ask(question: str = typer.Argument(..., help="Your question (use quotes)."),
        model: Optional[str] = typer.Option(None, "--model", "-m"),
        mode: str = typer.Option("normal", "--mode", help="normal, ask (no tools), notes (grounded), web, "
                                                            "divide (split into subtasks by complexity)."),
        keep: bool = typer.Option(False, "--keep", help="Save the exchange as a conversation."),
        as_json: bool = typer.Option(False, "--json", help="Print a JSON result for scripts.")):
    """Ask one question and print the answer."""
    if mode not in {"normal", "ask", "notes", "web", "divide"}:
        raise typer.BadParameter("--mode must be normal, ask, notes, web or divide")

    async def once() -> int:
        maria = make_maria()
        await maria.start(rituals=False)
        if sys.stdin.isatty() and not as_json:
            maria.approvals.interactive = _cli_approval
        else:
            async def refuse(record: dict) -> dict:
                return {"decision": "deny"}
            maria.approvals.interactive = refuse
        try:
            conversation = maria.new_conversation(dream=not keep, model=model or "", origin="cli")
            result = await _stream_turn(maria, conversation["id"], question, model=model, mode=mode, quiet=as_json)
            if as_json:
                message = maria.store_for(conversation["id"]).active_path(conversation["id"])[-1]
                meta = message.get("meta") or {}
                print(json.dumps({"status": result.get("status"), "answer": message["content"], "model": message["model"],
                                  "sources": meta.get("sources", []), "notices": meta.get("notices", []),
                                  "timing": meta.get("timing")}, ensure_ascii=False, indent=2))
            return 0 if result.get("status") in {"ok", "partial"} else 1
        finally:
            await maria.close()

    raise typer.Exit(asyncio.run(once()))


# -- setup and health ---------------------------------------------------------------------
@app.command()
def setup():
    """A guided first binding: your name, a model, notes and privacy."""
    from maria.llm.providers import CLOUD_PRESETS
    from maria.vault.vault import Vault, VaultError

    async def wizard() -> None:
        maria = make_maria()
        console.print(Panel.fit("[italic]Let us bind you a vessel, and learn how you wish to be served.[/]",
                                title=f"[bold {GOLD}]✦ Maria · Setup[/]", border_style=GOLD))
        name = Prompt.ask("How shall I address you?", default=maria.settings.user_name or "", console=console)
        patch: dict = {"user_name": name.strip()[:80], "onboarded": True}
        console.print("[dim]Listening for local model servers…[/]")
        found = await maria.router.discover_local()
        save_settings(maria.paths, maria.settings)
        choices: list[str] = []
        for server in found:
            console.print(f"  [bold]{server['name']}[/]: {len(server['models'])} models")
            choices += [f"{server['provider']}/{m}" for m in server["models"]]
        if not found:
            console.print("  No local server answered. Ollama (ollama.com) or LM Studio (lmstudio.ai) keep your words "
                          "on this machine.")
        if Confirm.ask("Add a free cloud provider key as well?", default=not found, console=console):
            for number, preset in enumerate(CLOUD_PRESETS, 1):
                console.print(f"  {number}. [bold]{preset.name}[/] [dim]{preset.blurb}[/]")
            index = IntPrompt.ask("Which one?", default=1, console=console)
            preset = CLOUD_PRESETS[max(1, min(len(CLOUD_PRESETS), index)) - 1]
            if preset.signup_url:
                console.print(f"  Get a key at [link={preset.signup_url}]{preset.signup_url}[/]")
            key = getpass.getpass("  Paste the key (hidden): ").strip()
            if key:
                maria.secrets.set(preset.id, key)
                provider = maria.settings.provider(preset.id)
                provider.enabled = True
                try:
                    models = await maria.router.refresh_models(preset.id)
                    console.print(f"  {len(models)} models found.")
                except Exception as exc:
                    console.print(f"  [yellow]Could not list models yet ({exc}); suggested ones are offered.[/]")
                save_settings(maria.paths, maria.settings)
                choices += [f"{preset.id}/{m}" for m in (provider.models or list(preset.suggested))[:30]]
        if choices:
            for number, ref in enumerate(choices[:40], 1):
                console.print(f"  {number:>2}. {ref}")
            pick = IntPrompt.ask("Which model shall be my vessel?", default=1, console=console)
            patch["active_model"] = choices[max(1, min(len(choices), pick)) - 1]
        else:
            console.print("  I will speak through the offline demo echo until a model is bound (maria setup again).")
        granted = maria.settings.vault.folders
        notes = Prompt.ask("A notes folder I may read (Markdown; blank to skip)",
                           default=granted[0].path if granted else "", console=console).strip()
        if notes:
            writable = Confirm.ask("May I also change notes there? (each change still waits for your approval)",
                                   default=bool(granted and granted[0].access == "write"), console=console)
            access = "write" if writable else "read"
            try:
                Vault(notes, maria.paths.backups_dir, access=access)
                folder = str(Path(notes).expanduser().resolve())
                others = [g.model_dump() for g in granted[1:]]
                patch["vault"] = {"folders": [{"path": folder, "access": access}] + others}
            except VaultError as exc:
                console.print(f"  [yellow]{exc} Skipping the notes folder.[/]")
        intensity = IntPrompt.ask("My manner: 0 Veiled, 1 Measured, 2 Huntress, 3 Astral",
                                  default=maria.settings.persona.intensity, console=console)
        patch["persona"] = {"intensity": max(0, min(3, intensity))}
        veil = Prompt.ask("Cloud privacy by default: open, ask (consent per provider) or veiled (local only)",
                          choices=["open", "ask", "veiled"], default=maria.settings.privacy.default_veil, console=console)
        patch["privacy"] = {"default_veil": veil}
        maria.update_settings(patch)
        await maria.router.aclose()
        console.print(f"\n[bold {GOLD}]Bound.[/] Open my window with [bold]maria[/], or talk here with [bold]maria chat[/].")

    asyncio.run(wizard())


@app.command()
def doctor(repair: bool = typer.Option(False, "--repair",
                                       help="First make Maria's own folders and files private again.")):
    """Check everything and suggest remedies."""
    from maria.doctor import diagnose
    from maria.paths import Paths, repair_privacy

    if repair:
        try:
            changed = repair_privacy(Paths.resolve().ensure())
        except OSError as exc:
            err.print(f"[{BLOOD}]Could not repair the permissions:[/] {safe_display(str(exc))}")
            raise typer.Exit(1)
        for line in changed or ["Nothing needed changing: her folders were already private."]:
            console.print(f"[{GOLD}]·[/] {safe_display(line)}")

    async def examine() -> list[dict]:
        maria = make_maria()
        try:
            return await diagnose(maria)
        finally:
            await maria.router.aclose()

    checks = asyncio.run(examine())
    table = Table(title="Maria's examination", border_style=GOLD, show_lines=False)
    table.add_column("")
    table.add_column("Check", style="bold")
    table.add_column("Finding")
    table.add_column("Remedy", style="dim")
    for check in checks:
        mark = {True: "[green]✓[/]", False: f"[{BLOOD}]✗[/]", None: "[yellow]·[/]"}[check["ok"]]
        table.add_row(mark, check["name"], safe_display(check["detail"]), check["fix"] if check["ok"] is not True else "")
    console.print(table)
    raise typer.Exit(0 if all(c["ok"] is not False for c in checks) else 1)


@app.command()
def models(all_models: bool = typer.Option(False, "--all", help="Include unavailable providers.")):
    """List vessels (models) and whether they are ready."""
    maria = make_maria()
    settings = maria.settings
    table = Table(border_style=GOLD)
    for column in ("", "Model", "Where", "Context", "Note"):
        table.add_column(column)
    for provider in settings.providers:
        names = provider.models or []
        if not names and not all_models:
            continue
        for model in names or ["(none discovered)"]:
            ref = f"{provider.id}/{model}"
            ok, reason = maria.router.availability(ref)
            if not ok and not all_models:
                continue
            active = "★" if ref == settings.active_model else ""
            table.add_row(active, ref, provider.effective_locality(), f"{maria.router.context_window(ref):,}",
                          reason or "")
    console.print(table)
    console.print("[dim]Set one with: maria chat -m provider/model, or in the window (Workshop → Vessels).[/]")


# -- memory -----------------------------------------------------------------------------------
@memory_app.command("list")
def memory_list(kind: Optional[str] = typer.Argument(None), archived: bool = typer.Option(False, "--archived")):
    """Show memories."""
    maria = make_maria()
    maria.bank.sync_journal()
    rows = maria.store.list_memories(status="archived" if archived else "active", kind=kind)
    table = Table(border_style=GOLD)
    for column in ("ID", "Kind", "Memory", "Importance"):
        table.add_column(column)
    for memory in rows:
        table.add_row(memory["id"], memory["kind"], safe_display(memory["text"]),
                      f"{memory['importance']:.2f}" + (" 📌" if memory["pinned"] else ""))
    console.print(table)
    stats = maria.bank.stats()
    console.print(f"[dim]Insight {stats['insight']} · journal: {stats['journal']}[/]")


@memory_app.command("add")
def memory_add(text: str, kind: str = typer.Option("fact", "--kind"), pin: bool = typer.Option(False, "--pin")):
    """Inscribe a memory."""
    from maria.memory.bank import MemoryRejected
    maria = make_maria()
    try:
        memory, created = maria.bank.remember(text, kind=kind, importance=0.8, source="user", pinned=pin)
    except MemoryRejected as exc:
        err.print(str(exc))
        raise typer.Exit(1)
    console.print(f"{'Inscribed' if created else 'Reinforced'}: {memory['text']} ({memory['id']})")


@memory_app.command("search")
def memory_search(query: str):
    """Search memories and past conversations."""
    maria = make_maria()
    for memory in maria.store.search_memories(query, limit=20, status=None):
        console.print(f"[{GOLD}]{memory['id']}[/] [{memory['kind']}] {safe_display(memory['text'])}")
    for hit in maria.store.search_messages(query, limit=10):
        console.print(f"[dim]{hit['conversation_title']}[/] ({hit['role']}): {safe_display(hit['snippet'])}")


@memory_app.command("forget")
def memory_forget(memory_id: str, hard: bool = typer.Option(False, "--hard", help="Erase instead of archiving.")):
    """Archive (or erase) a memory."""
    maria = make_maria()
    if not maria.bank.forget(memory_id, hard=hard):
        err.print("No memory with that id.")
        raise typer.Exit(1)
    console.print("Erased." if hard else "Archived.")


@memory_app.command("journal")
def memory_journal():
    """Print the journal file's location and contents."""
    maria = make_maria()
    maria.bank.sync_journal()
    maria.bank.export_journal()
    console.print(f"[dim]{maria.paths.journal_file}[/]\n")
    console.print(Markdown(maria.bank.render_journal()))


@memory_app.command("stats")
def memory_stats():
    """Counts, Insight and storage."""
    maria = make_maria()
    stats, store = maria.bank.stats(), maria.store.stats()
    console.print(f"Insight [bold {GOLD}]{stats['insight']}[/] · {stats['active']} active · {stats['archived']} archived")
    console.print(f"Database {store['bytes'] / 1024:.0f} KB ({store['message_bytes'] / 1024:.0f} KB of compressed "
                  f"messages) · {store['conversations']} conversations · {store['messages']} messages")


@memory_app.command("export")
def memory_export(out: Path = typer.Argument(Path("maria-memories.json"))):
    """Export memories to JSON."""
    maria = make_maria()
    payload = {"maria_memories": 1, "version": __version__, "memories": maria.store.list_memories(status=None, limit=100000)}
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    console.print(f"{len(payload['memories'])} memories written to {out}")


@memory_app.command("import")
def memory_import(source: Path):
    """Import memories from a JSON export."""
    from maria.memory.bank import MemoryRejected
    maria = make_maria()
    data = json.loads(source.read_text(encoding="utf-8"))
    added = 0
    for item in data.get("memories", []):
        try:
            _, created = maria.bank.remember(str(item.get("text", "")), kind=str(item.get("kind", "fact")),
                                             importance=float(item.get("importance", 0.7)), source="import")
            added += created
        except (MemoryRejected, ValueError, TypeError):
            continue
    console.print(f"{added} new memories.")


# -- notes index ------------------------------------------------------------------------------
# -- granted folders ----------------------------------------------------------------------
def _grant_matches(grant, which: str, label: str) -> bool:
    from maria.config import _same_path
    return which.casefold() in {label.casefold(), (grant.label or "").casefold()} or _same_path(grant.path, which)


@folders_app.command("list")
def folders_list():
    """Show each granted folder and what she may do there."""
    maria = make_maria()
    vault = maria.vault
    if not maria.settings.vault.folders:
        console.print("No folder is granted. Grant one with: maria folders grant PATH [--write]")
        return
    for folder in (vault.folders() if vault else []):
        level = "read and write" if folder["writable"] else "read only"
        extra = "" if folder["writable"] or folder["access"] == "read" else " (the system refuses writes)"
        console.print(f"  [bold]{folder['label']}[/]  {level}{extra}\n    {folder['path']}")
    for problem in maria.folder_problems:
        err.print(f"  [{BLOOD}]{problem['path'] or 'grants'}: {problem['error']}[/]")


@folders_app.command("grant")
def folders_grant(path: Path = typer.Argument(..., help="The folder to grant."),
                  write: bool = typer.Option(False, "--write", help="Also let her change notes (each change needs "
                                                                     "your approval). Default: read only."),
                  name: Optional[str] = typer.Option(None, "--name", help="The name note paths use for it.")):
    """Grant a folder, read only unless --write is given (granting it again changes its access)."""
    maria = make_maria()
    folder = str(path.expanduser().resolve())
    grants = [g.model_dump() for g in maria.settings.vault.folders]
    from maria.config import _same_path
    entry = {"path": folder, "access": "write" if write else "read", "label": name}
    grants = [g for g in grants if not _same_path(g["path"], folder)] + [entry]
    try:
        maria.update_settings({"vault": {"folders": grants}})
    except ValidationError as exc:
        err.print(f"[{BLOOD}]{exc.errors()[0]['msg']}[/]")
        raise typer.Exit(2)
    _ = maria.vault                      # build the grants now, to report a refused one
    problem = next((p for p in maria.folder_problems if _same_path(p["path"] or "/", folder)), None)
    if problem:
        maria.update_settings({"vault": {"folders": [g for g in grants if not _same_path(g["path"], folder)]}})
        err.print(f"[{BLOOD}]Not granted:[/] {problem['error']}")
        raise typer.Exit(1)
    console.print(f"Granted {folder}, {'read and write' if write else 'read only'}.")


@folders_app.command("revoke")
def folders_revoke(which: str = typer.Argument(..., help="The folder's path or name.")):
    """Take a folder back: she can no longer read or change it."""
    maria = make_maria()
    vault = maria.vault
    labels = {str(v.root): v.label for v in (vault.vaults if vault else [])}
    grants = maria.settings.vault.folders
    keep = [g for g in grants if not _grant_matches(g, which, labels.get(str(Path(g.path).expanduser().resolve()), ""))]
    if len(keep) == len(grants):
        err.print(f"No granted folder matches '{which}'. See: maria folders list")
        raise typer.Exit(1)
    maria.update_settings({"vault": {"folders": [g.model_dump() for g in keep]}})
    console.print(f"Revoked. {len(keep)} folder(s) remain granted.")


@index_app.command("rebuild")
def index_rebuild():
    """Rebuild the search index over your notes."""
    maria = make_maria()
    index = maria.note_index()
    if index is None:
        err.print(maria.vault_error or "No folder is granted (maria folders grant PATH, or the Archive).")
        raise typer.Exit(1)
    if maria.index_notice:
        err.print(maria.index_notice)
    started = time.perf_counter()
    stats = asyncio.run(index.rebuild())
    console.print(f"Indexed: {json.dumps(stats)} in {time.perf_counter() - started:.1f}s")


@index_app.command("clear")
def index_clear():
    """Delete the search index (your notes are untouched)."""
    maria = make_maria()
    index = maria.note_index()
    if index is None:
        err.print("No folder is granted.")
        raise typer.Exit(1)
    index.clear()
    console.print("Index cleared.")


# -- covenants (MCP) -----------------------------------------------------------------------------
@mcp_app.command("list")
def mcp_list():
    """Show configured covenants."""
    from maria.mcp.manager import MCPManager
    manager = MCPManager(paths().ensure().mcp_file)
    if not manager.servers:
        console.print("No covenants yet. Try: maria mcp catalog")
    for name, state in manager.servers.items():
        config = state.config
        target = config.get("url") or " ".join([config.get("command", "")] + config.get("args", []))
        console.print(f"[bold]{name}[/] {'(disabled) ' if config.get('disabled') else ''}[dim]{target}[/]")


@mcp_app.command("catalog")
def mcp_catalog():
    """Recommended covenants you can add in one step."""
    from maria.mcp.catalog import CATALOG
    for entry in CATALOG:
        needs = ", ".join(i["key"] for i in entry.get("inputs", []))
        console.print(f"[bold {GOLD}]{entry['id']}[/] {entry['name']} [dim]({entry['runtime']}"
                      f"{', offline' if entry['offline'] else ''})[/]\n    {entry['description']}"
                      + (f"\n    [dim]needs: {needs}[/]" if needs else ""))


@mcp_app.command("add")
def mcp_add(entry: str, values: list[str] = typer.Argument(None, help="key=value inputs, e.g. folder=~/Notes")):
    """Add a covenant from the catalog."""
    from maria.config import SecretStore
    from maria.mcp.catalog import BY_ID, build_config
    from maria.mcp.manager import MCPManager

    resolved = paths().ensure()
    if entry not in BY_ID:
        err.print("Unknown covenant; see `maria mcp catalog`.")
        raise typer.Exit(1)
    given = dict(v.split("=", 1) for v in (values or []) if "=" in v)
    for item in BY_ID[entry].get("inputs", []):
        if item["kind"] == "secret":
            secret = given.pop(item["key"], "") or getpass.getpass(f"{item['label']} (hidden): ")
            if secret.strip():
                SecretStore(resolved.secrets_file).set("env:" + item["key"], secret.strip())
        elif item["key"] not in given:
            given[item["key"]] = Prompt.ask(item["label"], console=console)
        if item["kind"] == "path" and item["key"] in given:
            given[item["key"]] = str(Path(given[item["key"]]).expanduser().resolve())
    name, config = build_config(entry, given)
    MCPManager(resolved.mcp_file).upsert(name, config)
    console.print(f"Covenant [bold]{name}[/] added. It starts with Maria.")


@mcp_app.command("remove")
def mcp_remove(name: str):
    """Remove a covenant."""
    from maria.mcp.manager import MCPManager
    manager = MCPManager(paths().ensure().mcp_file)
    if name not in manager.servers:
        err.print("No such covenant.")
        raise typer.Exit(1)
    asyncio.run(manager.remove(name))
    console.print("Removed.")


@mcp_app.command("serve")
def mcp_serve():
    """Run Maria as an MCP server on stdio (for Claude Desktop, Claude Code, Cursor…)."""
    from maria.mcp.server import serve_stdio

    async def run() -> None:
        maria = make_maria()
        await maria.start(mcp=False, rituals=False)
        try:
            await serve_stdio(maria)
        finally:
            await maria.close()

    asyncio.run(run())


# -- backups -------------------------------------------------------------------------------------
@app.command()
def backup(out: Optional[Path] = typer.Argument(None, help="Where to write the zip.")):
    """Back up settings, covenants, conversations, memories and the journal (never API keys)."""
    from maria.server.app import make_backup
    maria = make_maria()
    target = out or Path(f"maria-backup-{time.strftime('%Y%m%d-%H%M')}.zip")
    target.write_bytes(make_backup(maria))
    maria.store.close()
    console.print(f"Kept safe in [bold]{target}[/] ({target.stat().st_size / 1024:.0f} KB).")


@app.command()
def restore(archive: Path, yes: bool = typer.Option(False, "--yes", help="Do not ask for confirmation.")):
    """Restore a backup zip (stop Maria first). Current files are kept with a .before-restore suffix."""
    resolved = paths().ensure()
    with zipfile.ZipFile(archive) as bundle:
        names = set(bundle.namelist())
        if "maria.db" not in names:
            err.print("That zip is not a Maria backup.")
            raise typer.Exit(1)
        if not yes and not Confirm.ask("Replace Maria's current data with this backup?", default=False, console=console):
            raise typer.Exit(1)
        targets = {"maria.db": resolved.db_file, "settings.json": resolved.settings_file,
                   "mcp.json": resolved.mcp_file, "MARIA_MEMORY.md": resolved.journal_file}
        for name, target in targets.items():
            if name not in names:
                continue
            if target.exists():
                target.replace(target.with_name(target.name + ".before-restore"))
            for suffix in ("-wal", "-shm"):
                sidecar = target.with_name(target.name + suffix)
                if name == "maria.db" and sidecar.exists():
                    sidecar.unlink()
            target.write_bytes(bundle.read(name))
            target.chmod(0o600)
    console.print("Restored. Welcome back.")


@app.command()
def token(rotate: bool = typer.Option(False, "--rotate", help="Forge a new token (signs out every window).")):
    """Show the link that opens Maria with her access token."""
    from maria.server.launch import load_token, read_instance
    resolved = paths().ensure()
    value = load_token(resolved, rotate=rotate)
    port = (read_instance(resolved) or {}).get("port", 7777)
    console.print(f"http://127.0.0.1:{port}/?token={value}")


def run() -> None:   # pragma: no cover - console entry point alias
    app()


if __name__ == "__main__":   # pragma: no cover
    app()
