---
purpose: "The index of the notes for AI coding agents, and which note owns which fact"
update_when: "A note is added, removed or changes its scope"
status: active
---

# Notes for AI coding agents

These notes are for agents (and people) changing Maria's code. Users want the [README](../../README.md) and the
guides in [`docs/`](..). The entry point is [`CLAUDE.md`](../../CLAUDE.md) at the root. Other assistants find the
same hard rules in [`AGENTS.md`](../../AGENTS.md) (Codex, Cursor, Copilot's agent and most others),
[`GEMINI.md`](../../GEMINI.md) and [`.github/copilot-instructions.md`](../../.github/copilot-instructions.md). When a
hard rule changes, change it in all four.

## Reading order

1. [RULES.md](RULES.md): what you may and may not do. Read it before anything else.
2. [STATUS.md](STATUS.md): the state of the project, how each part was verified, and what is open or blocked.
3. [CODEMAP.md](CODEMAP.md): where everything lives, and how a turn flows through the code.
4. Then, as the task needs: [WORKFLOW.md](WORKFLOW.md), [TESTING.md](TESTING.md), [INVARIANTS.md](INVARIANTS.md),
   [DECISIONS.md](DECISIONS.md), [KIRA.md](KIRA.md), [CHANGELOG.md](CHANGELOG.md).

## One owner per fact

Write each fact in one place, and link to it from elsewhere.

| Category | Note | Holds |
|---|---|---|
| Rules | [RULES.md](RULES.md) | Permissions, ownership, privacy and honesty rules for agents |
| State | [STATUS.md](STATUS.md) | What works, how it was verified, known limits, blockers, next steps, proposed ideas |
| History | [CHANGELOG.md](CHANGELOG.md) | Every change set, newest first, with the reason for it |
| Map | [CODEMAP.md](CODEMAP.md) | Modules, entry points, the request flow, the API and events |
| How to work | [WORKFLOW.md](WORKFLOW.md) | Set-up, the order to make a change in, commits, screenshots |
| Evidence | [TESTING.md](TESTING.md) | The test suites, fixtures, browser checks, and what cannot be tested here |
| Safety | [INVARIANTS.md](INVARIANTS.md) | Guarantees that must never regress, and the tests that hold them |
| Reasons | [DECISIONS.md](DECISIONS.md) | Why the design is the way it is, so that it is not undone by accident |
| Reference | [KIRA.md](KIRA.md) | The relationship with Kira, the read-only rule, and Kira's faults that Maria handles |
| User docs | [README](../../README.md), [`docs/*.md`](..) | Instructions and behaviour as users see them |

Notes carry front matter: `purpose`, `update_when` and `status` (`active`, or `archived` for reference only). An
archived note never overrides an active one.
