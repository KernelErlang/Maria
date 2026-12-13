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

Do not copy Kira's code, text, tests, prompts, comments or documents, or paraphrase them closely. Read it to
understand the behaviour, then write Maria's own, and verify it independently before it is added: Maria's own tests,
the full suite, a browser check for the interface, and an honest changelog entry ([RULES.md](RULES.md), rules 3a and
3b). Maria is the only repository that agents here write to.

## The plan: each improves the other

The owner described this plan on 2026-12-11. Kira was built by its author with another AI coding assistant. Maria
was built here, with Kira as the reference. The plan has three stages:

1. **Done:** Maria built from Kira's ideas, in original code.
2. **Next, outside this repository:** Kira's author uses Maria to improve Kira, on their own machine, in a folder
   they grant her (read and write). That is their work on their project; agents here take no part in it, and the rule
   above still holds for us.
3. **Then:** the updated Kira serves as the reference for optimising and updating Maria.

For stage 3:
- **Ask for a fresh copy.** Ask the owner to make the updated Kira available (a fresh checkout or a new session).
  Do not `fetch` or `pull` inside `/home/user/KIRA` yourself.
- **Find what changed.** Start from Kira's history since the commit Maria last consulted (`git log`, `git show`), and
  read its `STATUS.md` and benchmark results first.
- **Re-implement, as always.** Write Maria's own code from Kira's ideas; never copy its code or text, even where Kira
  learned it from Maria.
- **Record what you used.** Note each change taken from Kira in [`docs/KIRA_PARITY.md`](../KIRA_PARITY.md), with the
  Kira commit you read, so the next round knows where this one stopped.
- **Prove the gain.** Keep Maria's tests and guards, and show the improvement with evidence (a test, a benchmark, a
  measured time), not just by resemblance to Kira.

## Where things are recorded

- **Feature parity**, module by module, and the deliberate differences: [`docs/KIRA_PARITY.md`](../KIRA_PARITY.md).
- **Kira's recorded faults** (the failed live cases in its retrieval benchmark) and what Maria does about each, with
  the test that holds it: the *Kira's recorded faults* section of the same file.

## Kira's documents worth reading

- `AGENTS.md` and `STATUS.md`: its rules for agents and its current state. Maria's notes in this folder follow the
  same idea (rules, status and categories) in their own words.
- `ARCHITECTURE.md` and `docs/retrieval.md`: the vault guards and retrieval design that Maria re-implements.
- `benchmarks/RESULTS.md` and `benchmarks/RETRIEVAL_PLAN.md`: the live cases L01 to L11 and their outcomes.
