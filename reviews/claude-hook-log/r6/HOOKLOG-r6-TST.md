# HOOKLOG r6 TST report

- **Reviewer:** TST lens worker, round 6 (G3, past the cap)
- **Harness and model:** Claude Code subagent, Claude Sonnet 5.5 (claude-sonnet-5-5)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (this report is the only file written; all probes ran in a copy)
- **Independence:** `same model, fresh context`

## Setup (proof of source under test)

- Copy: `git archive 5a230b0` extracted to `%TEMP%\HOOKLOG-r6-TST` (HEAD is `788c132`; `git diff --name-only 5a230b0..HEAD` lists only the two r6 packet and checks files). Five worker copies of `observability/` (`w1`..`w5`) ran mutants in parallel (one mutant at a time per copy, file hash re-checked after every restore); `w6` was for my own probes.
- Loaded from the copy: `claude_hook_log\convert.py` and `agentscope_importer\bridge.py` resolved under `%TEMP%\HOOKLOG-r6-TST\...`; `PYTHONPATH` = the copy's `observability`; `AGENTSCOPE_SRC=C:/Users/kbaue/Claude Code/agentscope`.
- Unmutated baseline in every worker copy: `python -B -m unittest tests.test_claude_hook_log tests.test_claude_hook_log_delivery tests.test_agentscope_bridge_live` -> `Ran 248 tests ... OK` (five copies, run together).
- 245 mutants (text replacement, mutants never stacked), each run with `-f` over those three modules. Mutants that can depend on set or dict order ran under `PYTHONHASHSEED` 0..9, others under 0. No AgentScope server was started; no network use.
- Note: the source files use CRLF line endings; the harness converts the multi-line patterns.

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-TST-4-1` | VERIFIED | Mutants on `convert.py:484`: E1 `key[0] < first_tool[..][0]` (ties keep the first tool the set yields), E2 `key[0] <=` (ties keep the last), E3 `key >` (latest), E5 `if True or key <` (last yielded wins). Full three-module run under `PYTHONHASHSEED` 0..9: every mutant `KILLED` on all 10 seeds, by `StopWithoutStartTurn.test_the_earliest_tool_tie_breaks_for_every_agent_whatever_the_set_order`. That test alone, 40 seeds: `E1 FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF`, `E2` and `E5` identical (40/40 fail). My own input (24 stop-without-Start agents, three tools tied at one instant, smallest `tool_use_id` on `pB`): pristine `agents_on_wrong_turn 0 of 24` on seeds 0..11; E1 wrong on 13..19 of 24 on every seed 0..39 (`seeds with no wrong agent: []`), E2 10..20 of 24 on every seed, E3 24 of 24. Mutant E4 (`key=(first_ts, "")`) is not a tie-break-only change: it crashes (`tools[""]` KeyError) and was killed by `test_16000_lines_distinct_agent_and_agent_call_per_line`. |
| `HOOKLOG-TST-5-1` | VERIFIED | R5 (gate decodes `errors="ignore"`), R6 (JSONL parse `errors="ignore"`), R7 (helper `_decode_jsonl_snapshot` `errors="ignore"`): all `KILLED`. Failing tests with `test_agentscope_bridge_live` run without `-f`: R5 and R6 fail `test_an_invalid_byte_inside_the_source_value_is_not_read_as_hook_log` and `test_the_gate_and_the_parse_agree_on_every_byte_variant`; R7 fails those two plus `test_the_helper_keeps_a_replacement_character_for_an_invalid_byte`. Extra helper mutants also killed: `errors="strict"`, `latin-1`, `surrogateescape`. My own input (6 byte variants, gate vs the real JSONL parse with validation stubbed): pristine `AGREE` on all 6 (helper gives `'a\ufffdb'`); R5 `DISAGREE` on 3 (bad byte inside the source value, splitting the key, trailing `\xc3`); R6 `DISAGREE` on the same 3 (gate False, parse True); R7 agrees (both sides ignore the byte, helper returns `'ab'`), so only the helper test kills R7. |

## Mutation summary

245 mutants: **204 killed, 41 survived** (18 equivalent plus 1 no-op control; 12 already declared; 10 new, each in a finding below). No mutant needed a timeout to die.

Guards covered and killed (name, mutants, first killing test): self-call exclusion (S1-S10, e.g. `test_stress_fixture_exercises_every_parent_outcome`); decision block (D1, D3-D6); cycle guard incl. the `on_path` check (Y1, Y11) and the memo (Y2 `test_16000_lines_nested_one_agent_per_call_chain`, Y6), Y4, Y5, Y7, Y8, Y10; duration ignore rule (U1-U10, U12, U13, U18; `test_duration_bounds_are_inclusive_and_absent_is_fine`); surrogate check, every argument and both range ends (G0-G10); every counter increment with `+= 0` and `+= 2` (N-*), `lines_used` terms, the `conflicting_duplicates` formula, parent counters; bisect bounds (W1-W4, W6, W13, W14, W5 windows; `test_inclusive_edges_on_the_float_grid_agree`); turn attribution incl. stop-without-Start (T4a, T4b, T4c, T4d, T4e, T5, T6, T7) and Pre/Post precedence for turn and name (T1, T2); output cap and input cap boundaries (L1, L1b, L2, L3, L13, L13b), `internal_error` (L4, L4b), no-echo parser (L5, L5b, L5c), output-exists checks (L6, L6b), temp cleanup (L10), `no_spans` (L7, L16), `too_many_spans` (L17, T43, T44), copilot refusal (R1, R3, R4b, R4c, R8-R11, R13, R16, R18) incl. the shared decode (R5-R7).

### Equivalent survivors (reason)

| Mutant | Why equivalent |
|---|---|
| D2 `starts_matching(..) == 1` -> `<= 1` | `only_call[aid]` is by construction a candidate of this Start, so its Start count is at least 1. |
| Y13 `label == "parent-inferred"` -> `!= "parent-unmatched"` | An ambiguous agent maps to `tuid None`; `call_caller.get(None)` is `None`, the same as an absent agent. |
| D7 `count == 1` -> `>= 1` | `only_call` is read only when `cand_count == 1`. |
| W12 `_first_index(hi, ..)` -> `len(call_ts)` | Packet: explained. |
| W15, W16 (drop `sorted()` for `calls` / `start_list`; 10 seeds each, all pass) | `match_subagent_parents` reads Starts and calls only through counts and ts-sorted lists; order of the input lists cannot change a result. |
| N-uuid-anchor (`\Z` dropped from `UUID_RE`) | `UUID_RE.fullmatch` already anchors. |
| T32 (drop `safe_text(role)`) and T33 (drop `len(role) <= MAX`) | Each is implied by the other plus `safe_text(atype)`: `safe_text(role)` has the same 128 limit, and the `subagent:` prefix cannot create an email, secret or path match. Removing only one changes nothing (removing `safe_text(atype)` is not equivalent, see finding 5). |
| T35 (drop `atype and`) | `safe_text("")` is already false. |
| T38 `safe_text(tuid, 257)` | `SAFE_METADATA_RE` caps length at 256 (T37, 255, is killed). |
| T40 `ord(c) < 32` -> `<= 32`, T41 (drop the 127 test) | Space and DEL are not in `SAFE_METADATA_RE`. Same shape as the packet's surrogate-loop mutant. |
| T42 `name is None` -> `not name` | `name = ... or None` already turns `""` into `None`. |
| L9 (`os.fsync` -> `pass`) | Durability only; not observable in a test. |
| L11 (`moved = False`) | The `finally` then removes a temp path that `os.replace` already moved; `_remove_quietly` swallows the error. |
| R4 (`!= "claude-code"` -> `== "copilot"`) | Live delivery refuses any producer other than `copilot` and `claude-code` before the gate (`bridge.py` live branch), so inside the gate the two are the same. |
| N-ts-overflow (`except OverflowError` -> other) | Dead branch: `fromisoformat` limits years to 1..9999 and an aware subtraction stays far inside `timedelta` range. I built `0001-01-01T00:00:00+14:00` and `9999-12-31T23:59:59.999999-23:59`; neither reaches it (probe output identical for mutant and original). |
| W11 | A no-op control mutant (`+ 0`), survived as it must. |

### Declared survivors (not re-reported)

U14, U15, U16, U17 (tool-span start clamp, F-3 TST-5-4); T3 (`first = q or p`, Pre-over-Post `scope`/`agent_id`, F-3 TST-5-4); T8b, T8c (same-instant turn ordinal, F-3 TST-5-3); T16 (cancelled turn `error.type`, F-3 TST-5-2); T13b (`is_interrupt=1`, declined Low); N-ts-neg (epoch `ts_ns <= 0`) and N-ts-naive (naive timestamps) (declined Low); T12 (empty `unknown` turn span, HOOKLOG-HON-3-4, status of that span unpinned). T8b and W16 ran under 10 seeds, all pass.

## Findings

### 1. The live gate's blank-line skip is not pinned: a hook-log record after a blank line passes a mutated gate into the import

- **Severity:** Medium. **Blocking:** no (Medium counts against CLEAN in G3)
- **Where:** `observability/agentscope_importer/bridge.py:1945` (`if not line: continue` in `_carries_hook_log_source`) at `5a230b0`
- **Failing scenario:** mutant R14 changes `continue` to `break` on that line. A live Copilot delivery of `<copilot span line>\n\n<hook-log span line>\n<hook-log span line>` is then accepted and imported instead of refused. The guard test set (`test_gate_and_the_parse_agree_on_every_byte_variant`, the CRLF test, the byte tests) has no blank-line case, so all 248 tests pass.
- **Probe:** mutant R14 on a copy; `deliver_snapshot(conn, raw, "copilot", ..., live=True)` with `_deliver_document` patched, five inputs (`probeGate.py`).
- **Output:**
  ```
  == pristine
  A: blank line before hook-log line     gate=True   deliver(copilot,live)=BridgeError: hook-log spans are accepted only with producer claude-code
  == R14  (if not line: break)
  A: blank line before hook-log line     gate=False  deliver(copilot,live)=ACCEPTED sends=2 imports=1
  E: whitespace-only line before hook-log line   gate=True   (refused)
  full suite, mutant R14: Ran 248 tests ... OK   (SURVIVED)
  ```
- **Fix suggestion:** add a case with a blank line (and a whitespace-only line) before and between hook-log lines to the gate/parse agreement test.

### 2. Dropping `round` in the tool-span start time is not caught

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:599` at `5a230b0`
- **Failing scenario:** mutant U11 `int(round(d * 1_000_000))` -> `int(d * 1_000_000)` makes `duration_ms=1.005` a span 1004999 ns long instead of 1005000. No test uses a fractional `duration_ms` (grep `duration_ms=<digits>.<digits>` in the hook-log tests: no hits).
- **Probe:** `probeU11.py` pristine vs mutant.
- **Output:**
  ```
  pristine: duration_ms 1.005 -> end-start ns = 1005000
  U11:      duration_ms 1.005 -> end-start ns = 1004999 (exact 1005000)
  full suite, mutant U11: OK (SURVIVED)
  ```
- **Fix suggestion:** one test with `duration_ms=1.005` (also 0.29 and 4.35 are fine).

### 3. The earliest conflicting duplicate is chosen by ts, but no test separates ts order from text order

- **Severity:** Low. **Blocking:** no
- **Where:** `convert.py:377-378` (`_earliest`), key built at `convert.py:188`
- **Failing scenario:** mutant N-earliest-text `min(.., key=r["key"][1])` (compare the sorted-key JSON only, ignore ts) survives. Two `PreToolUse` lines for one `tool_use_id`, the earlier one with the larger text (`tool_name` `Zed` at second 3, `Alpha` at second 8): the original keeps `Zed` (start 1767225603 s), the mutant keeps `Alpha` (start 1767225608 s). Tests only tie-break at one instant (`test_same_ts_tie_break_*`).
- **Probe:** `probeSurv.py` (a).
- **Output:**
  ```
  pristine: (a) kept conflicting Pre -> Zed start_ns 1767225603000000000
  N-earliest-text: (a) kept conflicting Pre -> Alpha start_ns 1767225608000000000
  ```
- **Fix suggestion:** add that two-line case (earlier ts, larger text).

### 4. The earliest-tool choice uses `first_ts = min(Pre, Post)`; `max` is not caught

- **Severity:** Low. **Blocking:** no. Same root as declared F-3 TST-5-3 (turn order), different consumer.
- **Where:** `convert.py:474` (used at `:483` and by `touch` at `:547`)
- **Failing scenario:** mutant T28 (`max`) survives. A stop-without-Start agent with tool X (Pre second 1, Post second 20, prompt `p1`) and tool Y (Pre 5, Post 6, prompt `p2`): the original lands the agent on `p1`, the mutant on `p2`.
- **Probe:** `probeSurv.py` (b).
- **Output:**
  ```
  pristine: (b) stop-without-Start agent lands in turn p1
  T28:      (b) stop-without-Start agent lands in turn p2
  ```
- **Fix suggestion:** add that agent (a tool whose Post is later than another tool's Pre and Post).

### 5. `safe_text(atype)` is not tested on its own

- **Severity:** Low. **Blocking:** no (overlaps SEC, which owns controls)
- **Where:** `convert.py:494` at `5a230b0`
- **Failing scenario:** mutant T34 (drop `safe_text(atype)`, keep `safe_text(role)` and the length test) survives. `agent_type` values that fail `safe_text` but whose `subagent:` role would pass (`_x`, `-lead`, `sk-abc12345`) are then carried as roles instead of falling back to `subagent` and counting `role_fallbacks`.
- **Probe:** `probeSurv.py` (c).
- **Output:**
  ```
  pristine: agent_type 'sk-abc12345' -> agent.role subagent role_fallbacks 1
  T34:      agent_type 'sk-abc12345' -> agent.role subagent:sk-abc12345 role_fallbacks 0
  ```
- **Fix suggestion:** a test with agent types `_x` and `sk-abc12345` expecting the fallback and `role_fallbacks == 1`.

### 6. Nothing pins that the producer gate applies to live deliveries only

- **Severity:** Low. **Blocking:** no
- **Where:** `bridge.py:2026` at `5a230b0`
- **Failing scenario:** mutant R2 (drop `live and`) survives. `deliver_snapshot(..., "copilot", synthetic_only=True)` with hook-log spans is accepted today (`mode=synthetic sends=1`); the mutant refuses it. The docstring scopes the gate to live; no test says which behaviour is intended for synthetic.
- **Probe:** `probeR2.py`.
- **Output:**
  ```
  pristine: producer=copilot hook-log {'synthetic_only': True} -> ACCEPTED mode=synthetic sends=1
  R2:       producer=copilot hook-log {'synthetic_only': True} -> REFUSED: hook-log spans are accepted only with producer claude-code
  ```
- **Fix suggestion:** one test for the synthetic-only case in whichever direction is intended.

### 7. A deeply nested JSON line (the `RecursionError` catch in the converter) is not tested

- **Severity:** Low. **Blocking:** no
- **Where:** `convert.py:157` at `5a230b0`
- **Failing scenario:** mutant N-recursion (`except ValueError`) survives. A 200000-`[` line plus a good line: original counts it unreadable (`ok unreadable=1 spans=2`), mutant raises `RecursionError` from `convert_lines`, and the CLI prints `{"error": "internal_error"}` with exit 2 instead of converting.
- **Probe:** `probeParse.py`.
- **Output:**
  ```
  pristine:     cli convert deeply nested line + good line -> rc 0 {"conflicting_duplicates": 0, ...
  N-recursion:  deeply nested line + good line -> RAISES RecursionError
                cli convert deeply nested line + good line -> rc 2 {"error": "internal_error"}
  ```
- **Fix suggestion:** one test with a 200000-`[` line, expecting `lines_unreadable == 1`.

### 8. An input path that opens but cannot be read (for example a directory) is not tested

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/cli.py:71` at `5a230b0`
- **Failing scenario:** mutant L20 (`except FileNotFoundError`) survives: only a missing file is tested. A directory as input: original `{"error": "input_unreadable"}`, mutant `{"error": "internal_error"}`, both exit 2.
- **Probe:** `probeParse.py`.
- **Output:**
  ```
  pristine: cli convert <directory as input> -> rc 2 {"error": "input_unreadable"}
  L20:      cli convert <directory as input> -> rc 2 {"error": "internal_error"}
  ```
- **Fix suggestion:** one test with a directory as an input path.

### 9. The gate's "never raises on malformed input" promise is not tested for nested JSON

- **Severity:** Info. **Blocking:** no
- **Where:** `bridge.py:1942, 1949` at `5a230b0`
- **Failing scenario:** mutants R12 and R15 (`except ValueError` only) survive. The gate then raises `RecursionError` for a deeply nested document (`gate=RAISES RecursionError`), contradicting its docstring; the delivery still refuses (`BridgeError: source snapshot could not be safely validated`), so no outcome changes.
- **Probe:** `probeGate.py` cases C and D.
- **Output:**
  ```
  pristine: D: deeply nested document alone   gate=False  deliver=BridgeError: source snapshot could not be safely validated
  R12:      D: ...                            gate=RAISES RecursionError  deliver=BridgeError: source snapshot could not be safely validated
  ```
- **Fix suggestion:** one gate test with `b"[" * 200000`.

## Not checked

- Mutants of code outside the changed hook-log files (the rest of `bridge.py`, `claude_code_plugin`), and of the test helpers themselves.
- The three full test modules were not run on other platforms or Python versions (only Python 3.12 on Windows, ARM64).
- Mutants that combine two edits (by instruction, one at a time).
- N-ts-overflow is argued unreachable from the datetime range plus two built inputs, not proved by exhaustion.
- No AgentScope server was needed; the real-import tests inside the three modules ran as part of every mutant run.

## Verdict

`NOT CLEAN` (one Medium: finding 1; eight Low; one Info). No blocking finding. Rows `HOOKLOG-TST-4-1` and `HOOKLOG-TST-5-1` are VERIFIED.
