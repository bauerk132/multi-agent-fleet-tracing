# HOOKLOG r2 CON report

- **Reviewer:** con
- **Harness and model:** Antigravity / Gemini 4 Hydrogen (High)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Source-path and scope proof

- `git diff --name-only 6aa5b44..HEAD`: `docs/coordination/handoffs/HOOKLOG-r2-checks.md`, `docs/coordination/handoffs/HOOKLOG-r2-review-packet.md`.
- Extracted `6aa5b44` via `git archive` to `%TEMP%\HOOKLOG-r2-CON`; `PYTHONPATH=%TEMP%\HOOKLOG-r2-CON\observability`.
- Loaded paths: `claude_hook_log` (`%TEMP%\HOOKLOG-r2-CON\observability\claude_hook_log\__init__.py`), `convert.py`, `cli.py`, `agentscope_importer.bridge` (`...\HOOKLOG-r2-CON\observability\agentscope_importer\bridge.py`).
- Scope: `9b44507..6aa5b44` touches 10 files (all in fix-packet scope); `443c96f..6aa5b44` touches 16 files (all in task scope). Base (`443c96f`) vs head (`6aa5b44`) `deliver_snapshot` on Copilot and `otel-export` Claude Code snapshots produced identical output: `{"copilot": {"fleet_quality": "complete", "outcome": "server_unavailable", "verified": false}, "otel_cc": {"fleet_quality": "complete", "outcome": "server_unavailable", "verified": false}}`.
- Targeted tests (`tests.test_claude_hook_log`, `tests.test_claude_hook_log_delivery`, `tests.test_agentscope_bridge_live`): `Ran 177 tests in 3.484s / OK (skipped=3)`.

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-CON-1-3` | VERIFIED | Built `SubagentStart` `agent-X` (`Explore`) at `1.0s` + `Agent` `PreToolUse` made by `agent-X` at `1.2s` (and `0.8s`), no child Start, via `convert_lines`: `CON-1-3 agent-X completeness: end-missing+parent-unmatched`, `parent == turn: True parent != toolu_self: True`, `{'parent_inferred': 0, 'parent_ambiguous': 0, 'parent_unmatched': 1}`; at `0.8s`: `end-missing+parent-unmatched`, `parent_unmatched: 1`. |
| `HOOKLOG-CON-1-5` | VERIFIED (r1 wording split; see Finding 1 on `duration_ms`) | Built typed trailing stop (`Explore`), untyped trailing stop, tool-only subagent, Post-only with `duration_ms=25`, and Post-only with `duration_ms=None`: `typed_tstop: role=subagent status=ok has_start=False has_end=True comp=start-missing`; `post_with_dur: comp=None`; `post_no_dur: comp=start-missing`; `toolonly_agent: role=subagent status=unknown comp=end-missing+start-missing`; `{'trailing_stops': 2, 'role_fallbacks': 0}`. |

## Acceptance probes

**Bullet 1 (`match_subagent_parents` + `withdraw_cyclic_parents` + `convert_lines`):**
```text
direct empty: {} | convert empty: 0 0 0 0
direct one_to_one: {'a1': ('c1', 'parent-inferred')}
direct at_window_cap_10s: {'a1': ('c1', 'parent-inferred')} | over_window_10.001s: {'a1': (None, 'parent-unmatched')}
direct at_jitter_cap_1s: {'a1': ('c1', 'parent-inferred')} | over_jitter_1.001s: {'a1': (None, 'parent-unmatched')}
direct 2x2: {'a1': (None, 'parent-ambiguous'), 'a2': (None, 'parent-ambiguous')}
direct 1x2: {'a1': (None, 'parent-ambiguous'), 'a2': (None, 'parent-ambiguous')}
direct no_call: {'a1': (None, 'parent-unmatched')} | self_call: {'X': (None, 'parent-unmatched')}
direct child_cycle before/after withdraw: {'X': ('cy', 'parent-inferred'), 'Y': ('cx', 'parent-inferred')} -> {'X': (None, 'parent-unmatched'), 'Y': (None, 'parent-unmatched')}
direct grandchild_cycle before/after withdraw: {'X': ('cz', 'parent-inferred'), 'Y': ('cx', 'parent-inferred'), 'Z': ('cy', 'parent-inferred')} -> {'X': (None, 'parent-unmatched'), 'Y': (None, 'parent-unmatched'), 'Z': (None, 'parent-unmatched')}
convert one_call_one_start: inferred=1 ambig=0 unmatched=0 agents={'subagent:Explore': ('end-missing+parent-inferred', False)}
convert two_calls_two_starts: inferred=0 ambig=2 unmatched=0 agents={'subagent:Explore': ('end-missing+parent-ambiguous', True)}
convert one_call_two_starts: inferred=0 ambig=2 unmatched=0 agents={'subagent:Explore': ('end-missing+parent-ambiguous', True)}
convert start_no_call: inferred=0 ambig=0 unmatched=1 agents={'subagent:Explore': ('end-missing+parent-unmatched', True)}
convert only_candidate_by_self: inferred=0 ambig=0 unmatched=1 agents={'subagent:Explore': ('end-missing+parent-unmatched', True)}
convert only_candidate_by_child: inferred=0 ambig=0 unmatched=2 agents={'subagent:Explore': ('end-missing+parent-unmatched', True), 'subagent:Plan': ('end-missing+parent-unmatched', True)}
convert only_candidate_by_grandchild: inferred=0 ambig=0 unmatched=3 agents={'subagent:Explore': ('end-missing+parent-unmatched', True), 'subagent:Bash': ('end-missing+parent-unmatched', True), 'subagent:Plan': ('end-missing+parent-unmatched', True)}
```
Note: `match_subagent_parents` alone excludes self-calls; multi-hop cycles (child, grandchild) are withdrawn by `withdraw_cyclic_parents` immediately afterward in `_convert_session`. End-to-end through `convert`, only the non-cyclic 1:1 case is `parent-inferred`.

**CLI cap boundaries (`MAX_SPANS`, `MAX_TOTAL_BYTES`) & role/tool caps:**
```text
cap at_10000_spans: rc=0 spans_written=10000 exists=True | over_10001_spans: rc=2 {"error": "too_many_spans"} exists=False
cap at_16MiB (16777216): rc=0 exists=True | over_16MiB_plus1 (16777217): rc=2 {"error": "input_too_large"} exists=False
role_cap type_len=119 (role=128): role_len_out=128 fallbacks=0 | type_len=120 (role=129): role_len_out=8 fallbacks=1
tool_name_cap len=128: has_name=True tool_name_unsafe=0 | len=129: has_name=False tool_name_unsafe=1
cli ok: 0 {"conflicting_duplicates": 0, ..., "spans_written": 2, ...} | cli bad args: 2 '' 'error: invalid arguments\n'
```

**Bullet 2 claims checked (SPEC §2-§6, CONTRACT §9, READMEs):**
- Checked `SPEC` §2 live gate (`hook-log` source, 2 span names, 9 attr keys, no mixed arrays): matches `bridge.py`.
- Checked `SPEC` §3/`CONTRACT` §9 mapping (`traceId`, `turn.id`, status rollup, `end-missing`, `start-missing`, `observation.completeness`, duplicates/collisions, §3.1 full MCP names): matches except `duration_ms` handling (Finding 1) and minor wording items (Finding 3).
- Checked `SPEC` §4 parent inference & cycle withdrawal: matches `convert.py`.
- Checked `SPEC` §5-§6 timing, gaps, synthetic fixture shapes: matches except `SPEC` §5.1 Pre `ts` wording (Finding 3).
- Checked `observability/README.md`, `claude_hook_log/README.md`, `agentscope_importer/README.md`: matches except `agentscope_importer/README.md:110-114` (`--synthetic-only` requirement, Finding 2) and `tool_name_unsafe` missing-name count (Finding 3).
- Checked packet facts (`443c96f`, `9b44507`, `6aa5b44`, fix SHAs, test names `ParentCycleGuard`, `Matching.test_call_made_by_the_start_itself_is_not_a_candidate`, 10/16 file counts) and doc greps: all match repo.

## Findings

### 1. `CONTRACT.md` §9 and `SPEC.md` §3 contradict `6aa5b44` on unusable `duration_ms`

- **Severity:** Medium. **Blocking:** no
- **Where:** `observability/agentscope_importer/CONTRACT.md:336-338`, `reviews/claude-hook-log/SPEC.md:89` vs `observability/claude_hook_log/convert.py:169-171` at `6aa5b44`
- **Failing scenario:** A `PostToolUse` with no `Pre` and an unusable `duration_ms` (`-1`, `"10"`, `True`, or `1e10+1`) yields zero spans (`lines_unreadable=1`) rather than a `start-missing` span as `CONTRACT.md:336` ("a Post with neither a Pre nor a usable `duration_ms`") and `SPEC.md:89` describe; paired `Pre`+`Post` with invalid `duration_ms` also drops `Post` and leaves `Pre` `end-missing`.
- **Probe:** `convert_lines` on Post-only with `duration_ms` in `(-1, "10", 1e10+1, True, 1e10, 0, None)` and paired Pre+Post with `duration_ms=-1`.
- **Output:**

  ```text
  post_no_pre dur=neg (-1): spans=0 unreadable=1 comps=[]
  post_no_pre dur=str ('10'): spans=0 unreadable=1 comps=[]
  post_no_pre dur=over_cap (10000000001.0): spans=0 unreadable=1 comps=[]
  post_no_pre dur=bool (True): spans=0 unreadable=1 comps=[]
  post_no_pre dur=at_cap (10000000000.0): spans=2 unreadable=0 comps=['derived', None]
  post_no_pre dur=zero (0): spans=2 unreadable=0 comps=['derived', None]
  post_no_pre dur=null (None): spans=2 unreadable=0 comps=['derived', 'start-missing']
  paired_neg_dur: [('agent.run', 'unknown', 'derived'), ('tool.exec', 'unknown', 'end-missing')] unreadable= 1
  ```

- **Fix suggestion:** Update `CONTRACT.md:336-338` and `SPEC.md:89` to state `null` or absent `duration_ms` (matching `claude_hook_log/README.md:48` where invalid `duration_ms` makes the line unreadable).

### 2. `agentscope_importer/README.md` still states `--synthetic-only` is required for `deliver`

- **Severity:** Medium. **Blocking:** no
- **Where:** `observability/agentscope_importer/README.md:110-114` vs `observability/agentscope_importer/README.md:68,100`, `observability/agentscope_importer/cli.py:100`, `observability/agentscope_importer/bridge.py:1999-2006` at `6aa5b44`
- **Failing scenario:** Below `### Claude Code hook logs` (which uses `--live`), lines 110-114 still state "Delivery requires the explicit `--synthetic-only` flag... without it the command refuses before prompting for a token".
- **Probe:** `bridge.deliver_snapshot(None, b"[]", "claude-code", "http://127.0.0.1:18764", "tok", live=True, synthetic_only=False)`.
- **Output:**

  ```text
  deliver_snapshot(live=True, synthetic_only=False) reached: live Claude Code input contains no spans
  ```

- **Fix suggestion:** Reword `observability/agentscope_importer/README.md:110-114` to require `--synthetic-only` or `--live`.

### 3. Minor spec/README wording discrepancies (`SPEC` §5.1, §3, `claude_hook_log/README.md`)

- **Severity:** Low. **Blocking:** no
- **Where:** `reviews/claude-hook-log/SPEC.md:92,176`, `observability/claude_hook_log/README.md:52` vs `observability/claude_hook_log/convert.py:370-374,465-468,486-489` at `6aa5b44`
- **Failing scenario:** (a) Paired `Pre`+`Post` with `duration_ms=None` uses `Pre.ts`, though `SPEC` §5.1 says "Pre `ts` is used only when no Post exists"; (b) missing `tool_name` increments `tool_name_unsafe` though `README.md:52` mentions only unsafe-text check failure; (c) `SPEC` §3 line 92 still heads trailing stops as "untyped trailing stops".
- **Probe:** `convert_lines` on paired `Pre`+`Post(duration_ms=None)` and `Pre(no tool_name)`.
- **Output:**

  ```text
  paired_null_dur start==Pre(5.0s)? True comp= None
  missing tool_name: tool_name_unsafe= 1
  ```

- **Fix suggestion:** Align wording in `SPEC.md:92,176` and `claude_hook_log/README.md:52` with `convert.py`.

## Not checked

- Builder done-note accuracy check: not checked because the packet (`HOOKLOG-r2-review-packet.md`) explicitly withholds the builder done note from `docs/coordination/handoffs/`.
- Live AgentScope server end-to-end delivery (`--live`) and `AGENTSCOPE_SRC` `import_bytes` execution: not run (owned by APP; 3 tests skipped without `AGENTSCOPE_SRC`).

## Verdict

`NOT CLEAN` (0 blocking findings; 2 Medium findings under G3 gate).
