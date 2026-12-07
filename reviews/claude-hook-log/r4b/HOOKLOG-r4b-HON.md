# HOOKLOG r4b HON report

- **Reviewer:** hon
- **Harness and model:** Antigravity swarm, Gemini 4 Hydrogen (High) (gemini-4-hydrogen-high)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-HON-3-5` | VERIFIED (known open exclusion noted) | Provenance: loaded `convert.py` and `cli.py` from `%TEMP%\HOOKLOG-r4b-HON\observability\claude_hook_log\`. Probed 38-line mixed JSONL (`probe_hon_part1.py`), `probe_hon_extra.py`, and `claude_hook_log_synthetic.jsonl` (64 lines, single and 2-file split). Verified counter claims: exact line identity with `--session` (`38 == 9+2+1+4+2+20` and `64 == 5+0+1+2+7+49`) and without `--session` (`38 == 9+2+1+4+0+22` and `64 == 5+0+1+2+0+56`); `conflicting_duplicates=4` (key-order-only diff, PostToolUse vs PostToolUseFailure, Start, Stop); `durations_ignored=6` (Pre/Post/PostToolUseFailure bad/out-of-range/NaN/bool/inf/list/dict incl. conflicting lines, excluding null/absent, exact-dup, ignored, other-session, and SubagentStart); `inputs_not_carried=7` (incl. `input: null` and conflicting lines); `null_prompt_lines=5` (null, absent, `""`, `123`, paired Pre-null+Post-supplied, conflicting line; excluded exact-dup/ignored/other-session); `tool_name_missing=1` (neither Pre nor Post has name; Post-only-named span not counted); `tool_name_unsafe=1` (unsafe Pre name overrides safe Post name, `gen_ai.tool.name` omitted). Known open exclusion (not re-reported): `README.md:71` wording for when a span joins `turn.id="0"` is already reopened at `bcaaf9d`. |

## Probe evidence summary (HON acceptance)

1. **Every CLI counter (`probe_hon_part1.py` on 38-line mixed JSONL):**
   - With `--session`: `{"conflicting_duplicates": 4, "duplicate_lines": 1, "durations_ignored": 6, "events_ignored": 2, "inputs_not_carried": 7, "lines_other_sessions": 2, "lines_read": 38, "lines_unreadable": 9, "lines_used": 20, "null_prompt_lines": 5, "parent_ambiguous": 2, "parent_inferred": 1, "parent_unmatched": 1, "role_fallbacks": 1, "spans_written": 17, "tool_name_missing": 1, "tool_name_unsafe": 1, "tool_use_id_unsafe": 1, "trailing_stops": 2}` (exit `0`, 17 spans written matching file length).
   - Without `--session`: `lines_other_sessions: 0`, `lines_used: 22`, `durations_ignored: 7`, `inputs_not_carried: 8`, `null_prompt_lines: 6`, `spans_written: 19` (exit `0`).
   - `probe_hon_extra.py`: `durations_ignored=3` for `[1]`, `{"x":1}`, `-Infinity`; synthetic fixture `lines_read=64` single-file and 2-file split with `--session` both satisfy the line identity.
2. **Missing/null metrics and unknown vs zero (`probe_hon_part1.py`):**
   - `tu-ok` (`duration_ms: 0`): `startTimeUnixNano == endTimeUnixNano` (0 preserved as measured).
   - `tu-fail` (bad `duration_ms: -1`, no Pre): `startTimeUnixNano` omitted, `observation.completeness: "start-missing"`, `status: {"code": 2, "message": "Tool failed; details withheld"}`, `error.type: "ToolError"`.
   - `tu-noname` (Pre `""`, Post `null`, bad `duration_ms: 1e11`): falls back to Pre timestamp, `gen_ai.tool.name` omitted.
   - `long-tuid` (>256 chars, `NaN` duration, no Pre, no `prompt_id`): `gen_ai.tool.call.id` omitted, `turn.id: "0"`, `turn-0` omits `startTimeUnixNano`.
   - `ag-unm` (Start without Stop, unsafe `agent_type`): `endTimeUnixNano` omitted, `status: "unknown"`, `observation.completeness: "end-missing+parent-unmatched"`, `agent.role: "subagent"`.
3. **Exit codes and cap boundaries (`probe_hon_exits.py`):**
   - `no_spans` (empty): rc `1` `{"error": "no_spans"}` (no file).
   - Bad CLI args: rc `2` stderr `error: invalid arguments\n` (no arg echo).
   - `session_invalid`: rc `2` `{"error": "session_invalid"}`.
   - `output_exists`: rc `2` `{"error": "output_exists"}` (existing file untouched).
   - `input_unreadable`: rc `2` `{"error": "input_unreadable"}`.
   - `output_unwritable`: rc `2` `{"error": "output_unwritable"}`.
   - `input_too_large`: exact 16 MiB (`16777073` lines) rc `0`; +1 byte single file and +1 byte split across 2 files rc `2` `{"error": "input_too_large"}`.
   - `output_too_large` (patched `MAX_OUTPUT_BYTES`): exact size rc `0`; exact-1 rc `2` `{"error": "output_too_large"}` (no file).
   - `too_many_spans`: `10000` spans rc `0`; `10001` spans rc `2` `{"error": "too_many_spans"}` (no file).
   - `span_id_collision` (patched `span_id_for`): rc `2` `{"error": "span_id_collision"}`.
   - `internal_error` (patched `convert_lines`): rc `2` `{"error": "internal_error"}` (no traceback/detail).
4. **Live AgentScope delivery and API readback (`probe_hon_live.py` on `127.0.0.1:18765`):**
   - `convert` -> 11 spans; `deliver --live --producer claude-code` -> rc `0`, `verified: true`, `outcome: "partial"`, `fleet_receipt`: `quality: "warnings"`, `warning_codes: ["tool_name_missing"]`, `tokens_in: null`, `tokens_out: null`, `import_id: "imp_d9b627ebd0911134"`, `run_ids: ["run_b7d12f28c3ba5de2"]`; `deliveries[0]`: `import_id: "imp_79f3da79686b59a2"`, `run_id: "run_24e94fd92d4c6edb"`, `quality: "partial"`, `span_count: 11`, `already_imported: false`.
   - Direct API readback matched `deliver`: `/api/v1/imports/imp_79f3da79686b59a2` (`quality: "partial"`, `run_ids: ["run_24e94fd92d4c6edb"]`, `stats.spans: 11`), `/api/v1/runs/run_24e94fd92d4c6edb` (`quality: "partial"`, `graph_mode: "tree"`, `status: "error"`), `/api/v1/runs` summary (`started_us: 1796083210500000`, `ended_us: 1796083250000000`), and `/api/v1/runs/run_24e94fd92d4c6edb/spans` (11 spans: all `tokens_in/tokens_out/cost_micro_usd: null`, `tu-ok` `duration_us: 0`, `tu-fail` `started_us: null`/`duration_us: null`/`error.type: "ToolError"`, `tu-noname` `tool_name: null`, `tu-nullp` `mcp__hivemind__memory_write` in `turn.id: "0"`, `ag-inf` parented to `tu-agent-1` with `parent-inferred`, `ag-unm` `status: "unknown"`/`ended_us: null`, `ag-trail-1` `status: "ok"`/`started_us: null`/`agent.role: "subagent"`).
   - Re-delivery: `fleet_receipt.already_imported: true`, `deliveries[0].already_imported: true`, `deliveries[0].outcome: "already_imported"`, top-level `outcome: "partial"` (settled tree-mode rule).

## Findings

### 1. `role_fallbacks` README wording omits Start-only scope

- **Severity:** Info. **Blocking:** no
- **Where:** `observability/claude_hook_log/README.md:73` at `bcaaf9d`
- **Failing scenario:** A typed `SubagentStop` with no `SubagentStart` (`agent_type="Explore"`) reduces `agent.role` to `"subagent"`, yet `role_fallbacks` stays `1` (only counting the `SubagentStart` fallback), while `README.md:73` describes `role_fallbacks` broadly as `subagent role reduced to subagent` (though `README.md:77` immediately clarifies typed `trailing_stops`).
- **Probe:** `probe_hon_part1.py` (`ag-unm` Start with `agent_type="bad role!"` + `ag-trail-1` Stop with `agent_type="Explore"`).
- **Output:**

  ```
  "role_fallbacks": 1, ..., "trailing_stops": 2
  SPAN ag-trail-1 (typed trailing stop): {"attributes": {"agent.name": "claude-code", "agent.role": "subagent", ...}, ...}
  ```

- **Fix suggestion:** Clarify `README.md:73` as `subagent role reduced to subagent on a SubagentStart`.

## Not checked

- Real hook logs under `C:\Users\kbaue\.claude\tool-logs`: excluded by hard limits (synthetic data only).
- Full 761-test suite: excluded by packet rules (targeted HON probes run instead).
- Bridge `deliver` cap past `MAX_SPANS_PER_IMPORT` (10,000) or 16 MiB against the live AgentScope server: `convert` caps were probed at 10,000/10,001 and 16 MiB/+1 byte; bridge server upload over-cap was not separately exercised.

## Verdict

`CLEAN`
