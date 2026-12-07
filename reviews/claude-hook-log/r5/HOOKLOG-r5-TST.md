# HOOKLOG r5 TST report

- **Reviewer:** tst (Antigravity swarm)
- **Harness and model:** Antigravity (Gemini 4 Neon (High) / gemini-4-neon-high)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Verification of table rows

All probes ran in an isolated `git archive` copy of frozen head `98b4d238e79d204f91c23ba6cebd5a6eab5443a1` at `%TEMP%\HOOKLOG-r5-TST` (`PYTHONPATH=%TEMP%\HOOKLOG-r5-TST\observability`). Loaded modules verified inside the copy: `claude_hook_log\convert.py`, `claude_hook_log\cli.py`, `agentscope_importer\bridge.py`. Baseline on `98b4d23`: `Ran 191 tests in 6.263s | OK (skipped=1)` (`tests.test_claude_hook_log`, `tests.test_claude_hook_log_delivery`, `LiveHookLogBridgeTests`); all 6 new/updated tests from `a58a24a` pass (`Ran 6 tests in 0.006s | OK`).

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-TST-4-1` | NOT FIXED | Mutated `convert.py:508-511` (`agent["turn"] = e["prompt_id"]` when `e` present): `StopWithoutStartTurn` `FAILED (failures=7)`. Mutated `convert.py:511` (`agent["turn"] = None`): `FAILED (failures=1)`. Mutated `convert.py:484` dropping `or key < first_tool[...]`: killed on all 7 `PYTHONHASHSEED`s (`1, 2, 3, 7, 42, 99, 123`; 6-7 failures each); flipping `<` to `>`: killed on all 5 (`1, 2, 3, 7, 42`; 7 failures each). **However**, dropping the `tool_use_id` tie-breaker at `convert.py:484` (`key[0] < first_tool[tl["agent_id"]][0]`): killed on `PYTHONHASHSEED=2, 3, 4, 5, 7, 9` (`FAILED (failures=1)`), **SURVIVED on `PYTHONHASHSEED=1, 6, 8, 10, 42`** (`Ran 3 tests in 0.004s \| OK`), and full 244-test hook-log + bridge-live suite passed on `PYTHONHASHSEED=1` (`Ran 244 tests in 6.352s \| OK (skipped=3)`). |
| `HOOKLOG-TST-4-2` | VERIFIED | Mutated `convert.py:433` `inputs_not_carried += 2`: `FixtureShape.test_counters` and `CounterIdentity.test_inputs_not_carried_is_exact_and_not_part_of_the_identity` both failed (`Ran 2 tests in 0.003s \| FAILED (failures=2)`). Mutated `+= 0`: `FAILED (failures=2)`. Mutated `convert.py:187` `"has_input": obj.get("input") is not None`: `FAILED (failures=1)`. |
| `HOOKLOG-TST-4-3` | VERIFIED | Mutated `convert.py:469` `(q and q["tool_name"]) or (p and p["tool_name"]) or None`: `MissingVersusUnsafeNames.test_the_pre_name_wins_over_the_post_name` failed (`Ran 1 test in 0.001s \| FAILED (failures=1)`). |

## Findings

### 1. `HOOKLOG-TST-4-1` (`tool_use_id` tie-break) survives ~50% of `PYTHONHASHSEED` values

- **Severity:** Medium. **Blocking:** no (blocks G3 cleanliness; `HOOKLOG-TST-4-1` NOT FIXED).
- **Where:** `observability/tests/test_claude_hook_log.py:1820-1832` (covering `observability/claude_hook_log/convert.py:484`) at `98b4d23`
- **Failing scenario:** Drop `tool_use_id` tie-break (`key[0] < first_tool[tl["agent_id"]][0]`) → passes all 244 hook-log + bridge-live tests under `PYTHONHASHSEED` in `{1, 6, 8, 10, 42}` because `convert.py:465` iterates `set(pre) | set(post)` in hash order, not input line order, and `"a"` hashes before `"b"` on ~50% of seeds.
- **Probe:** Mutate `convert.py:484` to `if tl["agent_id"] not in first_tool or key[0] < first_tool[tl["agent_id"]][0]:` and run `StopWithoutStartTurn` across 11 `PYTHONHASHSEED` values, then full hook-log suite on seed `1`.
- **Output:**

  ```
  PYTHONHASHSEED=1:  rc=0 Ran 3 tests in 0.004s | OK
  PYTHONHASHSEED=2:  rc=1 FAIL: test_the_earliest_tool_ties_break_on_tool_use_id
  PYTHONHASHSEED=3:  rc=1 FAIL: test_the_earliest_tool_ties_break_on_tool_use_id
  PYTHONHASHSEED=6:  rc=0 Ran 3 tests in 0.004s | OK
  PYTHONHASHSEED=7:  rc=1 FAIL: test_the_earliest_tool_ties_break_on_tool_use_id
  PYTHONHASHSEED=8:  rc=0 Ran 3 tests in 0.004s | OK
  PYTHONHASHSEED=10: rc=0 Ran 3 tests in 0.004s | OK
  PYTHONHASHSEED=42: rc=0 Ran 3 tests in 0.004s | OK
  FULL suite (seed=1): rc=0 Ran 244 tests in 6.352s | OK (skipped=3)
  ```

- **Fix suggestion:** Test multiple same-timestamp tool IDs across several prefixes (as in `test_the_stop_takes_the_turn_of_its_earliest_tool_not_its_own`) so the lexicographically smallest ID cannot hash first in every subtest.

### 2. Shared-decode drift (`errors="ignore"`) in `bridge.py` survives all tests and enables Copilot gate bypass

- **Severity:** Medium. **Blocking:** no (blocks G3 cleanliness).
- **Where:** `observability/agentscope_importer/bridge.py:1028,1114,1938` at `98b4d23`
- **Failing scenario:** Mutating `_parse_source_snapshot` (`bridge.py:1114`) from `_decode_jsonl_snapshot(raw)` to `raw.decode("utf-8", errors="ignore")` passes all 244 tests, yet lets a JSONL span with `"observation.source":"hook-\xfflog"` bypass `_carries_hook_log_source` (`False`, sees `hook-\ufffdlog`), parse as `"hook-log"`, write to the Fleet ledger (`imports=1`), and enter `_deliver_document` under `producer="copilot"`. Mutating `bridge.py:1028` or `bridge.py:1938` to `errors="ignore"` also survives all 244 tests.
- **Probe:** Replace `text = _decode_jsonl_snapshot(raw)` at `bridge.py:1114` with `text = raw.decode("utf-8", errors="ignore")`; run all 244 tests, then deliver a synthetic JSONL span with `b"hook-\xfflog"` under `producer="copilot", live=True`.
- **Output:**

  ```
  SURVIVED [bridge] br-parse-shared-decode: Ran 244 tests in 6.444s | OK (skipped=3)
  SURVIVED [bridge] br-decode-ignore:       Ran 244 tests in 6.481s | OK (skipped=3)
  SURVIVED [bridge] br-carries-ignore:      Ran 244 tests in 6.393s | OK (skipped=3)
  UNMUTATED: carries_hook_log: False | deliver raised: BridgeError unsafe or malformed metadata in span | imports=0
  MUTATED (parse=ignore): carries_hook_log: False | parsed kind: jsonl span source: hook-log | imports=1
  ```

- **Fix suggestion:** Add a `LiveHookLogBridgeTests` test feeding a JSONL span with `"observation.source": b"hook-\xfflog"` under `copilot` live (asserting refusal + 0 imports) and verifying `_decode_jsonl_snapshot` uses `errors="replace"` (not `ignore`).

### 3. Cancelled turn span `error.type = "Cancelled"` is unpinned

- **Severity:** Low. **Blocking:** no.
- **Where:** `observability/claude_hook_log/convert.py:669-670` at `98b4d23`
- **Failing scenario:** Removing `elif status == "cancelled": a["error.type"] = "Cancelled"` drops `error.type` on cancelled turn spans (`None` instead of `"Cancelled"`), while all 244 tests pass (`Status.test_rollup_rules` checks `status` only, and no fixture turn rolls up to `cancelled`).
- **Probe:** Replace `elif status == "cancelled":` with `elif False:` at `convert.py:669`; run all 244 tests and convert a single interrupt line.
- **Output:**

  ```
  SURVIVED [turn-attr] turn-error-type-cancelled: Ran 244 tests in 6.305s | OK (skipped=3)
  UNMUTATED: turn status: cancelled error.type: Cancelled
  MUTATED:   turn status: cancelled error.type: None
  ```

- **Fix suggestion:** Assert `turn(...)["attributes"]["error.type"] == "Cancelled"` in `Status.test_rollup_rules`.

### 4. Turn-order `first_ts` (`min` vs `max`) and same-timestamp turn ordinal tie-break are unpinned

- **Severity:** Low. **Blocking:** no.
- **Where:** `observability/claude_hook_log/convert.py:474,554` at `98b4d23`
- **Failing scenario:** (a) Changing `min` to `max` at `convert.py:474` swaps turn ordinals (`p1`→`"2"`, `p2`→`"1"`) when turn `p1`'s tool starts earlier (`t=1`) but ends later (`t=20`) than `p2`'s (`t=5..6`). (b) Dropping `, p` at `convert.py:554` (`key=lambda p: turn_first[p]`) makes same-timestamp turn ordinals depend on `PYTHONHASHSEED`. Both survive all 244 tests.
- **Probe:** Mutate `convert.py:474` (`min`→`max`) and `convert.py:554` (`(turn_first[p], p)`→`turn_first[p]`) separately; run all 244 tests and synthetic 2-turn probes.
- **Output:**

  ```
  SURVIVED [turn-attr] turn-first-ts-max:   Ran 244 tests in 6.656s | OK (skipped=3)
  UNMUTATED: p1_tid: 1 p2_tid: 2  |  MUTATED: p1_tid: 2 p2_tid: 1
  SURVIVED [turn-attr] turn-named-tiebreak: Ran 244 tests in 6.792s | OK (skipped=3)
  MUTATED across seeds: {1: 'pA_tid: 2 pB_tid: 1', 2: 'pA_tid: 1 pB_tid: 2'}
  ```

- **Fix suggestion:** Add tests with an overlapping earlier-start/later-end tool across two turns and two turns sharing an identical first timestamp (tested across multiple ID pairs).

### 5. `min(start_ns, end_ns)` tool-span clamp and Pre-over-Post `scope`/`agent_id` precedence are unpinned

- **Severity:** Low. **Blocking:** no.
- **Where:** `observability/claude_hook_log/convert.py:605,467` at `98b4d23`
- **Failing scenario:** (a) Dropping `min(start_ns, end_ns)` at `convert.py:605` (distinct from the settled epoch `max(0, ...)` clamp) emits `startTimeUnixNano > endTimeUnixNano` (`-3s`) when Post lacks `duration_ms` and Pre's async hook timestamp is after Post's. (b) Flipping `first = p or q` to `first = q or p` at `convert.py:467` changes subagent attribution if Pre and Post disagree on `scope`/`agent_id`. Both survive all 244 tests.
- **Probe:** Mutate `convert.py:605` to `start_ns = max(0, start_ns)` and `convert.py:467` to `first = q or p`; run all 244 tests and an out-of-order Pre/Post-without-duration pair.
- **Output:**

  ```
  SURVIVED [duration]  dur-8:             Ran 244 tests in 6.648s | OK (skipped=3)
  UNMUTATED: start<=end: True  end-start_ns: 0  |  MUTATED: start<=end: False  end-start_ns: -3000000000
  SURVIVED [turn-attr] turn-first-q-or-p: Ran 244 tests in 6.411s | OK (skipped=3)
  ```

- **Fix suggestion:** Add a Pre-later-than-Post no-duration test asserting `startTimeUnixNano <= endTimeUnixNano`, and a Pre/Post `scope` disagreement test if Pre precedence is contractual.

### Full mutation sweep summary (120 single-guard mutants)

107/120 killed across all TST acceptance areas: self-call exclusion (5/5 killed), cycle guard incl. `node in on_path` and memo `node in looping` / `looping[visited]` (6/6 killed; memo mutants caught by `WithdrawCyclicParentsTime` in 13.7-14.2s), duration ignore rule (7/8 killed; `dur-8` above), surrogate check incl. all 6 fields and bounds (9/9 killed), all 18 counter increments (18/18 killed), bisect window bounds (4/5 killed), turn attribution & misc convert guards (24/29 killed), bridge Copilot refusal & live gate (12/16 killed), `internal_error` (3/3 killed), no-echo parser (2/3 killed), output/input/span caps & CLI refusals (12/12 killed), `safe_text` (4/5 killed).

**Equivalent survivors (5, not findings):**
- `convert.py:235` `_first_index(len(call_ts), ...)` vs `hi` (settled: for `i >= hi`, `call_ts[i] > s_ts + jitter_s >= s_ts - window_s`, so predicate is already true).
- `bridge.py:1897` allowing `"jsonl"` past `source_kind != "spans"` (settled: JSONL `parsed` is a 2-tuple, rejected at `isinstance(span, dict)`).
- `cli.py:142` omitting `parser_class=_Parser` on `add_subparsers` (settled: `argparse` inherits `type(self)`).
- `convert.py:205` dropping `and inp["subagent_type"]`: equivalent because `input_subagent_type` is only read via `p.get("subagent_type") or "general-purpose"` (`convert.py:264,305`), where `""` and `None` behave identically.
- `convert.py:113` dropping `ABSOLUTE_PATH_RE.search(value)`: equivalent because every match contains `/` or `\`, which `SAFE_METADATA_RE` (`convert.py:34`) already rejects.

## Not checked

- Full 766-test suite (excluded per packet; checks file is facts).
- Settled declined Low items (`ts_ns < 0`, naive timestamps, `is_interrupt=1`, `max(0, ...)` epoch clamp, redundant expressions at `convert.py:494,666`) and already-explained equivalent mutants in `_is_num` and `safe_text` surrogate loop were not re-reported.
- `HookLogRealImport` skipped in mutation subprocesses because `AGENTSCOPE_SRC` was not set in the isolated mutation env (covered in the checks file).

## Verdict

`NOT CLEAN`
