# Notes for AI coding agents

Start with [`CLAUDE.md`](CLAUDE.md). Whatever tool you are, it holds the hard rules, the commands and the change log
for this repository. The detailed notes, by category, are in [`docs/agents/`](docs/agents/README.md).

The rules that matter most:

- **Kira is for reference only.** [Kira](https://github.com/arka18720-bit/KIRA) is someone else's repository. Read
  it. Never write to it: no edits, commits, branches, pushes, issues, comments or pull requests, and nothing run in
  its folder that changes it.
- **Maria is the only place to write.** Every change goes to this repository, on the branch you were given.
- **Nothing is copied from Kira.** Re-implement an idea in Maria's own code. Never copy Kira's code, text, tests,
  prompts, comments or documents, or paraphrase them closely.
- **Every feature is verified independently before it is added**, whether or not the idea came from Kira:
  - tests written for Maria, seen to fail without the change where practical;
  - the full test suite and lint passing;
  - a browser check for interface changes;
  - an honest note of what was and was not verified.

  "Kira does it" or "Kira's tests pass" proves nothing about Maria.
- No personal data in the repository. Tests use the name *Ada* and the city *Lisbon*.
- Never weaken a safety guard to make a test pass, and say plainly what you verified and how.

These rules bind agents working on this repository. They do not limit Maria the app, which may work in any folder
her user grants her.
