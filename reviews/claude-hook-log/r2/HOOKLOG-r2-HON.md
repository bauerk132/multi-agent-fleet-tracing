# HOOKLOG r2 HON report

- **Reviewer:** hon
- **Harness and model:** Antigravity / Gemini 4 Hydrogen (Medium)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Verification of table rows

None (no HON rows in packet).

## Source-path and probe summary

Isolated copy extracted from `6aa5b4479f9433627351d442300aa1964e719329` into `%TEMP%\HOOKLOG-r2-HON`. `git -C "<repo>" diff --name-only 6aa5b44..HEAD` listed only `HOOKLOG-r2-checks.md` and `HOOKLOG-r2-review-packet.md`.

```
claude_hook_log.__file__: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r2-HON\observability\claude_hook_log\__init__.py
agentscope_importer.bridge.__file__: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r2-HON\observability\agentscope_importer\bridge.py
```

### Acceptance & required probes (all passed except Finding 1)

1. **Crafted 21-line file (missing/null fields, line accounting, `parent-*` labels):**
   - `lines_unreadable: 2` (bad JSON + empty line), `events_ignored: 1` (`UserPromptSubmit`), `duplicate_lines: 1`, `conflicting_duplicates: 1`, `null_prompt_lines: 1`, `inputs_not_carried: 4` (the 4 unique mapped lines with `input`), `parent_inferred: 1`, `parent_ambiguous: 2`, `parent_unmatched: 2`, `role_fallbacks: 1`, `tool_name_unsafe: 1`, `trailing_stops: 1`, `spans_written: 16`.
   - Lines not covered by a dedicated counter: `--session`-dropped lines (settled as F-1) and exact duplicates of unreadable/ignored lines (counted in `lines_unreadable`/`events_ignored`).
   - Null `duration_ms` on paired Post uses Pre `ts` (no invented `0`); Post-only without `duration_ms` omits `startTimeUnixNano` and sets `start-missing`; Pre-only omits `endTimeUnixNano`, sets `status=unknown` and `end-missing`.
   ```
   rc: 0 stdout: {"conflicting_duplicates": 1, "duplicate_lines": 1, "events_ignored": 1, "inputs_not_carried": 4, "lines_unreadable": 2, "null_prompt_lines": 1, "parent_ambiguous": 2, "parent_inferred": 1, "parent_unmatched": 2, "role_fallbacks": 1, "spans_written": 16, "tool_name_unsafe": 1, "trailing_stops": 1}
   ```
2. **Exit codes & over-cap states:**
   ```
   empty: 1 {"error": "no_spans"}
   whitespace: 1 {"error": "no_spans"}
   session s3 (no match): 1 {"error": "no_spans"}
   output_exists: 2 {"error": "output_exists"}
   session_invalid: 2 {"error": "session_invalid"}
   input_unreadable: 2 {"error": "input_unreadable"}
   bad_args: 2 out:  err: error: invalid arguments
   too_many_spans: 2 {"error": "too_many_spans"}
   input_too_large: 2 {"error": "input_too_large"}
   ```
3. **Live AgentScope deliver & stored parity (`127.0.0.1:18761`):**
   - Converted 8 synthetic lines (7 spans) and ran `deliver --live --producer claude-code` twice, then queried `/api/v1/runs/run_3d8fb353fe1a72e8` and `/api/v1/runs/run_3d8fb353fe1a72e8/spans`.
   ```
   DELIVER 1 rc: 0 {"outcome": "partial", "verified": true, "deliveries": [{"outcome": "partial", "quality": "partial", "already_imported": false, "verified": true, "span_count": 7, "run_id": "run_3d8fb353fe1a72e8"}]}
   DELIVER 2 rc: 0 {"outcome": "partial", "verified": true, "fleet_receipt_already_imported": true, "deliveries": [{"outcome": "already_imported", "quality": "partial", "already_imported": true, "verified": true, "span_count": 7, "run_id": "run_3d8fb353fe1a72e8"}]}
   run status: unknown quality: partial span_count: 7
     stored span name=tool.exec status=ok started_at=None ended_at=None dur=None role=main comp=start-missing input=None output=None
     stored span name=agent.run status=ok started_at=None ended_at=None dur=None role=subagent:Explore comp=parent-inferred input=None output=None
   ```

## Findings

### 1. Missing `tool_name` is counted under `tool_name_unsafe`

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:486-489` at `6aa5b44`
- **Failing scenario:** A valid `PostToolUse` line with `tool_name` omitted or `null` → CLI prints `"tool_name_unsafe": 1` even though no unsafe tool name was present (`README.md` defines `tool_name_unsafe` as "tool name failed the safe-text check").
- **Probe:** `python -m claude_hook_log convert <sess.jsonl> --session 11111111-1111-4111-8111-111111111111 --out <o1.json>` on a single `PostToolUse` line without `tool_name`.
- **Output:**
  ```
  session s1 (missing tool_name): 0 {"conflicting_duplicates": 0, "duplicate_lines": 0, "events_ignored": 0, "inputs_not_carried": 0, "lines_unreadable": 0, "null_prompt_lines": 0, "parent_ambiguous": 0, "parent_inferred": 0, "parent_unmatched": 0, "role_fallbacks": 0, "spans_written": 2, "tool_name_unsafe": 1, "trailing_stops": 0}
  ```
- **Fix suggestion:** Only increment `tool_name_unsafe` when `t["name"] is not None` and `not safe_text(t["name"])` (or document missing names under a separate/updated description).

## Not checked

- `output_too_large` (>16 MiB serialized JSON) and `span_id_collision` CLI refusals were not triggered in a live CLI run (inspected at `cli.py:130-131` and `convert.py:317-320`).

## Verdict

`CLEAN`
