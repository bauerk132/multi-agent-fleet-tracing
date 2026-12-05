# HOOKLOG r2 SEC report

- **Reviewer:** sec
- **Harness and model:** Antigravity / Gemini 4 Neon (Medium)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

**Source-path proof** (`PYTHONPATH=%TEMP%\HOOKLOG-r2-SEC\observability`, extracted from `6aa5b4479f9433627351d442300aa1964e719329`; `git diff --name-only 6aa5b44..HEAD` listed only `HOOKLOG-r2-checks.md` and `HOOKLOG-r2-review-packet.md`):

```
claude_hook_log.__file__ = C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r2-SEC\observability\claude_hook_log\__init__.py
bridge.__file__          = C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r2-SEC\observability\agentscope_importer\bridge.py
```

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-SEC-1-1` | VERIFIED | Built 4 hostile lines (`event: ["PreToolUse"]`, `event: {"k":"v"}`, `PostToolUse` with `duration_ms: 1.8e302` and `1e308`) + 1 valid Pre/Post pair; ran `convert_lines` and `python -B -m claude_hook_log convert`. Output: `convert_lines spans: 2 lines_unreadable: 4`; `CLI rc: 0 stdout: {..., "lines_unreadable": 4, "spans_written": 2, ...} stderr: ''`. |
| `HOOKLOG-SEC-1-2` | VERIFIED | Delivered valid converter output (`observation.source="hook-log"`) with `live=True, producer="copilot"` via `deliver_snapshot` (mocked `_deliver_document`) and `python -B -m agentscope_importer deliver --live --producer copilot`. Output: `deliver_snapshot copilot live refused: 'hook-log spans are accepted only with producer claude-code'`, `ledger imports after refusal: 0 http_calls: 0`; `CLI copilot refusal: rc=1, ledger_imports_rows=0, stderr={"error": "hook-log spans are accepted only with producer claude-code", "outcome": "rejected"}`. |

## Acceptance and required SEC probes

- **Privacy / marker leakage:** Planted 15 runtime markers across `input` (command, fake path, prompt), `error`, `agent_transcript_path`, `last_message_chars`, `response_chars`, `cwd`, unsafe `tool_name`/`tool_use_id`/`agent_type`, `prompt_id`, `agent_id`, file paths, and `--session`; ran happy `convert`, `internal_error`, and all 10 CLI refusals (`output_exists`, `session_invalid`, `input_unreadable`, `input_too_large`, `no_spans`, `too_many_spans`, `span_id_collision`, `output_too_large`, `output_unwritable`, invalid args). Grep count across all output files, stdout, and stderr: `0` for all 15 markers.
- **Adversarial input (combined 28 cases):** Non-object JSON (`[]`, `42`, `"hello"`, `null`, `true`), invalid UTF-8, container/non-string `event`, boundary `duration_ms` (`0`, `1e10`, `1e10+1`, `-0.0`, `1e308`, `"100"`, `true`, `false`, `NaN`, `Infinity`), 1 MB line, 2000-deep nesting, year-9999 & tz-overflow timestamps, conflicting duplicate ids, and control chars (`\x00\x1f\x7f\n`). CLI output: `rc: 0`, `lines_unreadable: 19, conflicting_duplicates: 1, spans_written: 10, tool_name_unsafe: 1`, `stderr: ''`. (Lone UTF-16 surrogates failed; see Finding 1.)
- **Bridge gate (`deliver_snapshot` + CLI, 7 hostile variants):** All 7 refused before any ledger write (`db_rows=0`) or HTTP upload (`http=0`), with `leaked=False` (no echoed marker values, keys, or span names):
  - `producer_copilot` -> `'hook-log spans are accepted only with producer claude-code'`
  - `foreign_attr_key` -> `'unapproved attribute key in span'`; `foreign_otel_attr_key` -> `'live Claude Code span carries an attribute the adapter never emits'`
  - `foreign_span_name` -> `'unapproved span name'`; `foreign_otel_span_name` -> `'live Claude Code span name is not one the adapter emits'`
  - `mixed_source` -> `'live Claude Code spans must all share one observation.source; mixed sources are refused'`
  - `missing_source` -> `'live Claude Code spans must carry agent.name claude-code and observation.source otel-export or hook-log'`
  - Positive control (Copilot snapshot without hook-log): `_carries_hook_log_source: False`; `deliver_snapshot` reached upload (`reached_upload=True, ledger_rows=1`).
- **Diff dangerous-pattern grep (`443c96f..6aa5b44`, production files):** 0 hits for `eval`, `exec`, `pickle`, `marshal`, `yaml.load`, `subprocess`, `os.system`, `shell=True`, path traversal (`../`). Only benign hits: 1 loopback URL in `README.md`, 1 `sys.path.insert`, 2 regex patterns in `SECRET_VALUE_RE`.
- **Security control mutations (19 touched controls in temp copy):** 18/19 KILLED by targeted tests (`B1`–`B6` in `bridge.py`, `C1`–`C6` in `convert.py`, `L1`–`L5` & `L7` in `cli.py`); 1/19 SURVIVED (`L6`: deleting `_Parser.error` in `cli.py`, see Finding 2).

## Findings

### 1. Lone UTF-16 surrogates in id fields crash `convert_lines` and abort the CLI with `internal_error`

- **Severity:** Medium. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:85` at `6aa5b44`
- **Failing scenario:** Any single JSONL line containing a JSON-escaped lone surrogate (`\uD800`–`\uDFFF`) in `tool_use_id`, `prompt_id`, or `agent_id` → `json.loads` accepts it, `span_id_for` raises unhandled `UnicodeEncodeError` in `convert_lines`, and the CLI aborts the entire multi-session input with `{"error": "internal_error"}` (exit 2) instead of counting that line as `lines_unreadable`.
- **Probe:** Run `convert_lines` and `python -B -m claude_hook_log convert` on a file with one line containing `"tool_use_id":"bad\uD800id"` (or in `prompt_id` / `agent_id`) plus a valid Pre/Post pair.
- **Output:**

  ```
  tool_use_id : RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 43: surrogates not allowed
  prompt_id   : RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 43: surrogates not allowed
  agent_id    : RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 44: surrogates not allowed
  CLI with lone surrogate rc: 2 stdout: {"error": "internal_error"} stderr: ''
  ```

- **Fix suggestion:** Reject strings containing surrogates (`0xD800 <= ord(c) <= 0xDFFF`) in `_parse_line` so malformed lines are counted as `lines_unreadable` (or encode with `errors="surrogatepass"` in `span_id_for`).

### 2. CLI argument-echo privacy control (`_Parser.error`) has no test coverage

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/cli.py:59-61` at `6aa5b44`
- **Failing scenario:** Deleting `_Parser.error` causes argparse to echo raw CLI argument values on bad flags (breaking the no-echo privacy guarantee in `cli.py:22`), yet all 107 hook-log tests still pass.
- **Probe:** Replace `_Parser.error` with `pass` in temp copy; run `python -B -m unittest tests.test_claude_hook_log tests.test_claude_hook_log_delivery` and `python -B -m claude_hook_log convert in.jsonl --bogus=MK_ARG_7788 --out x.json`.
- **Output:**

  ```
  Mutated tests rc=0, tail=['Ran 107 tests in 3.348s', 'OK (skipped=1)']
  claude_hook_log: error: unrecognized arguments: --bogus=MK_ARG_7788
  EXIT=2
  ```

- **Fix suggestion:** Add a test in `CliRefusals` passing an unrecognized argument containing a planted marker and asserting exit 2, fixed stderr text, and marker absence.

## Not checked

- Live AgentScope HTTP server end-to-end delivery (covered by APP; SEC verified bridge gate via `deliver_snapshot` with mocked `_deliver_document` and via `agentscope_importer deliver` CLI).
- Full 699-test suite (already PASS in `HOOKLOG-r2-checks.md`; only targeted security test modules were run).

## Verdict

`NOT CLEAN` (0 blocking, 1 Medium, 1 Low; G3 requires 0 blocking and 0 Medium findings for `CLEAN`).
