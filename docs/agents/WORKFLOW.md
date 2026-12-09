---
purpose: "How to set up, make a change, check it and record it"
update_when: "The tools, commands or conventions for working on Maria change"
status: active
---

# Workflow

## Set-up

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev,pdf]" pyflakes
```

In Claude's cloud sessions, Chromium and Playwright are already installed for Node (`require('playwright')`); do not
install them again.

## Making a change

1. **Read** [STATUS.md](STATUS.md) and the code you will touch ([CODEMAP.md](CODEMAP.md) says where). Trace the real
   path a request takes before you change it.
2. **Change** the smallest set of files that does the job. Keep the guarantees in [INVARIANTS.md](INVARIANTS.md).
3. **Test.** Add or update a test for the behaviour, then run the whole suite, the linter and `node --check`
   (commands in [`CLAUDE.md`](../../CLAUDE.md)). For interface changes, look at the result in a browser (below).
4. **Document.** Update the README or the guide that owns the behaviour, then [CHANGELOG.md](CHANGELOG.md), the log in
   `CLAUDE.md`, and [STATUS.md](STATUS.md) if the state changed.
5. **Commit** in small, coherent commits that each pass the tests: an imperative subject (Maria's commits have a
   little of her voice: "Give Maria her face…"), then a body that says what changed and why. Use the trailers your
   environment requires. Never put personal data or model identifiers in a commit.
6. **Report** which files changed, which checks ran and which did not, and anything uncertain.

## Looking at the interface

```bash
.venv/bin/python dev/stage.py /tmp/maria-stage 7790 2026-12-09T21:30:00   # the last argument fixes her greeting's hour
```

It serves Maria with scripted models: try *calc*, *inscribe*, *write a note*, *edit the garden*, *passages*, *slow*,
or the Divide mode with a many-part task. Drive it with a short Playwright script. Take screenshots that people will
see at `deviceScaleFactor: 2`, and save README images as JPEG (quality about 86) in `docs/screenshots/`. Move the
mouse away (and prefer clicks to keyboard focus) so no tooltip or focus ring is caught. Close the server afterwards.

To check start-up and stopping for real, use a throwaway home:

```bash
MARIA_HOME=/tmp/maria-try .venv/bin/maria serve --no-browser --port 7801
MARIA_HOME=/tmp/maria-try .venv/bin/maria stop
```

## Checking the installers

Never run an installer against the real home folder. Give it a sandbox:

```bash
env -u XDG_DATA_HOME -u XDG_CONFIG_HOME HOME=/tmp/fakehome SHELL=/bin/bash sh install.sh
env -u XDG_DATA_HOME -u XDG_CONFIG_HOME HOME=/tmp/fakehome sh install.sh --uninstall
```

`install.sh` must stay POSIX `sh` (it runs under `dash`). `install.ps1` must stay ASCII with CRLF endings and work in
Windows PowerShell 5.1: no `??`, no ternary, no `&&` between commands.

## Writing for people

Her interface speaks in her manner: vessels (models), covenants (MCP servers), rituals (schedules), the veil
(privacy), the Archive (notes), the Journal (memories), incantations (saved prompts). Explanations stay plain and
exact beside the flavour. Keep user-facing text short, concrete and honest about limits.
