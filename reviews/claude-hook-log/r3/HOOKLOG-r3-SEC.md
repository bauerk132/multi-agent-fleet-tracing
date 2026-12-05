# HOOKLOG r3 SEC report

- **Reviewer:** Antigravity SEC subagent (`3ff8e876-da2d-4de4-909f-7e7640169ad0`)
- **Harness and model:** Antigravity (exact model string not reported to subagent)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (created only this report file)
- **Independence:** `other vendor`
- **Cost / usage:** not measured

Isolated copy verified: `git -C ... archive ... 20eadf898b9a98e1a8be8304f7ae0fa51c19dd11`; `claude_hook_log.__file__ = ...\Temp\HOOKLOG-r3-SEC\observability\claude_hook_log\__init__.py`; `agentscope_importer.__file__ = ...\Temp\HOOKLOG-r3-SEC\observability\agentscope_importer\__init__.py`.

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-SEC-2-3` | VERIFIED | `python -B _sec_probe_1.py` (lone surrogates `\ud800`, `\udc00`, `\udfff` in all read, non-read, and identity fields + 2-session CLI run): `CLI multi-session surrogate rc: 0 stdout: {"lines_read": 4, "lines_unreadable": 3, "lines_used": 1, "spans_written": 2, ...}`; `SEC-2-3 all-field failures: []`; `M01_disable_has_surrogate` killed (`rc=1 fails=36`). |
| `HOOKLOG-SEC-1-4` | VERIFIED | `python -B _sec_probe_1.py` & `_sec_probe_5.py`: `16k distinct agents+calls: 0.539s -> ConvertError(too_many_spans)`; `16k same-instant starts+calls: 0.462s`; `16k nested chain: 0.441s`; `Stress fixture CLI (0.093s): rc=0`. |
| `HOOKLOG-SEC-1-1` (delta check) | VERIFIED | `c722cf1..20eadf8` did not regress. `_sec_probe_1.py` / `_sec_probe_3.py` (invalid UTF-8, 5000-digit int, control/RTL chars, bad durations, list/dict nesting up to depth 20000): zero crashes (`depth=3000..20000` -> `lines_unreadable=1`); `tests.test_claude_hook_log`: `OK`. |
| `HOOKLOG-SEC-1-2` (delta check) | VERIFIED | `c722cf1..20eadf8` did not touch `bridge.py`. Converter JSON array under `producer=copilot` (even with trailing `\xff`) is refused (`send_calls=0`, `ledger_imports=0`). (See Finding 1 for JSONL gate bypass from `443c96f..20eadf8`.) |
| `HOOKLOG-SEC-1-6` (delta check) | VERIFIED | `c722cf1..20eadf8` did not regress. `_sec_probe_1.py` runtime markers in all never-carried fields, tool names/IDs, all 11 refusals, and `internal_error`: `leaks: []`, `Refusal/internal_error leaks: []`. |

## Findings

### 1. Invalid UTF-8 byte in JSONL bypasses live `producer=copilot` gate for `hook-log` spans

- **Severity:** High. **Blocking:** yes
- **Where:** `observability/agentscope_importer/bridge.py:1925-1928` (`_carries_hook_log_source`), `bridge.py:1104` (`_parse_source_snapshot`), `bridge.py:2016-2022` (`deliver_snapshot`) at `20eadf8` (introduced in `443c96f..20eadf8`, absent at `443c96f`).
- **Failing scenario:** Live JSONL containing any invalid UTF-8 byte (e.g., `b"\xff\n" + hook_log_span_json` or `\xff` in a dropped attribute) delivered with `producer="copilot", live=True` -> `_carries_hook_log_source` catches `UnicodeDecodeError` and returns `False`, while `_parse_source_snapshot` decodes JSONL with `errors="replace"`, preserves `observation.source="hook-log"` (in `ATTRIBUTE_ALLOWLIST`), skips `_check_live_claude_code_spans` (which runs only for `producer == "claude-code"`), writes to the ledger, and uploads under `producer="copilot"` (even with forbidden `llm.call` and token keys).
- **Probe:** `PYTHONPATH="$copy\observability" python -B _sec_probe_3.py` and `python -u -B _sec_probe_4.py` (`bridge.deliver_snapshot(conn, b"\xff\n" + json.dumps(bad_hook_span).encode("utf-8"), "copilot", "http://127.0.0.1:18783", "tok-probe", live=True)`).
- **Output:**

  ```
  _carries_hook_log_source(jsonl_with_bad_utf8): False
  llm.call+tokens hook-log under copilot: send_calls= 1 producer= copilot span_name= llm.call span_attrs= {'agent.name': 'claude-code', 'fleet.span': 'llm.call', 'fleet.trace': '0f1e2d3c4b5a69788796a5b4c3d2e1f0', 'gen_ai.request.model': 'gpt-5', 'gen_ai.usage.input_tokens': 123, 'gen_ai.usage.output_tokens': 456, 'observation.source': 'hook-log', 'session.id': '0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0'} span_llm= {'input_tokens': 123, 'model': 'gpt-5', 'output_tokens': 456}
  ```

- **Fix suggestion:** Decode with `raw.decode("utf-8", errors="replace")` in `_carries_hook_log_source` (`bridge.py:1926`) to match `_parse_source_snapshot` (`bridge.py:1104`).

## Probe summary

- **Markers, refusals, adversarial inputs (`_sec_probe_1.py`, `_sec_probe_4.py`, `_sec_probe_5.py`):**
  - Runtime markers (`os.urandom` hex tags) in `tool_input`, `tool_response`, `error`, `agent_transcript_path`, `last_message_chars`, `response_chars`, `prompt`, `cwd`, fake Windows path, `tool_name`, `tool_use_id`, `agent_id`, `prompt_id`, `agent_type`, `subagent_type`, plus surrogates: `Marked success rc: 0 leaks: []`.
  - Refusals (`output_exists`, `session_invalid`, `no_spans`, `input_unreadable`, `output_unwritable`, `bad_arg`, `input_too_large`, `output_too_large`, `span_id_collision`, `too_many_spans`, `internal_error`, `--out` existing dir, real `16 MiB + 1` file): `Refusal/internal_error leaks: []`; `Real 16MiB+1 refusal: 2 {"error": "input_too_large"} '' out_exists? False`.
  - 25 unsafe `safe_text` patterns (prefixes, regex secrets, paths, emails, NUL/DEL/RTL/accent, >128/256): all dropped (`tool_name_unsafe=1`) and consistent with `bridge._safe_text`.
- **Live-gate one-change refusals (`_sec_probe_1.py`):**
  ```
  OK producer=copilot: msg='hook-log spans are accepted only with producer claude-code' ledger_imports=0 imp_calls=0 send_calls=0 leaked=False
  OK foreign_key(gen_ai.request.model): msg='live Claude Code span carries an attribute the adapter never emits' ledger_imports=0 imp_calls=0 send_calls=0 leaked=False
  OK foreign_span_name(llm.call): msg='live Claude Code span name is not one the adapter emits' ledger_imports=0 imp_calls=0 send_calls=0 leaked=False
  OK mixed_source: msg='live Claude Code spans must all share one observation.source; mixed sources are refused' ledger_imports=0 imp_calls=0 send_calls=0 leaked=False
  OK missing_source: msg='live Claude Code spans must carry agent.name claude-code and observation.source otel-export or hook-log' ledger_imports=0 imp_calls=0 send_calls=0 leaked=False
  ```
- **Security-control mutations (`_sec_mutations.py`, `_sec_probe_4.py`):**
  - Baseline targeted tests: `test_claude_hook_log` (`OK`), `test_claude_hook_log_delivery` (`OK (skipped=1)`), `test_agentscope_bridge_live` (`OK (skipped=2)`).
  - Killed (`23`): `M01_disable_has_surrogate` (`fails=36`), `M02_widen_duration_ok` (`31`), `M03_widen_is_uuid` (`7`), `M06_drop_safe_text_secret_prefix` (`4`), `M07_drop_safe_text_secret_regex` (`11`), `M08_drop_safe_text_length_cap` (`4`), `M09_drop_self_call_exclusion` (`11`), `M10_drop_cycle_guard_withdraw` (`5`), `M11_widen_max_spans` (`2`), `M12_drop_span_id_collision` (`2`), `M13_drop_parser_error_override` (`6`), `M14_fixed_re_raise_in_internal_error` (`5`), `M15_drop_atomic_pre_replace_exists_check` (`1`), `M16_drop_bridge_copilot_hook_log_gate` (`7`), `M17_drop_bridge_mixed_source_gate` (`1`), `M18_widen_bridge_hook_log_subset_to_otel` (`9`), `M19_widen_bridge_observation_source_check` (`4`), `M20_drop_bridge_span_keys_check` (`4`), `M21_invert_lasso_on_path_verdict` (`5`), `M22_alter_tool_error_msg` (`7`), `M23_widen_max_total_bytes` (`4`), `M24_widen_max_output_bytes` (`1`), `M26_drop_safe_text_email` (`9`).
  - Survived (`4`): `M04_drop_ts_naive_check`, `M05_drop_ts_pre1970_check` (declined Low per packet settled rows); `M25_drop_safe_text_ctrl_chars`, `M27_drop_safe_text_surrogate_check` (equivalent mutants; `SAFE_METADATA_RE` and `_has_surrogate` also enforce them).
- **Diff grep (`443c96f..20eadf8 -- observability/ docs/` and `c722cf1..20eadf8`):** zero `eval(`, `exec(`, `pickle`/`marshal`/`yaml.load`/`shelve`, `os.system`/`popen`, SQL string queries, secret literals, or non-loopback URLs in code (`c722cf1..20eadf8` production code diff matched nothing).

## Not checked

- Live `agentscope.exe` HTTP server process (`127.0.0.1:18783`) was not spawned (owned by APP; SEC probed `deliver_snapshot` with real `:memory:` SQLite ledger and mocked `_deliver_document`).
- Real `import_bytes` tests (`test_real_import_accepts_hook_log_documents` and two `LiveBridgeTests`/`LiveClaudeCodeBridgeTests` cases) skipped in SEC targeted runs because `AGENTSCOPE_SRC` was unset (covered by `HOOKLOG-r3-checks.md`).

## Verdict

`NOT CLEAN`
