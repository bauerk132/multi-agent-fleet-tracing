# HOOKLOG r6 APP report

- **Reviewer:** APP lens worker, round 6
- **Harness and model:** Claude Code subagent, Claude Sonnet 5.5 (claude-sonnet-5-5)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (this report is the only file written)
- **Independence:** `same model, fresh context`

Setup: `git archive 5a230b0` extracted to `%TEMP%\HOOKLOG-r6-APP`. HEAD is `788c132`; `git diff --name-only 5a230b0..HEAD` lists only the two r6 packet and checks files. Modules load from the copy:

```
PYTHONPATH=<copy>\observability
...\Temp\HOOKLOG-r6-APP\observability\claude_hook_log\convert.py
...\Temp\HOOKLOG-r6-APP\observability\agentscope_importer\bridge.py
```

Own server: `agentscope.exe serve --data-dir <copy>\srvdata --port 18864` (first line `AgentScope: http://127.0.0.1:18864/#token=<redacted>`); token passed only through `AGENTSCOPE_TOKEN`. Loopback only. No build artifacts shadow the API (no frontend served by the probes; the API was called directly).

## Verification of table rows

None owned by APP this round. (No fix-round-5 row is an APP row; the r5 delta is docs and tests only, so the end-to-end run below doubles as a regression check of the unchanged code.)

## Scenario walked

1. **Convert both fixtures.** `convert synthetic.jsonl synthetic_day2.jsonl --out both.json`: rc 0, `lines_read 70, lines_used 62, spans_written 48, parent_inferred 4, parent_ambiguous 2, parent_unmatched 1, trailing_stops 3`. Each alone: day1 = 45 spans, day2 = 7 spans (rc 0). `both.json` equals `claude_hook_log_expected_both.json` (sorted-key JSON diff empty, "both==expected").
2. **Stress fixture.** `convert claude_hook_log_stress.jsonl --out stress.json`: rc 0, 545 lines, 333 spans, `parent_inferred 25, parent_ambiguous 43, parent_unmatched 30`; equals `claude_hook_log_expected_stress.json`. Time: 0.21 s, 0.21 s, 0.24 s wall (three runs, whole process including Python start; file is 143,093 bytes). The first run measured 0.50 s (cold).
3. **Live delivery.** `deliver both.json --live --producer claude-code --data-dir <copy>\dd1 --server http://127.0.0.1:18864`: rc 0, top-level `outcome: partial, verified: true, failures: [], unattempted: []`; two deliveries (42 and 6 spans, one AgentScope run per session), each `outcome partial, quality partial, verified true, already_imported false`.
4. **Read back** `/api/v1/runs/<id>` and `/api/v1/runs/<id>/spans?limit=200&offset=0` for each run (session 1 / session 2):
   - Run: `status error` (5 spans carry `error.type`), `graph_mode tree` ("no topology in source and no node executions; 42 spans shown as a tree" / "6 spans").
   - Spans: 42 + 6 = 48, equal to `spans_written`. Kinds: `run` 21 + 2 (name `agent.run`), `tool` 21 + 4 (name `tool.exec`). Zero orphans (every `parent_id` resolves).
   - Nesting: depth histogram session 1 `{0: 11, 1: 23, 2: 5, 3: 3}`; session 2 `{0: 2, 1: 4}`. Roots are the turn spans.
   - Parent edges and labels, compared span by span with `both.json` through `native_id`: 48 of 48 match, 0 mismatches in parent or in `observation.completeness`.
   - Labelled inferred edge: the 4 `parent-inferred` subagents hang under a `tool.exec` span whose `gen_ai.tool.name` is `Agent` (roles `subagent:Explore` x2, `subagent:general-purpose`, `subagent`). The `parent-ambiguous` (x2, one `end-missing+parent-ambiguous`) and `parent-unmatched` (x1) subagents hang under their turn span `agent.run`.
   - No payloads: `input_payload`/`output_payload` null on all 48; `tokens_*`, `cost_micro_usd`, `finish_reason`, `model` null on all 48. String counts over the readback JSON for `prompt`, `/home`, `C:\`, `transcript`, `last_message`, `response_chars`, `cwd`, `Users`: all 0. Attribute keys seen: `agent.name, agent.role, error.type, fleet.span, fleet.trace, gen_ai.tool.call.id, gen_ai.tool.name, observation.completeness, observation.source, session.id, turn.id`.
5. **Stress delivery.** `deliver stress.json --live --producer claude-code`: rc 0, `partial / verified true`, 3 runs (104, 113, 116 spans) = 333. Readback: 333 of 333 match the converted file for parent and label, 0 payloads; 25 `parent-inferred` labels (7 of them combined with another label), all under `Agent` tool spans. No run passes 200 spans, so the second readback page was not exercised here.
6. **Re-delivery.** Same file, same data dir: `already_imported true` and `outcome already_imported` on both deliveries, fleet receipt `already_imported true`, top-level `outcome partial`, `verified true`, rc 0. Same file, fresh data dir against the same server: both deliveries `already_imported true`, fleet receipt `already_imported false` (idempotency is per delivery, as the packet records). Server run count stayed 2 across both, then 7 after the stress runs and the settled `--synthetic-only` probe below.
7. **Refusals.** `--live --producer copilot` on `both.json`, on a copy with `\xff` appended and on a copy with `\xff` inside a string: all three rc 1 with the identical line `{"error": "hook-log spans are accepted only with producer claude-code", "outcome": "rejected"}`. Server run count unchanged (2 before, 2 after); no data-dir file changed except finding 1. With `--producer claude-code`, the two invalid-byte files are rejected rc 1 (`live Claude Code input must be a converter's JSON span array...`), ledger counts all 0 (`imports 0, spans 0, runs 0`). Also: `--live` without `--producer` and `--producer otel` are refused; `--server http://localhost:18864` is refused ("literal loopback IP").

Keyboard-only path: not applicable, no UI in this change (the product is two CLIs plus the AgentScope API).

## Findings

### 1. A refused delivery still creates an empty ledger database file

- **Severity:** Info. **Blocking:** no
- **Where:** `observability/agentscope_importer/cli.py:110` (`open_ledger` before the gate), at `5a230b0`
- **Failing scenario:** `deliver both.json --live --producer copilot --data-dir <new dir>` → refused with the right error, but `<new dir>/agentscope-ledger.sqlite3` (57,344 bytes) now exists. The docs say the refusal comes "before any ledger write or upload" (CONTRACT §9) and "before any import or upload" (importer README).
- **Probe:** file listing of the data dirs before and after the three copilot refusals, then a read-only sqlite count.
- **Output:**

  ```
  1a2
  > 57344 ../dd3/agentscope-ledger.sqlite3
  imports 0 / spans 0 / span_imports 0 / events 0 / event_imports 0 / runs 0
  ```

  Zero rows in every table; nothing uploaded (server runs 2 → 2). The words "ledger write" are true for rows, not for the schema file.
- **Fix suggestion:** none needed; optionally say "no ledger row" in the docs.

### 2. The producer gate is live-only: `--synthetic-only` accepts hook-log spans under `--producer copilot`

- **Severity:** Info. **Blocking:** no
- **Where:** `observability/agentscope_importer/bridge.py` live gate; docs CONTRACT §9 ("In live delivery no other producer is accepted") at `5a230b0`
- **Failing scenario:** `deliver both.json --synthetic-only --producer copilot --data-dir <dir> --server http://127.0.0.1:18864` → rc 0, two runs uploaded, fleet receipt `provenance.producer: copilot`, `mode: synthetic`, 48 spans. The docs scope the refusal to live delivery, so this matches them; it is only a way to label hook-log spans with another producer. It also adds runs to the server (run count 2 → 4 in this probe).
- **Probe:** the command above; JSON output shows `"producer": "copilot"`, `"mode": "synthetic"`, `"verified": true`.
- **Fix suggestion:** none, or one sentence in the README that the producer rule applies to `--live` only.

## Not checked

- The AgentScope web UI (browser render of the run tree): the packet asks for `/api/v1/runs/<id>` and `/spans` readback, which I did; the UI was not opened.
- A run with more than 200 spans (second `offset` page of the span readback): the stress fixture's largest session is 116 spans, and `too_many_spans` is 10,000. I did not build one.
- Keyboard-only paths: no interactive UI in this change.
- Re-importing a grown session (the second-run and ledger notes of CONTRACT §9): owned by ZOO row `ZOO-5-3`.
- Windows-only vs other OS behaviour; run on Windows 11 only.

## Verdict

`CLEAN`
