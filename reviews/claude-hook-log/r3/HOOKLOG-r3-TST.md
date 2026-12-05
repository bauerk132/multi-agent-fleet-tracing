# HOOKLOG r3 TST report

- **Reviewer:** TST (Test strength)
- **Harness and model:** Antigravity (Gemini; exact model string not exposed to subagent)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (only this report file created)
- **Independence:** `other vendor`

## Verification of table rows

All baseline and mutation runs executed in isolated archive copy `%TEMP%\HOOKLOG-r3-TST` (`20eadf8`) with `PYTHONPATH="%TEMP%\HOOKLOG-r3-TST\observability"` and `AGENTSCOPE_SRC="C:/Users/kbaue/Claude Code/agentscope"`. Module provenance: `claude_hook_log` loaded from `...\HOOKLOG-r3-TST\observability\claude_hook_log\__init__.py`; baseline `python -B -m unittest tests.test_claude_hook_log tests.test_agentscope_bridge_live` -> `Ran 220 tests in 4.995s / OK`.

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-TST-2-4` | VERIFIED | Archived `c722cf1` to `_parent`, removed `or caller in seen` in `convert.py`, ran `tests.test_claude_hook_log.LassoCycle -v` -> `TimeoutExpired ... timed out after 20 seconds` / `Ran 2 tests in 40.053s / FAILED (errors=2)`. On `20eadf8`, mutating `elif node in on_path: verdict = True` to `elif node == aid and path:` -> `ERROR: test_convert_withdraws_every_inference_of_a_lasso` (24.74s); setting `verdict = False` -> `FAIL: test_convert_withdraws_every_inference_of_a_lasso` (5.26s). |
| `HOOKLOG-TST-2-5` | VERIFIED | Removed `_Parser.error` in `cli.py` -> `rc=1`, `FAIL: test_usage_error_from_the_real_command_line_is_fixed_text` & `test_usage_error_is_fixed_text` (5.33s). (Dropping `parser_class=_Parser` in `add_subparsers` is equivalent: `argparse` defaults `parser_class` to `type(self)`.) |
| `HOOKLOG-TST-2-6` | VERIFIED | Removed `.lower()` on `wanted = session.lower()` in `convert.py:411` -> `rc=1`, `FAIL: test_uppercase_session_matches_lowercase_lines` (5.26s). Removed `.lower()` on `rec["sid"]` (`convert.py:179`) -> `rc=1`, `FAIL: test_lowercase_session_matches_uppercase_lines` (5.22s). |
| `HOOKLOG-TST-2-9` | VERIFIED | Forced `_carries_hook_log_source` in `bridge.py` to return `True` -> `LiveHookLogBridgeTests.test_copilot_live_without_hook_log_source_is_not_refused_by_the_gate` failed with `ERROR ... BridgeError: hook-log spans are accepted only with producer claude-code` (`Ran 1 test in 0.002s / FAILED (errors=1)`). Removing the gate -> `rc=1`, `FAIL: test_hook_log_jsonl_refused_for_copilot_live`. |
| `HOOKLOG-TST-2-10` | VERIFIED | Single-point mutations killed: empty `tool_use_id` accepted (`FAIL: test_unsafe_tool_use_id_keeps_the_span_and_empty_one_drops_the_line`); `safe_text(tuid, 255)` & `safe_text(tuid)` & `if True:` (`ERROR`/`FAIL: test_tool_use_id_256_is_kept_and_257_is_not`); typed trailing `SubagentStop` keeping `agent_type` (`FAIL: test_typed_trailing_stop_loses_its_type_and_is_counted`); `MAX_NAME_CHARS=129` (`FAIL: test_agent_type_119_keeps_its_role_and_120_falls_back`) & `127` (`ERROR: test_tool_name_128_is_kept_and_129_is_not`); dropping both `safe_text(role)` and `len(role)<=MAX_NAME_CHARS` (`FAIL: test_agent_type_119_...`); dropping `safe_text` prefix check, `.lower()`, or `"sk-"` (`FAIL: test_safe_text_rejects_secret_prefixed_values`). |

## Findings

### 1. `LargeInputTime` does not fail on quadratic `withdraw_cyclic_parents` regressions

- **Severity:** Medium. **Blocking:** no (advisory under G1/G2, blocks G3 `CLEAN` verdict)
- **Where:** `observability/tests/test_claude_hook_log.py:1464,1509-1521` and `observability/claude_hook_log/convert.py:360-371` at `20eadf8`
- **Failing scenario:** Removing `elif node in looping: verdict = looping[node]` (`CYC-2`) or caching only `looping[aid]` instead of `for visited in path:` (`CYC-3`) makes `withdraw_cyclic_parents` quadratic $O(V^2)$, yet `LargeInputTime.test_16000_lines_nested_one_agent_per_call_chain` (whose docstring states `LIMIT_S = 10.0` "only has to fail on quadratic work") still passes.
- **Probe:** Mutated `CYC-2` and `CYC-3` in `convert.py`, timed `test_16000_lines_nested_one_agent_per_call_chain` and leaf-first `withdraw_cyclic_parents(8000)`:
- **Output:**

  ```
  orig withdraw_cyclic_parents(8000): fwd=0.0042s, rev=0.0040s
  test_16000_lines_nested_one_agent_per_call_chain (unmutated): 0.550s
  SURVIVED | 13.18s | CYC-2: drop node in looping memoization check (CYC-2 elapsed: 8.367s < 10.0s)
  SURVIVED |  5.45s | CYC-3: cache only looping[aid] instead of all path (CYC-3 leaf-first 8000: 7.289s)
  ```

- **Fix suggestion:** Add a leaf-first chain benchmark calling `convert.withdraw_cyclic_parents` directly (e.g. `n=8_000` or `20_000`) with a tight `< 0.5s` threshold (and tighten `LIMIT_S` on the 16k chain test).

### 2. Five non-equivalent edge-case guards in `convert.py` survive all 220 tests

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:181-184,188,468,470` at `20eadf8`
- **Failing scenario:** (a) Dropping `first["scope"] == "subagent"` (`convert.py:468`) parents `main`-scoped tools that carry a non-null `agent_id` under a subagent; (b) swapping `(p and p["prompt_id"]) or (q and q["prompt_id"])` (`convert.py:470`) lets Post override Pre's `prompt_id`; (c) dropping `and obj.get("prompt_id")` (`181-182`) or `and obj.get("agent_id")` (`183-184`) accepts empty strings instead of `None`/unreadable; (d) dropping `sort_keys=True` (`188`) breaks canonical conflict tiebreaking when key order differs.
- **Probe:** Single-point mutations against `tests.test_claude_hook_log tests.test_agentscope_bridge_live`:
- **Output:**

  ```
  SURVIVED | REM-8: _convert_session drop first[scope] == subagent check
  SURVIVED | REM-9: _convert_session tool turn prefers q over p
  SURVIVED | REM-3: _parse_line empty prompt_id stays '' instead of None
  SURVIVED | agent_id='' mutation across test_claude_hook_log: rc=0
  SURVIVED | REM-5: _parse_line key drop sort_keys=True
  ```

- **Fix suggestion:** Add targeted cases for `main`-scope tool with `agent_id`, mismatched Pre/Post `prompt_id`, empty `prompt_id`/`agent_id`, and differing-key-order same-`ts` conflicts.

### 3. `CliRefusals.test_output_too_large` does not test the `MAX_OUTPUT_BYTES` boundary (`>` vs `>=`)

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/cli.py:130` and `observability/tests/test_claude_hook_log.py:1137-1139` at `20eadf8`
- **Failing scenario:** Mutating `if len(raw) > MAX_OUTPUT_BYTES:` to `>=` survives because `test_output_too_large` patches `MAX_OUTPUT_BYTES = 10` rather than testing exact `len(raw)` vs `len(raw) - 1`.
- **Probe:** Mutated `cli.py:130` `>` to `>=` and ran `tests.test_claude_hook_log tests.test_agentscope_bridge_live`:
- **Output:**

  ```
  SURVIVED |  5.43s | CLI-6: _convert output_too_large >= instead of >
  ```

- **Fix suggestion:** Test `MAX_OUTPUT_BYTES == len(raw)` (accepted, exit 0) and `len(raw) - 1` (refused `output_too_large`, exit 2).

### Summary of parent comparison & mutation sweep

- **Parent (`c722cf1`) check:** Ran all 25 new/changed test targets from `20eadf8` against `_parent`: `FixtureShape.test_counters`, 8/9 `MalformedLines` duration-ignore tests, `LoneSurrogates`, `CliRefusals.test_malformed_lines_are_counted_not_crashes`, `LargeInputTime` (112.9s), `CounterIdentity`, `MissingVersusUnsafeNames`, and 3/6 `BoundaryCaps` failed on `c722cf1` and pass on `20eadf8`. Regression/oracle/pin tests for guards already in `c722cf1` (`LassoCycle`, `SessionFilterCase`, `CliRefusals.test_usage_error_*`, `test_copilot_live_without_hook_log_source_...`, `ByteIdenticalOutput`, `MatcherAgainstNaiveOracle`, `WithdrawAgainstNaiveOracle`, `SafeTextMatchesBridge`) pass on both and kill mutations of their target guards.
- **Mutation sweep (113 single-point mutants on `20eadf8`):** 91 killed, 22 survived (7 real gaps above; **15 equivalent**):
  - `TST-2-5b` (drop `parser_class=_Parser`): `ArgumentParser.add_subparsers` defaults `parser_class` to `type(self)`.
  - `TST-2-10c` (`safe_text(tuid, 257)`), `SUR-9`, `SAFE-1`, `SAFE-4`, `REM-12` (`not value`), `TST-2-10n` (drop `"bearer "`): all already enforced by `SAFE_METADATA_RE` (`{0,255}` after `[A-Za-z0-9]`, `\Z`, no space/`/`/`\`).
  - `TST-2-10i` & `TST-2-10j` (either `len(role)<=MAX_NAME_CHARS` or `safe_text(role)` alone): mutually redundant given `safe_text(atype)` and `"subagent:"` prefix.
  - `BIS-5` (`lo = _first_index(len(call_ts), ...)`): sorted `call_ts` with `window_s >= -jitter_s` keeps `i >= hi` true.
  - `DUR-2`, `DUR-3` (`_is_num` NaN / `+/-inf` checks) & `REM-15` (`min(start_ns, end_ns)`): already enforced by `0 <= value <= MAX_DURATION_MS`.
  - `CNV-7` (drop `break` in `only_call` loop under `count == 1`) & `REM-4` (`""` vs `None` in `subagent_type` via `or "general-purpose"`).
- **Killed guard groups (all mutants killed):** self-call exclusion (`SELF-1..4`), bisect window bounds (`BIS-1..4,6`), duration ignore & bool/bounds/arithmetic (`DUR-1,4..9`, `REM-10`), surrogate `_SURROGATE_RE` bounds & all 6 `_has_surrogate` fields (`SUR-1..8`), all 18 `COUNTER_NAMES` counters (`CNT-1..16`), `bridge.py` Copilot/OTLP/JSONL/mixed/subset checks (`BRG-1..6`), `cli.py` `internal_error` / `output_exists` / `no_spans` / multi-file `MAX_TOTAL_BYTES` (`CLI-1..5,7`), `MAX_SPANS` / `span_id_collision` / `spans.sort` / `first_tool` / `_earliest` / `_rollup` (`CNV-1..6`, `REM-1,2,6,7,11,13,14`).

## Not checked

- Did not mutate `test_claude_hook_log_delivery.py` internals or run the remaining unrelated modules of the full 746-test suite (relying on `HOOKLOG-r3-checks.md`; verified `test_claude_hook_log_delivery` passes `4 tests in 1.933s, OK` in copy).
- Did not re-report settled rows (naive/pre-1970 timestamps, `is_interrupt=1`, epoch `start_ns` clamp).

## Verdict

`NOT CLEAN`
