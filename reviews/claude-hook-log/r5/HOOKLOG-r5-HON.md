# HOOKLOG r5 HON report

- **Reviewer:** hon (Antigravity swarm)
- **Harness and model:** Antigravity (Gemini 4 Neon (High) / gemini-4-neon-high)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Verification of table rows

Probed in isolated `git archive 98b4d238e79d204f91c23ba6cebd5a6eab5443a1` copy at `%TEMP%\HOOKLOG-r5-HON`.
Module paths proved before probes:
- `claude_hook_log.convert`: `...\Temp\HOOKLOG-r5-HON\observability\claude_hook_log\convert.py`
- `claude_hook_log.cli`: `...\Temp\HOOKLOG-r5-HON\observability\claude_hook_log\cli.py`
- `agentscope_importer.bridge`: `...\Temp\HOOKLOG-r5-HON\observability\agentscope_importer\bridge.py`

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-HON-3-5` | VERIFIED | `python -B probe_hon_core.py` (§1, §1b): tested all span kinds named in `README.md:71` (tool Pre/Post precedence & null fallback; Start-null + Stop-`pJ` -> `turn.id="0"`, no `pJ` turn created; `parent-inferred` with Start-null -> parent = Agent tool span & `turn.id="0"`; Stop-without-Start with earliest tool null, `(first_ts, tool_use_id)` tie-break, tool non-null, and no-tools non-null/null) plus key-order differing JSON. Output: `Turn ordinals: {'pA': '1', 'pB': '2', 'pJ': None, '0': '0'}`; all 15 span checks `PASS`; `pJ turn span exists? False`; key-order differing JSON gave `{'lines_read': 3, 'duplicate_lines': 1, 'conflicting_duplicates': 1, 'lines_used': 1, 'inputs_not_carried': 2, 'durations_ignored': 2, 'null_prompt_lines': 2}`. |
| `HOOKLOG-HON-4-1` | VERIFIED | `python -B probe_hon_core.py` (§2): tested `SubagentStart` with missing/empty/int/unsafe/`len=120` (composed len 129 > 128) `agent_type` (`role="subagent"`, `role_fallbacks=5`), `SubagentStart` with `len=119` (composed len 128) and valid `Explore` + unsafe Stop (`role_fallbacks` unchanged), and `SubagentStop` with no Start (missing/unsafe/typed `Explore`, `role="subagent"`, `trailing_stops=3`, `role_fallbacks` unchanged), plus tool-only subagent (`role="subagent"`, neither counter incremented). Output: `role_fallbacks: 5 (expected 5)`, `trailing_stops: 3 (expected 3)`, `a_stop_typed role=subagent`. |

## Acceptance probes (HON bullet)

1. **All 18 counters & exact line identity (with and without `--session`):**
   `python -B probe_hon_core.py` (§3) ran `cli.main(["convert", ...])` on a 20-line mixed synthetic JSONL hitting every counter (`zero_ctrs = []` with `--session`):
   ```
   WITH --session SID_A (rc=0):
     lines_read=20 == unreadable(3)+ignored(2)+other_sess(2)+dup(1)+conflict(1)+used(11) == 20
     durations_ignored=3, inputs_not_carried=5, null_prompt_lines=2, spans_written=12
     parent_inferred=1, parent_ambiguous=1, parent_unmatched=1, role_fallbacks=1
     tool_name_missing=1, tool_name_unsafe=1, tool_use_id_unsafe=1, trailing_stops=1
   WITHOUT --session (rc=0):
     lines_read=20 == unreadable(3)+ignored(2)+other_sess(0)+dup(2)+conflict(1)+used(12) == 20
     inputs_not_carried=6, spans_written=14 (exact match to hand computation)
   ```
   Also probed 17 `durations_ignored` edge cases (`probe_hon_live.py` §1: `NaN`, `Infinity`, `-Infinity`, `-0.001`, `1e10+1`, `True`, `False`, `"10"`, `[]`, `{}`, Pre bad -> `durations_ignored: 11`, `lines_unreadable: 0`; `0`, `1e10`, `null`, absent, and bad on `SubagentStart`/`SubagentStop` not counted).
2. **All exit codes & refusals against `README.md:23-38` (`probe_hon_core.py` §4):**
   ```
   success:           rc=0  (10,000 spans boundary: rc=0, spans_written=10000)
   no_spans:          rc=1  {"error": "no_spans"} (empty file & filtered-out session)
   output_exists:     rc=2  {"error": "output_exists"} (existing file unchanged)
   session_invalid:   rc=2  {"error": "session_invalid"}
   input_unreadable:  rc=2  {"error": "input_unreadable"}
   input_too_large:   rc=2  {"error": "input_too_large"} (16 MiB + 1 B across 2 files)
   too_many_spans:    rc=2  {"error": "too_many_spans"} (10,001 spans)
   output_too_large:  rc=2  {"error": "output_too_large"} (MAX_OUTPUT_BYTES exact ok, -1 refused)
   output_unwritable: rc=2  {"error": "output_unwritable"}
   span_id_collision: rc=2  {"error": "span_id_collision"}
   internal_error:    rc=2  {"error": "internal_error"} (exception text withheld)
   bad arguments:     rc=2  stderr='error: invalid arguments' (arg value withheld)
   ```
3. **Live AgentScope `deliver --live --producer claude-code` vs server store (`probe_hon_live.py` §2, port `18761`):**
   Converted 30 synthetic lines across 2 sessions -> 24 spans (paired, MCP `mcp__hivemind__memory_write`, failure, interrupt, Pre-only, Post-only with/without duration, missing `tool_name`, unsafe `tool_use_id`, `parent-inferred`+child tool, `parent-ambiguous`, `parent-unmatched`+`role_fallbacks`, typed trailing stop, tool-only subagent, `turn.id="0"`), delivered live to isolated `agentscope.exe serve --port 18761`, and read back `/api/v1/runs`, `/api/v1/runs/<id>`, `/api/v1/runs/<id>/spans?limit=200&offset=0`:
   ```
   Delivery 1: rc=0, outcome='partial', verified=True, fleet_receipt.quality='warnings'
     warning_codes=['tool_name_missing'], tokens_in=None, tokens_out=None, runs=2, spans=24
   AgentScope /api/v1/runs count: 2 (run_e1e26bf0c2c17824: 22 spans, status='error', quality='partial';
     run_8e66c44c06735b70: 2 spans, status='ok', quality='partial')
   Mismatches between CLI/emitted and AgentScope store: []
     (checked all 24 spans: parent_id->native_id, status, started_us, ended_us, duration_us,
      attributes, fleet.trace/fleet.span, tool_name, tool_call_id; missing times/tool_name/
      tokens/cost/payloads stay null, never 0; planted input/error secrets absent)
   Delivery 2 (re-delivery): rc=0, outcome='partial', verified=True,
     fleet_already_imported=True, deliveries_already_imported=[True, True],
     agentscope_run_count_after=2
   ```

## Findings

### 1. `null_prompt_lines` turn-attribution wording omits tool-only subagents (no Start and no Stop)

- **Severity:** Info. **Blocking:** no
- **Where:** `observability/claude_hook_log/README.md:71` at `98b4d23` (code at `observability/claude_hook_log/convert.py:487,503-515`)
- **Failing scenario:** A subagent known only from `scope="subagent"` tool lines (neither `SubagentStart` nor `SubagentStop`) inherits its earliest tool's turn (and joins `turn.id="0"` if that tool's turn is null) via the same `s is None` branch as a trailing stop; `README.md:71` names only "a stop with no Start" rather than any subagent with no Start (though `SPEC.md` §3 and `CONTRACT.md` §9 document tool-only subagents).
- **Probe:** `python -B probe_hon_core.py` (§1, `ag_tool_only_null` and `ag_tool_only_pB`)
- **Output:**

  ```
  agent ag_tool_only_null      turn=0 (exp 0) parent_ok=True comp=end-missing+start-missing -> PASS
  agent ag_tool_only_pB        turn=2 (exp 2) parent_ok=True comp=end-missing+start-missing -> PASS
  ```

- **Fix suggestion:** Optionally phrase `README.md:71` as "a subagent with no Start (a trailing Stop or tool-only subagent)" in a future doc touch.

## Not checked

- Full 766-test suite (excluded per packet; G1 checks file reports 766 OK).
- Direct SQLite inspection of AgentScope's database (checked exposed AgentScope HTTP API projection `/api/v1/runs`, `/runs/<id>`, `/runs/<id>/spans`, matching bridge scope).
- Real Claude Code hook logs (prohibited by hard limits; synthetic data used exclusively).

## Verdict

`CLEAN`
