# HOOKLOG review packet: G3, round 3

Written by Claude Code (Opus 5.5, coordinator), 2026-12-04, for Antigravity.
The lead reads all of this; each lens worker gets this packet, its own lens
brief, the reviewer rules and the checks file, and nothing else.

## How to run this round (Antigravity lead)

- Use your teamwork skill. Start **one fresh worker per lens** (six: CON, SEC, HON, APP, TST, ZOO); each may start as many subagents as it wants. Do not reuse round 2 workers.
- **Blindness:** no worker reads another lens's report, any earlier round's reports (including `reviews/claude-hook-log/r2/`), or a builder done note before its own report is written.
- The lead does not review, pass findings between workers, or change severities. It writes the round summary.
- Standing rules: `C:\Users\kbaue\.claude\skills\scoped-lens-review\reviewer-rules.md`. Lens briefs: `C:\Users\kbaue\.claude\skills\scoped-lens-review\lenses.md`. Formats: `C:\Users\kbaue\.claude\skills\scoped-lens-review\templates.md` ("Lens report", "Round summary for the human lead").
- G3 rule: every lens re-verifies its rows and sweeps its whole scope again.

## Candidate

- **Task:** HOOKLOG: import Claude Code hook logs into AgentScope. Complexity High, gate G3, round 3 (after fix round 2).
- **Repo:** `C:\Users\kbaue\multi-agent-fleet-tracing\.claude\worktrees\claude-hook-log-import-2472a4` (read only), branch `claude/claude-hook-log-import-2472a4`
- **Whole change:** base `443c96f6e7f1592766749356c35c0346bbe61417` → head `20eadf898b9a98e1a8be8304f7ae0fa51c19dd11` (frozen)
- **Fix round 2 delta:** `c722cf1..20eadf8` (`c722cf1` = r2 head `6aa5b44` + review files only)
- **Review files committed after the head:** `docs/coordination/handoffs/HOOKLOG-r3-review-packet.md` and `docs/coordination/handoffs/HOOKLOG-r3-checks.md` only.
- **Builder:** Claude Code subagents (Sonnet 5.5, Haiku 5.5) and the coordinator (Opus 5.5)
- **Checks file:** `docs/coordination/handoffs/HOOKLOG-r3-checks.md`, PASS (746 ran, OK, skipped=1). No worker re-runs the full suite.
- **Dependencies:** stdlib only. Real AgentScope tests: `AGENTSCOPE_SRC=C:/Users/kbaue/Claude Code/agentscope` (read only). Server: `C:\Users\kbaue\Claude Code\agentscope\backend\.venv\Scripts\agentscope.exe serve --data-dir <dir in your copy> --port <your own port>` with `PYTHONUNBUFFERED=1`; its first stdout line carries `#token=<token>`; pass the token only via `AGENTSCOPE_TOKEN`, never print it. Install nothing.
- **Independence:** `other vendor`. Each report names the model the harness actually used.

## What changed (facts)

- `observability/claude_hook_log/`: JSONL hook log → flat fleet span array, one trace per session; `agent.run` for turns and subagents, `tool.exec` for tools; subagent parents labelled `parent-inferred` / `parent-ambiguous` / `parent-unmatched`, with a self-call exclusion and a cycle guard.
- Fix round 2: a bad `duration_ms` (negative, non-numeric, non-finite, > 1e10 ms) is ignored as if absent and counted in `durations_ignored` (owner's decision); a lone surrogate in a read field makes the line unreadable; new counters `lines_read`, `lines_used`, `lines_other_sessions`, `durations_ignored`, `tool_use_id_unsafe`, `tool_name_missing` with the identity `lines_read == lines_unreadable + events_ignored + duplicate_lines + conflicting_duplicates + lines_other_sessions + lines_used`; tool grouping and parent matching made near-linear (bisect), output byte-identical; dead code removed; docs aligned; tests added.
- `observability/agentscope_importer/bridge.py` (unchanged since r2): live gate accepts `observation.source=hook-log` only under producer `claude-code`.

## Rows to verify

Each owning lens re-probes its rows with an input it builds (VERIFIED / NOT FIXED / REGRESSED, probe and real output).

- `HOOKLOG-CON-2-1` (CON): Post with `duration_ms` -1, "10", true, 1e10+1 or 1e308 used to become an unreadable line. Now: span kept as if no duration (`start-missing` without a Pre; Pre start with a Pre), `durations_ignored` counts it. Fix `e2f3ce3`.
- `HOOKLOG-CON-2-2` (CON): `agentscope_importer/README.md` said delivery requires `--synthetic-only`. Fix `0470a85` (docs).
- `HOOKLOG-CON-2-7` (CON): SPEC §5.1 timing and §3 trailing-stop wording differed from the code. Fix `5008585` (docs).
- `HOOKLOG-SEC-2-3` (SEC): a JSON-escaped lone surrogate (U+D800..U+DFFF) in `tool_use_id`, `prompt_id` or `agent_id` crashed `span_id_for` and made a multi-session run `internal_error`. Fix `ee653b0`.
- `HOOKLOG-SEC-1-4` (SEC): 16,000 crafted lines with distinct agents and Agent calls took up to 38 s. Fix `9edd647`.
- `HOOKLOG-HON-2-8` (HON): a missing or null `tool_name` was counted as `tool_name_unsafe`. Fix `6818bbb` (with the F-1 counters; HON also verifies the line identity).
- `HOOKLOG-TST-2-4`, `TST-2-5`, `TST-2-6`, `TST-2-9` (TST): tests that did not kill, in order: removal of `or caller in seen` in the cycle guard (lasso X→Y↔Z); removal of `_Parser.error` (argument echo); removal of `.lower()` on `--session`; a Copilot live-gate guard test that swallowed `BridgeError`. Fix `4a8e537`.
- `HOOKLOG-TST-2-10` (TST): missing boundary tests for empty / unsafe / 256-char `tool_use_id`, typed trailing SubagentStop, `tool_name` and `agent_type` length caps, `safe_text` secret-prefix rejection. Fix `20eadf8`.
- `HOOKLOG-ZOO-2-11` (ZOO): dead `_vocab.ERROR_TYPES` and unused `role_src`. Fix `945ea36`.
- `HOOKLOG-ZOO-2-12` (ZOO): no drift test between the converter's copied sanitizer regexes / `safe_text` and the bridge's. Fix `20eadf8`.

## Acceptance bullets

- [CON] Matching end to end through `convert`: one-to-one; two parallel same-type calls + two Starts; one call + two Starts; no call; a Start whose only candidate was made by itself, its child, its grandchild; a lasso cycle. Only a one-to-one, causally possible match is `parent-inferred`. Then: every claim in SPEC §2-§6, CONTRACT §9 and the three READMEs that the code at `20eadf8` contradicts (list each claim checked).
- [SEC] Runtime markers in every never-carried field (input values incl. a fake path, error text, `agent_transcript_path`, `last_message_chars`, `response_chars`, prompt, cwd) and in tool names and ids, including lone surrogates; trigger every refusal and `internal_error`; grep outputs, stdout, stderr. Adversarial input as in r2 plus surrogates in every string field. Bridge gate one-change refusals (producer `copilot`, foreign key, foreign span name, mixed or missing source) before any ledger write or upload.
- [HON] Every number the CLI prints is true: build a mixed file that hits every counter; check the line identity exactly, with and without `--session`; check field-level counters against the input; exit codes against the README table; deliver output against what AgentScope holds.
- [APP] Real app end to end: convert both synthetic fixtures, own AgentScope server, `deliver --live --producer claude-code`, read back `/api/v1/runs/<id>` and `/spans`: nesting, labels, no payloads; re-delivery `already_imported` per delivery; `--producer copilot` refused. Also convert `observability/tests/fixtures/claude_hook_log_stress.jsonl` and time it.
- [TST] Mutate each guard one at a time in your copy (self-call exclusion, cycle guard incl. `caller in seen`, duration ignore rule, surrogate check, counter increments, bisect window bounds, copilot refusal, `internal_error`, no-echo parser); run only the hook-log test modules; list survivors and say which are equivalent.
- [ZOO] Does the change deliver one AgentScope run per session with turn, tool and subagent spans and a labelled inferred parent edge, without carrying inputs? Biggest remaining risk, and whether the docs state it.

## Settled rows (do not re-report)

- Ambiguous matches are never resolved by picking one (R-01). Full MCP tool names are carried (owner's decision).
- A bad `duration_ms` is treated as missing, not as an unreadable line (owner's decision, 2026-12-04).
- Re-importing a grown session makes a second AgentScope run (known gap, CONTRACT §9). A clean re-delivery can report top-level `outcome: partial`; idempotency is per delivery.
- Declined (Low): tests for naive or pre-1970 timestamps, `is_interrupt=1`, and the epoch `start_ns` clamp.
- Info: year-9999 timestamps give nanos above int64; the real importer accepts them.
- Verified in r2 and not changed since: `HOOKLOG-SEC-1-1`, `SEC-1-2`, `CON-1-3`, `CON-1-5`, `SEC-1-6`. Report only if the fix round 2 delta regressed one.

## Reading list

- Your lens brief, the reviewer rules, the checks file
- `reviews/claude-hook-log/SPEC.md`, `reviews/ENGINEERING_STANDARDS.md`
- `observability/claude_hook_log/`, `observability/agentscope_importer/bridge.py` (live gate), `observability/agentscope_importer/CONTRACT.md` §9, `observability/README.md`, `observability/agentscope_importer/README.md`

## Write to

Only these new files, in the worktree, uncommitted:

- `reviews/claude-hook-log/r3/HOOKLOG-r3-<LENS>.md`, one per lens, lens report template
- `reviews/claude-hook-log/r3/HOOKLOG-r3-summary.md`, round summary template plus a verdict table (lens, model, verdict, blocking, Medium / Low / Info, rows verified)

## Hard limits

- No edits to any other file. No staging, commits, branches, stashes, checkouts, pushes or PRs.
- Work in copies made with `git archive 20eadf8` under `%TEMP%\HOOKLOG-r3-<LENS>`; delete them when done.
- Synthetic data only, built at runtime. Never open anything under `C:\Users\kbaue\job-search` or `C:\Users\kbaue\.claude\tool-logs`, or any real hook log.
- No network beyond 127.0.0.1.

## Withheld on purpose

The builder's done notes and claims, earlier reports, and the coordinator's view of the verdict.
