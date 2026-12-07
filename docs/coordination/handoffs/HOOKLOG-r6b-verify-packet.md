# HOOKLOG verification packet: fix round 6 (r6b)

Written by Claude Code (Opus 5.5, coordinator), 2026-12-06. Each worker gets
this packet, its own lens brief, the reviewer rules and the checks file, and
nothing else. This is a targeted verification after fix round 6 (past the G3
cap; Kyle chose fix-then-verify for the two Medium rows of round 6), not a
full round: each lens re-verifies its row and reviews only the fix round 6
delta, in its own lens.

## Candidate

- **Task:** HOOKLOG: import Claude Code hook logs into AgentScope. Gate G3, verification after fix round 6.
- **Repo:** `C:\Users\kbaue\multi-agent-fleet-tracing\.claude\worktrees\claude-hook-log-import-2472a4` (read only), branch `claude/claude-hook-log-import-2472a4`
- **Head:** `ed0bbc1` (frozen; full SHA in the checks file). **Fix round 6 delta:** `0ad64df..ed0bbc1` (`0ad64df` = r6 head `5a230b0` + r6 review files and a plan document only).
- **Review files committed after the head:** this packet and `docs/coordination/handoffs/HOOKLOG-r6b-checks.md` only.
- **Checks file:** `docs/coordination/handoffs/HOOKLOG-r6b-checks.md`. No worker re-runs the full suite.
- **Dependencies:** stdlib only. Real AgentScope tests: `AGENTSCOPE_SRC=C:/Users/kbaue/Claude Code/agentscope` (read only). Server: `C:\Users\kbaue\Claude Code\agentscope\backend\.venv\Scripts\agentscope.exe serve --data-dir <dir in your copy> --port <your port>` with `PYTHONUNBUFFERED=1`; its first stdout line carries `#token=<token>`; pass the token only via `AGENTSCOPE_TOKEN`, never print it. Install nothing.
- **Independence:** `same model, fresh context` if the harness runs a Claude Sonnet model (the builder was Sonnet 5.5); name the model.

## What changed (facts)

- `observability/agentscope_importer/bridge.py`: `request_json` gains a `timeout` keyword (default 5, validated: positive number, not bool, not infinite); new `_upload_timeout(body)` returns `min(600, 30 + len(body) / 65536)` seconds and is passed only at the import upload POST in `_deliver_document`. Readback GETs keep 5 s. `request_json` still retries a transport failure up to `attempts` (default 3) times.
- `observability/agentscope_importer/CONTRACT.md` §9 and `observability/agentscope_importer/README.md`: an "Upload timeout" paragraph (formula; a `server_unavailable` after a slow upload can mean the import completed; delivering the same file again reports `already_imported`).
- Tests: `observability/tests/test_agentscope_bridge.py` (timeout tests with a fake opener) and `observability/tests/test_agentscope_bridge_live.py` (blank-line cases in the gate/parse agreement test; a live `copilot` delivery with a hook-log line after blank lines).
- No other code file changed since `bcaaf9d`.

## Rows to verify

Each owning lens re-probes its row with input it builds (VERIFIED / NOT FIXED / REGRESSED, probe and real output).

- `HOOKLOG-CON-6-1` (CON): live delivery of a session the converter accepts (5,000 to 10,000 spans) timed out after 5 s and reported `server_unavailable` "AgentScope transport failed" although AgentScope had imported it. Fix `065ad55`, `ed0bbc1`. Build synthetic sessions of about 5,000 and 10,000 spans (and one small one), deliver each `--live --producer claude-code` to your own server, and read back what AgentScope holds; check the docs' new claims against what you see.
- `HOOKLOG-TST-6-1` (TST): the live gate's blank-line skip in `_carries_hook_log_source` was not pinned (mutant `continue` to `break` survived). Fix `427f8f0` (tests). Try that mutant and the same one in `_parse_source_snapshot`.

## What each lens does

- [CON] Verify CON-6-1 as above. Then: every claim in the new CONTRACT §9 and README paragraphs that the code at the head contradicts.
- [TST] Verify TST-6-1. Then mutate the fix round 6 code one change at a time (the timeout validation, the formula's floor, slope and cap, where the scaled timeout is passed, the default) and run only `tests.test_agentscope_bridge`, `tests.test_agentscope_bridge_live` and `tests.test_claude_hook_log_delivery`; list survivors and say which are equivalent.
- [SEC] Review the fix round 6 delta in the SEC lens only: can the new `timeout` keyword or the scaled upload be used to hang, exhaust or bypass anything (a huge body, a slow or malicious loopback server, the retry loop), and does any new error text echo input? Probe with a loopback stub you start yourself.

## Settled (do not re-report)

Everything in `docs/coordination/handoffs/HOOKLOG-r6-review-packet.md` "Settled rows", plus all rows raised in round 6 other than CON-6-1 and TST-6-1: they are follow-ups F-3 (test gaps), F-4 (hardening, including checking the predicted import id after an upload transport failure instead of reporting `server_unavailable`) and F-5 (docs), or declined.

## Write to

Only one new file per lens, uncommitted: `reviews/claude-hook-log/r6b/HOOKLOG-r6b-<LENS>.md`, lens report template.

## Hard limits

- No edits to any other file. No staging, commits, branches, stashes, checkouts, pushes or PRs.
- Work in a copy made with `git archive ed0bbc1` under `%TEMP%\HOOKLOG-r6b-<LENS>`; delete it and stop any server you started before you finish.
- Synthetic data only, built at runtime. Never open anything under `C:\Users\kbaue\job-search`, `C:\Users\kbaue\.claude\tool-logs` or `C:\Users\kbaue\.claude\projects`, or any real hook log.
- No network beyond 127.0.0.1.
- Blindness: no reading of anything under `reviews/claude-hook-log/` other than `SPEC.md`, of builder done notes, or of the notes folder.
