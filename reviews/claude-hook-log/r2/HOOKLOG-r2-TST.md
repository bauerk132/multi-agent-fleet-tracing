# HOOKLOG r2 TST report

- **Reviewer:** tst
- **Harness and model:** Antigravity / Gemini 4 Hydrogen (High)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Source-path proof and baseline

Extracted `6aa5b44` via `git archive` to `%TEMP%\HOOKLOG-r2-TST` and `9b44507` to `%TEMP%\HOOKLOG-r2-TST-parent` (`git diff --name-only 6aa5b44..HEAD` in repo listed only `HOOKLOG-r2-checks.md` and `HOOKLOG-r2-review-packet.md`). Loaded module paths and baseline targeted run (`PYTHONPATH=%TEMP%\HOOKLOG-r2-TST\observability`, `AGENTSCOPE_SRC=C:/Users/kbaue/Claude Code/agentscope`):

```
pkg: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r2-TST\observability\claude_hook_log\__init__.py
convert: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r2-TST\observability\claude_hook_log\convert.py
cli: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r2-TST\observability\claude_hook_log\cli.py
bridge: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r2-TST\observability\agentscope_importer\bridge.py
Ran 177 tests in 4.002s — OK
```

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-SEC-1-6` | VERIFIED | Mutated each of the 3 guards in `%TEMP%\HOOKLOG-r2-TST` (`tst_mutate.py`, all 3 hook-log test modules):<br>1. `cli.py:43` `MAX_TOTAL_BYTES` `16*1024*1024` -> `+ 1` (`sec16_input_cap_up`): `FAIL: test_input_of_16_mib_plus_one_byte_is_refused` & `test_two_inputs_totalling_exactly_16_mib_are_accepted_and_one_more_byte_is_not` (`AssertionError: 0 != 2`, `FAILED (failures=2)`); `-> - 1` (`sec16_input_cap_down`): `AssertionError: 2 != 0` (`FAILED (failures=2)`).<br>2. `convert.py:22` `MAX_SPANS` `10_000` -> `10_001` (`sec16_span_cap_up`): `FAIL: test_10001_spans_are_refused` (`AssertionError: ConvertError not raised`, `FAILED (failures=1)`); `-> 9_999` (`sec16_span_cap_down`): `ConvertError: too_many_spans` (`FAILED (errors=1)`).<br>3. `cli.py:102` in-write `if os.path.lexists(out_path):` -> `if False:` (`sec16_inwrite_output_exists`): `FAIL: test_output_appearing_during_conversion_is_not_overwritten` (`AssertionError: Tuples differ: (0, ...) != (2, {'error': 'output_exists'})`, `FAILED (failures=1)`). |

## Summary of `[TST]` acceptance and parent-commit probes

- **Parent-commit (`9b44507`) probe:** Replaced only the 3 test files in `%TEMP%\HOOKLOG-r2-TST-parent` with `6aa5b44` tests; ran `unittest` across all 3 modules: `Ran 177 tests in 3.907s — FAILED (failures=25, errors=15)`. All regression tests for `6254335`, `9e5584c`, and `3c99d19` failed on `9b44507`; only positive regression checks and the 6 `HOOKLOG-SEC-1-6` boundary tests (guards already in `9b44507`) passed.
- **New-guard mutation pass (`tst_mutate.py` + `tst_probe2.py`, 93 total mutations across `convert.py`, `cli.py`, `bridge.py`):** 64 killed, 29 survived. Killed: self-call exclusion (`convert.py:199`), 1-hop/N-hop cycle withdrawal (`convert.py:228-251, 399-400`), `duration_ms` `[0, 1e10]` bounds & bool check (`convert.py:25, 109, 115, 170`), non-string `event` (`convert.py:146`), copilot `hook-log` refusal across JSON/JSONL/OTLP (`bridge.py:1916-1952, 2016`), `internal_error` catch & non-echo (`cli.py:156-161`), and live gate subsets/mixed-source check (`bridge.py:85-91, 1887-1914`). Equivalent survivors: `convert.py:199` `is not None` (starts always have string `agent_id`), `convert.py:246` `caller == aid` (`seen` catches loops one step later), `convert.py:109-110` `NaN`/`inf` checks (already false under `0 <= value <= 1e10`). Actionable survivors are reported below.

## Findings

### 1. `withdraw_cyclic_parents` loop-termination branch (`or caller in seen`) is untested and loops forever if dropped

- **Severity:** Medium. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:246` (`observability/tests/test_claude_hook_log.py:504-588`) at `6aa5b44`
- **Failing scenario:** Subagent `X` is spawned by `Y`, while `Y` and `Z` form a cycle (`X -> Y -> Z -> Y`). The walk from `X` enters the `Y <-> Z` cycle without returning to `X` (`caller == aid` is never true); without `or caller in seen`, `withdraw_cyclic_parents` enters an infinite loop.
- **Probe:** Mutated `convert.py:246` `if caller == aid or caller in seen:` -> `if caller == aid:` (`guard_cycle_drop_caller_in_seen`) in `tst_mutate.py`, then ran a bounded-step probe (`tst_probe3.py`) on `matches={"X": ("t_y2", "parent-inferred"), "Y": ("t_z", "parent-inferred"), "Z": ("t_y", "parent-inferred")}` with `call_caller={"t_y2": "Y", "t_z": "Z", "t_y": "Y"}`.
- **Output:**

  ```
  === guard_cycle_drop_caller_in_seen SURVIVED ===
  Ran 177 tests in 3.849s
  OK
  2. Lasso cycle without `or caller in seen`: infinite_loop_detected
  ```

- **Fix suggestion:** Add a test in `ParentCycleGuard` where `X` is inferred from `Y` and `Y <-> Z` form a cycle (`parent_unmatched` for all three, no hang).

### 2. `CliRefusals.test_usage_error_is_fixed_text` cannot catch removal of the `_Parser.error` override

- **Severity:** Medium. **Blocking:** no
- **Where:** `observability/tests/test_claude_hook_log.py:1013-1016` (`observability/claude_hook_log/cli.py:58-61`) at `6aa5b44`
- **Failing scenario:** Passing `["convert", "CANARY_INPUT_7f3a"]` treats `CANARY_INPUT_7f3a` as a valid positional `inputs` argument and fails only on missing `--out`, so standard `argparse` never echoes `CANARY_INPUT_7f3a`. Completely removing `_Parser.error` leaves the test passing while `--bad=CANARY_INPUT_7f3a` leaks the canary to `stderr`.
- **Probe:** Replaced `_Parser.error` with `argparse.ArgumentParser.error` (`cli_parser_error_not_overridden` in `tst_mutate.py`) and compared `["convert", "CANARY_INPUT_7f3a"]` vs `["convert", "f.jsonl", "--out", "o.json", "--bad=CANARY_INPUT_7f3a"]` in `tst_probe3.py`.
- **Output:**

  ```
  === cli_parser_error_not_overridden SURVIVED ===
  Ran 177 tests in 3.827s
  OK
  3. No _Parser.error: ['convert', 'CANARY_INPUT_7f3a'] -> code= 2 has_CANARY= False err_line= claude_hook_log convert: error: the following arguments are required: --out
  3. No _Parser.error: ['convert', 'f.jsonl', '--out', 'o.json', '--bad=CANARY_INPUT_7f3a'] -> code= 2 has_CANARY= True err_line= claude_hook_log: error: unrecognized arguments: --bad=CANARY_INPUT_7f3a
  ```

- **Fix suggestion:** Test `["convert", FIX1, "--out", self.out, "--bad=CANARY_INPUT_7f3a"]` (and invalid subcommand `["CANARY_INPUT_7f3a"]`) and assert exact `"error: invalid arguments"`.

### 3. `Duplicates.test_session_filter` passes with case-folding removed because session `B` has no hex letters

- **Severity:** Medium. **Blocking:** no
- **Where:** `observability/tests/test_claude_hook_log.py:32, 672-674` (`observability/claude_hook_log/convert.py:288`) at `6aa5b44`
- **Failing scenario:** `B = "11111111-2222-4333-8444-555555555552"` has only digits (`B.upper() == B`), so `run(self.lines, session=B.upper())` never exercises `.lower()`. Dropping `.lower()` on `convert.py:288` leaves `--session` case-sensitive while all tests pass.
- **Probe:** Mutated `convert.py:288` `wanted = session.lower() if session is not None else None` -> `wanted = session if session is not None else None` (`conv_session_filter_drop_lower` in `tst_probe2.py`).
- **Output:**

  ```
  conv_session_filter_drop_lower: SURVIVED
    -> SURVIVED in convert.py
  ```

- **Fix suggestion:** Add a unit test passing an uppercase UUID containing `A-F` (matching a lowercase `session_id` line) to `convert_lines` and `cli.main`.

### 4. `test_copilot_live_without_hook_log_source_is_not_refused_by_the_gate` swallows `BridgeError` and allows 0 deliveries

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/tests/test_agentscope_bridge_live.py:898-911` at `6aa5b44`
- **Failing scenario:** Although `deliver_snapshot` succeeds (`send.call_count == 1`), the test catches `BridgeError` (failing only on `"producer claude-code"`) and asserts `send.call_count <= 1`, so any regression that refuses non-hook-log Copilot snapshots with another error still passes.
- **Probe:** Inspected actual call in `tst_probe2.py` (`Returned: partial send.call_count: 1`), then injected a Copilot `otel-export` refusal in `bridge.py` (`tst_probe3.py`).
- **Output:**

  ```
  5. copilot otel-export broken refusal: SURVIVED ['Ran 1 test in 0.002s', '', 'OK']
  ```

- **Fix suggestion:** Remove the `try/except` and assert `self.assertEqual(send.call_count, 1)` directly.

### 5. Uncovered parse, length-cap, and sanitizer boundaries in `convert.py` and `cli.py`

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:23, 101-102, 125, 144, 165, 173, 201, 373-374, 472, 490`, `observability/claude_hook_log/cli.py:44` at `6aa5b44`
- **Failing scenario:** Mutants in these guards survive the 177-test run: removing `parsed.tzinfo is None` (`convert.py:125`, which causes naive timestamps to raise `TypeError` instead of counting `lines_unreadable`), dropping `ts_ns < 0` (`convert.py:144`), empty `tool_use_id=""` (`convert.py:165`), `bool(is_interrupt)` vs `is True` (`convert.py:173`), exact jitter boundary `>` vs `>=` (`convert.py:201`), `MAX_NAME_CHARS = 30` (`convert.py:23`) and `len(role) <= 127` (`convert.py:361`), typed `SubagentStop`-without-Start excluded from `trailing_stops` (`convert.py:373-374`), `start_ns` epoch clamp `max(0, ...)` (`convert.py:472`), `tool_use_id` `safe_text` check (`convert.py:490`), `safe_text` secret/prefix clauses (`convert.py:101-102`), `MAX_OUTPUT_BYTES = 10 ** 9` (`cli.py:44`, patched to `10` in `test_output_too_large`), and `_carries_hook_log_source` `UnicodeDecodeError` catch (`bridge.py:1927`).
- **Probe:** Ran `tst_mutate.py`, `tst_probe2.py`, and `tst_probe3.py` across the 3 hook-log test modules.
- **Output:**

  ```
  1. Naive ts without tz check raises: TypeError can't subtract offset-naive and offset-aware datetimes
  4. MAX_NAME_CHARS = 30: SURVIVED ['', 'OK']
  conv_trailing_stops_untyped_only: SURVIVED
  cli_out_cap_huge: SURVIVED
  ```

- **Fix suggestion:** Add boundary tests for naive/pre-1970 timestamps, `tool_use_id=""` and unsafe/`256`-char `tool_use_id`, `is_interrupt=1`, `128`-char `tool_name` / `119`-char `agent_type`, typed trailing `SubagentStop`, epoch `start_ns` clamping, and direct `safe_text` secret-prefix rejection.

## Not checked

- Did not re-run the full 699-test suite (already recorded PASS in `HOOKLOG-r2-checks.md`).
- Did not mutate unrelated Copilot real-exporter functions in `bridge.py` (`_normalize_real_exporter_span`, `_validate_real_exporter_log`, etc.).

## Verdict

`NOT CLEAN` (3 Medium findings; `HOOKLOG-SEC-1-6` `VERIFIED`).
