---
purpose: "Maria's relationship with Kira: the read-only rule, how to consult it, and where parity is recorded"
update_when: "Parity changes, or a Kira fault is handled differently"
status: active
---

# Kira

[Kira](https://github.com/arka18720-bit/KIRA) is a local notes assistant by another author. The owner of this
repository has read access and chose it as the reference: Maria does everything Kira does, and more, in original
code with her own interface.

## The rule

**Never write to Kira.** No file edits, commits, branches, pushes, issues, comments or pull requests. In Claude's
cloud sessions, Kira is checked out at `/home/user/KIRA`. Use only reading commands there (`ls`, `cat`, `grep`,
`git log`, `git show`, `git status`). Do not run anything that changes the checkout: no `checkout`, `pull`, `fetch`,
`reset`, `stash`, `clean`, builds or test runs that write files. Before finishing, check that
`git -C /home/user/KIRA status --short` prints nothing.

Do not copy Kira's code or text. Read it to understand the behaviour, then write Maria's own.

## Where things are recorded

- **Feature parity**, module by module, and the deliberate differences: [`docs/KIRA_PARITY.md`](../KIRA_PARITY.md).
- **Kira's recorded faults** (the failed live cases in its retrieval benchmark) and what Maria does about each, with
  the test that holds it: the *Kira's recorded faults* section of the same file.

## Kira's documents worth reading

- `AGENTS.md` and `STATUS.md`: its rules for agents and its current state. Maria's notes in this folder follow the
  same idea (rules, status and categories) in their own words.
- `ARCHITECTURE.md` and `docs/retrieval.md`: the vault guards and retrieval design that Maria re-implements.
- `benchmarks/RESULTS.md` and `benchmarks/RETRIEVAL_PLAN.md`: the live cases L01 to L11 and their outcomes.
