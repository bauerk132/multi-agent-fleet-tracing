# HOOKLOG r5 ZOO report

- **Reviewer:** zoo (Antigravity swarm)
- **Harness and model:** Antigravity (Gemini 4 Neon (High) / gemini-4-neon-high)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Verification of table rows

None assigned to ZOO in r5 (`HOOKLOG-TST-4-1..3` belong to TST; `HOOKLOG-HON-3-5`, `HOOKLOG-HON-4-1` belong to HON). All probes below ran in an isolated `git archive` copy of frozen head `98b4d238e79d204f91c23ba6cebd5a6eab5443a1` (`98b4d23`) at `%TEMP%\HOOKLOG-r5-ZOO` (`git diff --name-only 98b4d23..HEAD` listed only the two r5 review files). Loaded module paths proved inside `%TEMP%\HOOKLOG-r5-ZOO`:

```
claude_hook_log.convert: ...\Temp\HOOKLOG-r5-ZOO\observability\claude_hook_log\convert.py
claude_hook_log.cli: ...\Temp\HOOKLOG-r5-ZOO\observability\claude_hook_log\cli.py
agentscope_importer.bridge: ...\Temp\HOOKLOG-r5-ZOO\observability\agentscope_importer\bridge.py
```

### ZOO acceptance bullet & required probes

| Check | Result | Probe and real output |
|---|---|---|
| E2E 1 run/session, turns/tools/subagents, `parent-inferred`, no inputs | PASS | Synthetic 2-session JSONL with runtime canaries in `input`, `error`, `agent_transcript_path` → `convert` (`spans_written=14, inputs_not_carried=7`) → `deliver --live --producer claude-code` to local AgentScope `:18766` → `/api/v1/runs` returned 2 runs (`run_737a756596866cb7` 2 spans; `run_9f07f3e1300d5766` 12 spans): `agent.run role=main comp=derived parent=ROOT`, `tool.exec tool=Bash/Agent/mcp__hivemind__memory_write parent=agent.run:main`, `agent.run role=subagent:Explore comp=parent-inferred parent=tool.exec:Agent`, `tool.exec tool=Glob parent=agent.run:subagent:Explore`; `Canary check on AgentScope API + Fleet ledger: 0 leaks`. Fixtures `synthetic` + `day2` convert byte-matched `claude_hook_log_expected_both.json`. |
| Duplicate mechanisms | PASS | Grepped `observability/` (non-test `.py`) for every added mechanism (`safe_text`, `UUID_RE`, surrogate check, `_write_atomic`, `_Parser`, `serialize`, `_ts_ns`, `_first_index`, `_decode_jsonl_snapshot`, `_carries_hook_log_source`, caps). Only cross-package copies exist (settled/declined per SPEC §2). `_first_index` preserves exact float subtraction order; `_carries_hook_log_source` operates on raw pre-normalization bytes (distinct from `_carries_synthetic_marker`). |
| Dead/redundant code | PASS (1 Low) | AST symbol audit across `claude_hook_log/` and `bridge.py` diff: all symbols used in prod except `_vocab.py` pin sets (required by SPEC §2/§3, matching `claude_code_plugin/_vocab.py`). `git ls-tree -r --name-only 98b4d23 -- observability/` has 0 scratch paths. Settled `convert.py:494, 666` skipped; 1 minor duplicate lookup found (`convert.py:202-207`, Finding 2). Removing `cli.py:38` broke direct script invocation (`exit=1`). |
| Docs vs CLI | PASS (1 Low, 1 Info) | Probed all 10 refusal codes (`no_spans` exit 1; 9 others exit 2; `internal_error` no leak), bad args (`stderr='error: invalid arguments\n'`, exit 2), `deliver` flag mutual exclusion (`exit=1`), line-bucket identity (`5==5`), `null_prompt_lines`, `role_fallbacks`, `durations_ignored`, `trailing_stops`, `CONTRACT.md §9`, `agentscope_importer/README.md`, `observability/README.md`. All match; minor doc gaps in Findings 1 & 3. |
| Accepted risks / known gaps | CONFIRMED | Live `:18766` + in-memory ledger probes: (1) clean re-delivery → `outcome: partial`, `fleet_already_imported: true`, `deliveries_already_imported: [true, true]`; (2) grown session → AgentScope runs grew `2 -> 3` (same turn, ledger `span_conflict`+`duplicate_span`) and `3 -> 4` (new turn, ledger `duplicate_span`); (3) parallel `Plan` launches → both `parent-ambiguous`, parent=`agent.run:main`; (4) full MCP name `mcp__hivemind__memory_write` carried verbatim; (5) bad `duration_ms` (`-5`, `"nope"`) → `durations_ignored=2, lines_unreadable=0`; (6) year-9999 `max_ns=253402300799000000000 > int64_max` delivered live `exit=0, verified=true`. |

**Biggest remaining risk:** Because hook logs have no session-end signal and AgentScope deduplicates only identical uploads, re-importing a still-open/grown session creates a second AgentScope run for the same session. (Secondary inherent risk: 1-to-1 heuristic parent matching within `[-1s, +10s]` cannot rule out coincidence if a real launch event was lost, mitigated by the `parent-inferred` label.) `CONTRACT.md §9` (L379-381) explicitly documents this risk and `agentscope_importer/README.md` (L104-105) points directly to `CONTRACT.md §9`'s known gaps; `claude_hook_log/README.md` only links `CONTRACT.md §9` in its intro without an inline Usage warning (Finding 1).

## Findings

### 1. `claude_hook_log/README.md` Usage omits an inline closed-sessions-only warning for the biggest operational risk

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/README.md:9-20` at `98b4d23`
- **Failing scenario:** An operator entering via `observability/README.md:102` ("see its README") runs `convert` + `deliver` from `claude_hook_log/README.md` Usage on a live date log, then re-imports after the session grows → AgentScope creates a second run for the same session without any inline warning in that README.
- **Probe:** Read `observability/claude_hook_log/README.md:1-90` and ran grown-session re-import against local AgentScope `:18766`.
- **Output:**

  ```
  === STEP 4: GROWN-SESSION RE-IMPORT (KNOWN GAP PROBE) ===
  {"exit": 0, "outcome": "partial", "fleet_quality": "warnings", "agentscope_total_runs_after_grow": 3}
  ```

- **Fix suggestion:** Add one bullet under `## Usage` in `observability/claude_hook_log/README.md` stating to import only closed sessions because re-importing a grown session creates a second AgentScope run (linking `CONTRACT.md` §9).

### 2. Redundant `input.subagent_type` extraction inside `_parse_line`

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:202-207` at `98b4d23`
- **Failing scenario:** `_parse_line` extracts `inp = obj.get("input")` and `sub_type = inp.get("subagent_type") if isinstance(inp, dict) else None` at L170-171, then repeats the exact same dict lookups at L202-207.
- **Probe:** Replaced L202-207 in the isolated copy with `rec["input_subagent_type"] = sub_type if isinstance(sub_type, str) and sub_type else None` and ran `python -B -m unittest tests.test_claude_hook_log tests.test_claude_hook_log_delivery`.
- **Output:**

  ```
  After simplifying duplicate input.subagent_type lookup (convert.py:202-207): exit=0
    Ran 169 tests in 6.418s
    OK (skipped=1)
  ```

- **Fix suggestion:** Reuse `sub_type` from L171 at L202-207.

### 3. `CONTRACT.md §9` grown-session ledger note says `span_conflict` unconditionally; new-turn-only growth records `duplicate_span`

- **Severity:** Info. **Blocking:** no
- **Where:** `observability/agentscope_importer/CONTRACT.md:379-381` at `98b4d23`
- **Failing scenario:** Re-importing a session that grew only by adding a new turn (`p2`) without altering any prior turn/span → Fleet ledger emits `duplicate_span` (not `span_conflict`), while AgentScope still creates a second run.
- **Probe:** Imported `s1` (`p1`) then `s2` (extra tool in `p1`) vs `s3` (extra tool in new turn `p2`) into in-memory `agentscope_importer.ledger` + live `:18766`.
- **Output:**

  ```
  Grown same turn (p1): quality= warnings warnings= [{'code': 'span_conflict', ...}, {'code': 'duplicate_span', ...}]
  Grown new turn (p2):  quality= warnings warnings= [{'code': 'duplicate_span', ...}, {'code': 'duplicate_span', ...}]
  agentscope_total_runs_after_p3: 4
  ```

- **Fix suggestion:** Clarify L380 to `records span_conflict (or duplicate_span if no existing span changed) and keeps the first write`.

## Not checked

- Real hook logs under `C:\Users\kbaue\.claude\tool-logs` or `C:\Users\kbaue\job-search` (excluded by hard limits; synthetic runtime data and repo synthetic fixtures used instead).
- Full 766-test suite (already recorded as PASS in `HOOKLOG-r5-checks.md`; only targeted unit tests ran for mutation/removal probes).
- Pre-existing M1–M2 prose in `observability/README.md` outside the single line (`L102`) added by this change.

## Verdict

`CLEAN`
