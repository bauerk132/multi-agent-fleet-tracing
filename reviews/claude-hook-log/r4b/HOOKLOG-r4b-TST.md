# HOOKLOG r4b TST report

- **Reviewer:** tst (Antigravity swarm worker)
- **Harness and model:** Antigravity swarm, Gemini 4 Hydrogen (High) (gemini-4-hydrogen-high)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (only wrote this report file)
- **Independence:** `other vendor`

Baseline in isolated copy `%TEMP%\HOOKLOG-r4b-TST` (from frozen head `bcaaf9d94b941314338adfd197b4bb208d4520a7`; `PYTHONPATH=%TEMP%\HOOKLOG-r4b-TST\observability`, `AGENTSCOPE_SRC=C:/Users/kbaue/Claude Code/agentscope`):
- Loaded modules verified under copy: `...\HOOKLOG-r4b-TST\observability\claude_hook_log\convert.py`, `cli.py`, `agentscope_importer\bridge.py`, `tests\test_claude_hook_log.py`.
- `python -B -m unittest tests.test_claude_hook_log tests.test_claude_hook_log_delivery tests.test_agentscope_bridge_live` -> `Ran 239 tests in 7.389s` (`OK`).

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-TST-3-2` | VERIFIED | Mutated `convert.py:360-361` in copy (`elif node in looping:` -> `elif False:`, and second variant caching only `looping[aid]`), ran targeted suite: `[KILLED] TST-3-2a_drop_memo_lookup (25.02s) -> TIMEOUT`, `[KILLED] TST-3-2b_cache_only_aid_no_memo (25.02s) -> TIMEOUT` (`WithdrawCyclicParentsTime.test_leaf_first_chain_is_walked_once`, `LIMIT_S=1.0`). |
| `HOOKLOG-TST-3-6` | VERIFIED | Mutated each of the 5 `convert.py` guards one at a time: `[KILLED] TST-3-6a_scope_subagent_guard -> FAIL: GuardPins.test_main_scope_tool_with_agent_id_stays_under_its_turn`; `[KILLED] TST-3-6b_pre_over_post_prompt_id -> ERROR: GuardPins.test_pre_and_post_with_different_prompt_ids_take_the_pres_turn`; `[KILLED] TST-3-6c_empty_prompt_id -> ERROR: GuardPins.test_empty_string_prompt_id_is_a_null_prompt`; `[KILLED] TST-3-6d_empty_agent_id -> FAIL: GuardPins.test_empty_string_agent_id_is_unreadable_for_start_and_stop`; `[KILLED] TST-3-6e_sort_keys_true -> FAIL: GuardPins.test_same_ts_tie_break_ignores_key_order`. |
| `HOOKLOG-TST-3-7` | VERIFIED | Mutated `cli.py:130` `>` to `>=`: `[KILLED] TST-3-7_output_cap_ge (7.58s) -> FAIL: CliRefusals.test_output_cap_boundary_exactly_at_the_cap_is_written` (and `if False:` killed by `test_output_cap_boundary_one_byte_over_the_cap_is_refused`). |

Additional `4d8107b..bcaaf9d` checks: running `4d8107b`'s `bridge.py` against `bcaaf9d` tests failed 4/4 new `HOOKLOG-SEC-3-1` invalid-byte refusal tests (`[4d8107b bridge.py] rc=1 (6.89s) fails=4`); mutating `MAX_SPANS` (`10_001`) and `MAX_OUTPUT_BYTES` (`+1`) killed `CapsMatchContract`; mutating `bridge.py:1841` (`already_imported=False`) and `bridge.py:2134` (`overall="already_imported"`) killed `HookLogRedelivery.test_redelivery_marks_every_item_already_imported`.

## Full-scope mutation summary

110 single-mutant / parent-code runs across self-call exclusion, cycle guard (`caller in seen` / `on_path` / memo), duration ignore rule, surrogate check, all 18 counters + `spans_written` (both `0` and `2x`), bisect window bounds, copilot refusal & `_decode_jsonl_snapshot` / live gate, `internal_error`, no-echo parser, output/input/span caps, and `convert.py` pairing/turn attribution: **100 killed, 10 survived** (6 equivalent, 4 non-equivalent).

Equivalent survivors (6):
- `dur_nan_allowed` (`convert.py:129`, drop `value == value`) and `dur_inf_allowed` (`convert.py:130`, drop `inf`/`-inf` check): `_is_num` is only called by `_duration_ok` (`convert.py:135`), where `0 <= value <= MAX_DURATION_MS` already returns `False` for `NaN` and `±inf`.
- `surr_safe_text_check` (`convert.py:109`, drop surrogate loop in `safe_text`): `SAFE_METADATA_RE` (`convert.py:34`) already rejects every non-ASCII code point including surrogates.
- `bisect_calls_lo_search_len` (`convert.py:235`, `_first_index(len(call_ts), ...)` vs `hi`): for `window_s >= 0, jitter_s >= 0`, every `i >= hi` satisfies `s_ts - call_ts[i] < -jitter_s <= window_s`, so `_first_index` returns the identical `lo <= hi`.
- `cli_subparser_drop_parser_class` (`cli.py:142`, drop `parser_class=_Parser`): `ArgumentParser.add_subparsers` defaults `_parser_class` to `type(self)` (`_Parser`), verified (`subparser_class_is_Sub: True`).
- `bridge_live_cc_allow_jsonl` (`bridge.py:1897`, allow `"jsonl"` past `source_kind != "spans"`): `_parse_source_snapshot` returns `parsed = (spans, unreadable_lines)` (a 2-tuple) for `"jsonl"`, so `_check_live_claude_code_spans` still raises `BridgeError` at `isinstance(attributes, dict)` (equivalent refusal on `deliver_snapshot`, only altering the error text if valid flat hook-log JSONL were passed).

## Findings

### 1. Trailing-stop earliest-tool turn attribution and earliest-tool selection have zero test coverage

- **Severity:** Medium. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:484, 508-511` at `bcaaf9d` (`observability/tests/test_claude_hook_log.py`)
- **Failing scenario:** A trailing `SubagentStop` (no `SubagentStart`) whose `prompt_id` differs from its tool calls' turn, or a startless subagent with >= 2 tools on different turns/timestamps, would attach to the wrong turn span without failing any test.
- **Probe:** Mutated `convert.py:508-511` (`agent["turn"] = e["prompt_id"] if e is not None else tools[own_first[1]]["turn"]`) and separately `convert.py:484` (dropped `or key < first_tool[tl["agent_id"]]`), then ran the 3 hook-log test modules.
- **Output:**

  ```
  [SURVIVED] convert_trailing_stop_turn_ignore_own_first (6.88s)
  [SURVIVED] convert_first_tool_drop_min_key (6.93s)
  ```

- **Fix suggestion:** Add a test in `test_claude_hook_log.py` with a trailing `SubagentStop` on `prompt_id="p2"` and two subagent tool calls on `p1` (earliest) and `p2` (later), asserting `parentSpanId` is turn `p1`.

### 2. `inputs_not_carried` exact count is never asserted; double-counting survives all tests

- **Severity:** Medium. **Blocking:** no
- **Where:** `observability/tests/test_claude_hook_log.py:108, 1762-1765` (`observability/claude_hook_log/convert.py:433`) at `bcaaf9d`
- **Failing scenario:** `FixtureShape.test_counters` checks only `assertGreater(c["inputs_not_carried"], 0)` while pinning exact values on the other 17 counters, and `CounterIdentity.test_field_level_counters_are_not_part_of_the_identity` omits `inputs_not_carried`; double-counting `inputs_not_carried` passes the entire suite.
- **Probe:** Mutated `convert.py:433` `counters["inputs_not_carried"] += 1` to `+= 2` and ran the 3 hook-log test modules.
- **Output:**

  ```
  [SURVIVED] ctr_inputs_not_carried_2 (8.04s)
  ```

- **Fix suggestion:** Pin the exact `inputs_not_carried` count in `FixtureShape.test_counters` and `CounterIdentity.test_field_level_counters_are_not_part_of_the_identity`.

### 3. Pre-over-Post `tool_name` precedence is unpinned

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:469` at `bcaaf9d` (`observability/claude_hook_log/README.md:75`)
- **Failing scenario:** If Pre and Post for the same `tool_use_id` carry different non-empty `tool_name`s, flipping `p` before `q` to `q` before `p` survives all tests (`README.md:75` specifies Pre's name takes precedence).
- **Probe:** Mutated `convert.py:469` to `(q and q["tool_name"]) or (p and p["tool_name"]) or None` and ran the 3 hook-log test modules.
- **Output:**

  ```
  [SURVIVED] convert_pre_over_post_tool_name (7.06s)
  ```

- **Fix suggestion:** Add a test with distinct non-null `tool_name` values on Pre and Post asserting Pre's `tool_name` wins.

## Not checked

- Other non-hook-log test modules in `observability/tests/` (only the 3 hook-log modules were run per the checks-file rule).
- Settled Low rows in the round 4 packet (`ts_ns < 0`, naive `ts`, `is_interrupt=1`, epoch `start_ns` clamp, redundant expressions at `convert.py:494, 666`) were excluded per packet instructions.

## Verdict

`NOT CLEAN` (0 blocking, 2 Medium, 1 Low).
