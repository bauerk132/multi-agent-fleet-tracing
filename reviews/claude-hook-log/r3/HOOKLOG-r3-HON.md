# HOOKLOG r3 HON report

- **Reviewer:** HOOKLOG-r3-HON
- **Harness and model:** Antigravity (Google Gemini; exact model ID not exposed in subagent context)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (only this report file created)
- **Independence:** `other vendor`
- **Cost / usage:** not measured

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-HON-2-8` (plus F-1 line identity) | VERIFIED | `PYTHONPATH="$copy\observability" python -u -B "$copy\_hon_probes.py"` (`claude_hook_log.__file__ = C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r3-HON\observability\claude_hook_log\__init__.py`; `agentscope_importer.__file__ = ...\agentscope_importer\__init__.py`). Missing/null/empty/non-string `tool_name` (`absent`, `null`, `""`, `42`, `True`, `["Bash"]`) -> `missing=1 unsafe=0 has_attr=False`. Unsafe (`"   "`, `"bad name"`, 129 chars, `"sk" + "-synth-01"`, `"C:\synth\tool"`) -> `missing=0 unsafe=1 has_attr=False`. At cap 128 chars -> `missing=0 unsafe=0 has_attr=True`. Asymmetric Pre/Post (`pre_none_post_ok` / `pre_empty_post_ok` / `pre_ok_post_none` -> `missing=0 unsafe=0 name='Bash'`; `pre_none_post_none` -> `missing=1 unsafe=0 name=None`; `pre_unsafe_post_ok` -> `missing=0 unsafe=1 name=None`). F-1 identity on 30-line mixed JSONL: `[all] lines_read=30 sum_buckets=30 (6+2+3+3+0+16)`, `[sess_A] 30 == 6+2+2+2+5+13`, `[sess_A_upper] 30 == 6+2+2+2+5+13`, `[sess_B] 30 == 6+2+1+1+17+3`, `[sess_C unmatched] rc=1 {"error": "no_spans"}`. Stress fixture (`_hon_extra.py`): `545 == 0+0+0+0+0+545`. |

## Acceptance probes

1. **All 18 counters + missing/null/empty/over-cap + F-1 identity (`_hon_probes.py`):**
   ```
   [all] lines_read=30 sum_buckets=30 spans_written=20
    counters = {"conflicting_duplicates": 3, "duplicate_lines": 3, "durations_ignored": 2, "events_ignored": 2, "inputs_not_carried": 6, "lines_other_sessions": 0, "lines_read": 30, "lines_unreadable": 6, "lines_used": 16, "null_prompt_lines": 2, "parent_ambiguous": 2, "parent_inferred": 1, "parent_unmatched": 1, "role_fallbacks": 1, "spans_written": 20, "tool_name_missing": 1, "tool_name_unsafe": 1, "tool_use_id_unsafe": 1, "trailing_stops": 1}
   ```
   Verified unknown is never emitted as zero: missing/bad `duration_ms` without Pre omits `startTimeUnixNano` and sets `observation.completeness="start-missing"` (`duration_ms=0` keeps `startTimeUnixNano` without label); missing `Post`/`Stop` omits `endTimeUnixNano` and sets `status="unknown"`; missing/over-cap `tool_name` (129 chars) or `tool_use_id` (257 chars) omits `gen_ai.tool.name` / `gen_ai.tool.call.id`; over-cap `agent_type` (120 chars) falls back to `agent.role="subagent"` (`role_fallbacks=1`); typed trailing Stop drops type to `"subagent"` (`trailing_stops=1`, `role_fallbacks` unchanged).

2. **CLI exit codes vs `claude_hook_log/README.md` table (`_hon_probes.py`):**
   ```
   success          -> rc=0 out_keys=19 err=''
   no_spans         -> rc=1 out={"error": "no_spans"} err=''
   input_too_large  -> rc=2 out={"error": "input_too_large"}
   input_unreadable -> rc=2 out={"error": "input_unreadable"}
   internal_error   -> rc=2 out={"error": "internal_error"} err=''
   output_exists    -> rc=2 out={"error": "output_exists"}
   output_too_large -> rc=2 out={"error": "output_too_large"}
   output_unwritable-> rc=2 out={"error": "output_unwritable"}
   session_invalid  -> rc=2 out={"error": "session_invalid"}
   span_id_collision-> rc=2 out={"error": "span_id_collision"}
   too_many_spans   -> rc=2 out={"error": "too_many_spans"}
   bad_arguments    -> rc=2 out='' err='error: invalid arguments'
   ```

3. **Real AgentScope server (`127.0.0.1:18781`) `deliver --live --producer claude-code` vs HTTP readback (`_hon_probes.py`):**
   Converted `claude_hook_log_synthetic.jsonl` + `_day2.jsonl` (`spans_written=48`) and delivered twice, then delivered the 30-line mixed file (`spans_written=20`). All fields compared against `GET /api/v1/imports/<id>`, `GET /api/v1/runs`, `GET /api/v1/runs/<id>`, `GET /api/v1/runs/<id>/spans?limit=200&offset=0`:
   ```
   First deliver rc=0: outcome="partial", verified=true, fleet_receipt.quality="warnings", fleet_receipt.tokens_in=null, fleet_receipt.tokens_out=null, warning_codes=["tool_name_missing"]
   Trace 1 ImportReport: quality="partial", stats.spans=42, run_ids=["run_614242e45057caa3"]
   Trace 1 RunDetail/RunSummary: status="error", graph_mode="tree", quality="partial", span_count=42
   Trace 2 ImportReport: quality="partial", stats.spans=6, run_ids=["run_baf6de1c58c40973"]
   Second deliver rc=0: outcome="partial", fleet_receipt_already_imported=true, deliveries[*].already_imported=true, deliveries[*].outcome="already_imported"
   Mixed readback tu_noname: {'name': 'tool.exec', 'kind': 'tool', 'tool_name': None, 'tool_call_id': None, 'node_name': None, 'duration_us': 10000}
   Mixed readback tu_over_256: {'name': 'tool.exec', 'kind': 'tool', 'tool_name': None, 'tool_call_id': None, 'started_us': 1796426104000000, 'ended_us': None, 'duration_us': None, 'status': 'unknown'}
   Mixed readback tu_b2: {'name': 'tool.exec', 'kind': 'tool', 'tool_name': 'mcp__srv__op', 'tool_call_id': 'tu_b2', 'started_us': None, 'ended_us': 1796426110000000, 'duration_us': None}
   ```
   Every span status, parentage, attributes (`+ fleet.span`/`fleet.trace`), timestamps, and missing/unknown nulls matched converted spans; no payloads/cost/token fields invented (`tokens_in=null`, `tokens_out=null`). Note: when `tool_name` is missing/unsafe, `mapper.py` omits the `tool` block (`SpanView.tool_call_id=None`) while `attributes["gen_ai.tool.call.id"]` keeps the ID and `fleet_receipt` warns `tool_name_missing`. Targeted tests in copy (`tests.test_claude_hook_log`, `tests.test_claude_hook_log_delivery`, `tests.test_agentscope_bridge_live`): `Ran 224 tests in 6.201s — OK`.

## Findings

### 1. Cross-turn `Agent` match emits an empty `unknown`-status turn span

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:548-553` and `convert.py:651-678` at `20eadf8`
- **Failing scenario:** `PreToolUse(Agent)` with `prompt_id="p1"` matched (`parent-inferred`) to `SubagentStart`/`Read`/`SubagentStop` with `prompt_id="p2"` and `status="ok"` → turn `"2"` (`p2`) is emitted as a root `agent.run` span with `status="unknown"`, no `startTimeUnixNano`/`endTimeUnixNano`, and zero children, while `ag1` carries `turn.id="2"` under turn `"1"`'s `Agent` tool span.
- **Probe:** `PYTHONPATH="$copy\observability" python -u -B "$copy\_hon_extra.py"` (Probe A)
- **Output:**
  ```
  agent.run 24ad3e9b40a2b234 parent= None status= unknown start= None end= None turn= 2 role= main comp= derived
  agent.run baba18b8f3b4db68 parent= 664ee62b65108a56 status= ok start= 1796426161300000000 end= 1796426163000000000 turn= 2 role= subagent:Explore comp= parent-inferred
  ```
- **Fix suggestion:** Do not emit an empty `members=[]` turn span when a turn's only events are `parent-inferred` subagents parented under another turn (or require `P.prompt_id == S.prompt_id` / fold cross-turn subagent times into the orphaned turn).

### 2. `claude_hook_log/README.md` counter descriptions have minor accuracy gaps on paired/conflicting lines

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/README.md:43,67,70` at `20eadf8`
- **Failing scenario:** (a) Line 43 says field-level counters count lines "otherwise used", whereas `durations_ignored` and `null_prompt_lines` also count `conflicting_duplicates` (`convert.py:430-435`); (b) Line 67 says `null_prompt_lines` "joins turn `turn.id=\"0\"`", yet a `PostToolUse` or `SubagentStop` with `prompt_id=null` paired with a non-null Pre/Start increments `null_prompt_lines` without creating `turn.id="0"`; (c) Line 70 wording "no `tool_name` ... on the Pre or the Post" reads ambiguously when Pre is `null` and Post has `"Bash"` (`tool_name_missing=0`, `gen_ai.tool.name="Bash"`).
- **Probe:** `PYTHONPATH="$copy\observability" python -u -B "$copy\_hon_extra.py"` (Probe B) and `_hon_probes.py` (`pre_none_post_ok`)
- **Output:**
  ```
  === Probe B: Asymmetric null prompt_id ===
  null_prompt_lines = 2 turns = ['1']
  pre_none_post_ok    : missing=0 unsafe=0 name='Bash'
  ```
- **Fix suggestion:** Note in `README.md` that `null_prompt_lines` / `durations_ignored` include conflicting duplicates, `null_prompt_lines` joins `turn.id="0"` only when selected for the span, and `tool_name_missing` fires when neither Pre nor Post supplies a `tool_name`.

## Not checked

- `agentscope_importer deliver` negative CLI flags (`--live` + `--synthetic-only` conflict, missing ack flag, `--producer copilot` CLI invocation, invalid `AGENTSCOPE_TOKEN`) were not re-run via CLI subprocess; covered by passing `tests.test_claude_hook_log_delivery` and `tests.test_agentscope_bridge_live` plus `agentscope_importer/cli.py` inspection.
- Direct AgentScope SQLite database inspection (HTTP API readback only, matching `deliver` `verification_limits`).
- Real user hook logs under `~/.claude/tool-logs/` or `job-search/` (prohibited by hard rules; synthetic data only).
- Real >16 MiB files on disk (CLI `MAX_TOTAL_BYTES` / `MAX_OUTPUT_BYTES` / `MAX_SPANS` exit-2 refusals verified via `mock.patch` and `test_claude_hook_log` boundary tests).

## Verdict

`CLEAN`
