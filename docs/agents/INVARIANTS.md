---
purpose: "Guarantees that must never regress, and the tests that hold them"
update_when: "A guarantee is added, or the test that holds one moves"
status: active
---

# Invariants

If a change breaks one of these, the change is wrong. Fix the code, not the test.

| Guarantee | Held by |
|---|---|
| The server listens on loopback unless phone access is on (the Workshop switch or `--lan`), and every API call needs the token | `test_requires_token_and_known_host` |
| Phone access listens only on home-network addresses (never `0.0.0.0`), serves the guarded app (token, host and CSRF checks), closes at once when switched off, and a new link shuts out the old one | `test_phone.py` (seen failing when the listener is given the unguarded app) |
| Requests naming an unknown `Host` are refused (DNS rebinding) | `test_requires_token_and_known_host` |
| State-changing calls need `X-Maria: 1` and a same-origin `Origin` | `test_cookie_login_and_csrf_header` |
| A bare `maria` never rotates the token | `test_bare_maria_serves_without_rotating_the_token` |
| `/api/rest` stops only a server started by `maria`, and needs the token | `test_let_her_rest_stops_only_a_server_started_by_maria` |
| A veiled conversation never reaches a cloud model, in answers or in divided parts | `test_veil_and_consent`, `test_a_failing_strong_vessel_hands_its_subtask_down_and_a_veil_keeps_it_home` |
| A cloud provider reads a conversation only with consent (per provider) | `test_veil_and_consent` |
| Secrets are redacted from what cloud models receive | `test_secrets_are_redacted_for_cloud` |
| A divided part sees only the request, its instructions and its dependencies' results | `test_subtasks_see_only_their_own_work_and_dependencies`, `test_a_divided_turn_sends_only_the_hard_part_to_the_strong_vessel` |
| She reaches only granted folders; a read-only folder is never written, by the model, the Archive or the API; write tools are not offered when no folder is writable; a grant may not overlap another or reach her own folders | `test_folders.py` (all twelve) |
| Every write to the user's notes is a previewed diff that waits for approval, is checked for staleness and backed up outside the folder | `test_note_writes_need_approval`, `test_vault.py` edit and backup tests |
| Note paths stay inside the folder: no traversal, absolute paths, hidden or sensitive files, links or device names | `test_vault.py` path-guard tests |
| A quotation is shown only if it is verified against the note (a near miss is corrected only when no number or negation differs) | `test_vault.py` grounding tests |
| Unapproved drafts are never presented as settled | `test_conflicting_drafts_are_never_presented_as_settled` |
| Memory refuses anything that looks like a credential | `test_remember_dedupes_reinforces_and_refuses_secrets` |
| Note embeddings stay local unless notes may be shared with cloud models | `test_note_embeddings_stay_local_unless_notes_may_go_to_the_cloud`, `test_index_rebuild_explains_why_a_cloud_embedder_was_not_used` |
| Her folders are private (0700/0600; on Windows, a protected access list) and exposure is reported | `test_privacy.py` |
| The installers remove only what they made, and never her memories or settings | `test_installers.py` |
| Model output is escaped before it reaches the page or the terminal | By design: `markdown.js` escapes all input, and `safety.py` cleans terminal text. No automated test yet |
