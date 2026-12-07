# HOOKLOG r6b TST report

- **Reviewer:** TST lens worker, HOOKLOG r6b
- **Harness and model:** Claude Code subagent, Claude Sonnet 5.5 (claude-sonnet-5-5)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (one new file, this report; all mutation in a `git archive ed0bbc1` copy under `%TEMP%`)
- **Independence:** `same model, fresh context`

Repo HEAD was `cc6d461`; `git diff --name-only ed0bbc1..HEAD` listed only the two r6b review files, so the frozen head `ed0bbc1` applies.

## Setup and proof of source

```
PYTHONPATH=<copy>\observability  AGENTSCOPE_SRC=C:/Users/kbaue/Claude Code/agentscope
agentscope_importer.bridge -> C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r6b-TST\observability\agentscope_importer\bridge.py
claude_hook_log            -> C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r6b-TST\observability\claude_hook_log\__init__.py
python -B -m unittest tests.test_agentscope_bridge tests.test_agentscope_bridge_live tests.test_claude_hook_log_delivery
Ran 129 tests in 3.812s   OK        (unmutated baseline, no skips)
```

No AgentScope server was needed or started. Mutants were applied to the copy's `bridge.py` by a script
(one change at a time, each run, then restored). After the run the copy's `bridge.py` matched
`git show ed0bbc1:...bridge.py` byte for byte once CR is stripped (sha256 `7e515fde...` both).
Harness: `mut.py` in the session scratchpad (not part of the repo).

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-TST-6-1` | VERIFIED | Mutant R14a, gate `continue` to `break` at `bridge.py:1964`: `FAILED (failures=7)`, `FAIL: test_hook_log_line_after_a_blank_line_refused_for_copilot_live blank='empty line'` (also whitespace-only, CRLF, several blank lines). Mutant R14b, same change in `_parse_source_snapshot` (`bridge.py:1120`): `FAILED (failures=3)`, `FAIL: test_the_gate_and_the_parse_agree_on_every_byte_variant case='blank line between another source and hook-log'` (also the whitespace-only and CRLF cases). Both killed. The r6 survivor is gone. The tests-only fix passes against the unchanged code, as expected. |

## Mutation results (fix round 6 code and the TST-6-1 lines)

42 mutants: 31 killed, 8 survived and judged not equivalent, 3 equivalent. Each run was the three modules named in the packet.

Killed (31): R14a, R14b; V1 (drop bool exclusion), V2 (drop numeric type check), V3 (`not timeout > 0` to `timeout < 0`), V4 (to `not timeout >= 0`), V5 (to `timeout <= 0`, NaN passes), V6 (drop inf check), V7 (inf check to `-inf`), V9 (error text loses "timeout"), V11 (validation removed); D1 (default 10), D2 (default 3), D4 (literal 5 in `opener.open`), D5 (timeout kwarg dropped); F1 (floor 29), F2 (floor 31), F3 (slope /32768), F4 (slope /131072), F6 (cap 601), F7 (cap 599), F8 (`min` to `max`), F9 (no cap), F10 (no floor), F12 (`+` to `-`), F13 (slope /65.536); W1 (timeout not passed at the POST), W2 (sized from `raw` not `body`), W3 (constant 30), W4 (scaled timeout also on the import-report GET), W5 (timeout also on span-page GETs).

Equivalent (3):
- R14c, gate drops the `if not line: continue`: `json.loads("")` raises `ValueError`, which the next `except` turns into `continue`. Output `OK`.
- V8, `timeout == inf` to `timeout >= inf`: no float is above infinity.
- D3, default `5` to `5.0`: same value to `opener.open`.

Survivors, not equivalent (8): R14d, R14e, R14f, F5, F11, V10, V12, V13. Findings 1 to 4 below.

## Findings

### 1. Gate drops `.strip()` and the agreement test still passes: gate and parse drift apart

- **Severity:** Medium. **Blocking:** no. (Test gap in the same two lines and the same class as TST-6-1, which r6 rated Medium. Code at the head is correct.)
- **Where:** `observability/agentscope_importer/bridge.py:1962` (gate) vs `:1118` (parse) at `ed0bbc1`; test `test_the_gate_and_the_parse_agree_on_every_byte_variant` in `tests/test_agentscope_bridge_live.py:975`
- **Failing scenario:** mutant R14d replaces `line = line.strip()` in `_carries_hook_log_source` with a no-op. A hook-log line prefixed with U+00A0 or `\x1f` is still read by the parse (which strips it) but the gate no longer sees it, so the producer gate (`--live` Copilot refusing hook-log spans) is bypassed. No case in the agreement test has a line that only `str.strip()` can clean (NBSP, `\x1f`; JSON itself tolerates only space, tab, CR, LF). The three modules still pass: `OK`.
- **Probe:** mutant R14d plus the probe script `probe.py`, comparing `_carries_hook_log_source(raw)` with what `_parse_source_snapshot` reads, with span validation stubbed.
- **Output:**

  ```
  == pristine
    nbsp-prefixed hook-log line    gate=True  parse_reads_hook_log=True
    fs-prefixed (\x1f)             gate=True  parse_reads_hook_log=True
  == R14d gate-no-strip
    nbsp-prefixed hook-log line    gate=False parse_reads_hook_log=True
    fs-prefixed (\x1f)             gate=False parse_reads_hook_log=True
  R14d  SURVIVED  gate: drop .strip() on line | OK
  ```

- **Fix suggestion:** add `"NBSP-prefixed hook-log line": (b"\xc2\xa0" + line, True)` and a `\x1f` case to the agreement test's `cases`.

### 2. A blank line counted as unreadable is not pinned in the parse

- **Severity:** Low. **Blocking:** no.
- **Where:** `bridge.py:1119-1120` (`if not line: continue`) at `ed0bbc1`
- **Failing scenario:** mutants R14f (drop the skip, keep `strip`) and R14e (drop both) make each blank line count in `unreadable_lines` and `normalization["unreadable_lines"]`. The blank-line tests check only whether the hook-log line is found, never the count, so nothing fails.
- **Probe:** `probe.py`, input `span line, "\n\n   \n", span line`.
- **Output:**

  ```
  pristine                  blank-line input: spans=2 unreadable_lines=0 normalization.unreadable_lines=0
  R14f parse-no-blank-skip  blank-line input: spans=2 unreadable_lines=2 normalization.unreadable_lines=2
  R14f/R14e SURVIVED | OK
  ```

- **Fix suggestion:** in the blank-line cases of the agreement test (or one new test) assert `unreadable_lines == 0` for blank-only gaps and `== 1` for a real garbage line.

### 3. Upload-timeout formula test uses only exact multiples of 65536

- **Severity:** Low. **Blocking:** no.
- **Where:** `tests/test_agentscope_bridge.py:921` (`test_upload_timeout_formula_floor_scale_and_cap`), code `bridge.py:1606`
- **Failing scenario:** F5 (`/` to `//`) and F11 (`int(...)`) pass all tests: `_upload_timeout(b"x"*65536) == 31` holds either way, and the delivery tests accept a 1 s window (`>=30, <31`; `>125, <127`). The difference is under 1 s of a 30 s to 600 s wait, so the effect is nil in practice, but the "1 s per 64 KiB" slope is not pinned between multiples.
- **Probe:** mutants F5 and F11.
- **Output:**

  ```
  F5   SURVIVED formula / -> // | OK
  F11  SURVIVED formula int() truncation | OK
  ```

- **Fix suggestion:** one assert such as `_upload_timeout(b"x" * 98304) == 31.5`.

### 4. `request_json` timeout validation: wording, outcome and check order are unpinned

- **Severity:** Info. **Blocking:** no.
- **Where:** `bridge.py:1621-1625`
- **Failing scenario:** V10 (message changed to "request timeout is bad"), V13 (outcome `server_unavailable` instead of the default `rejected`) and V12 (validation moved after the token check) all pass; the test pins only the substring "timeout" and "no request sent". V13 would label a caller bug as a transport failure. Only internal code calls it with `timeout=`, and only with `_upload_timeout(body)` (at most 600).
- **Output:**

  ```
  V10 SURVIVED | OK     V12 SURVIVED | OK     V13 SURVIVED | OK
  ```

- **Fix suggestion:** in `test_request_json_refuses_a_bad_timeout_before_any_request` also assert `caught.exception.outcome == "rejected"`.

### 5. A huge finite timeout escapes `request_json` as a raw `OverflowError`

- **Severity:** Info. **Blocking:** no. (SEC owns hardening; noted only because the validation test list stops at `inf`.)
- **Where:** `bridge.py:1621-1625`
- **Probe and output:**

  ```
  request_json('http://127.0.0.1:9/x', 'tok', timeout=1e30)  -> OverflowError timestamp out of range for platform time_t
  request_json(..., timeout=1e300)                           -> OverflowError timestamp out of range for platform time_t
  ```

  Not reachable from the code at the head (the only caller passes at most 600). No test covers it.
- **Fix suggestion:** none needed now; cap the accepted value or add a test if a second caller ever appears.

## New or changed tests against the parent code

Parent `bridge.py` from `0ad64df` put into the copy (no `_upload_timeout`, no `timeout` keyword), the head's tests run:

```
Ran 129 tests ... FAILED (failures=2, errors=12)
 ERROR test_request_json_default_timeout_is_5_and_a_keyword_overrides_it
 ERROR test_request_json_refuses_a_bad_timeout_before_any_request   (10 subtests)
 ERROR test_upload_timeout_formula_floor_scale_and_cap
 FAIL  test_upload_post_gets_the_floor_timeout_for_a_small_body_and_gets_stay_at_5
 FAIL  test_upload_post_timeout_scales_with_a_large_body
```

All five new timeout tests can fail. The blank-line tests pass on the parent code because the fix is tests-only; their strength is the R14a and R14b kills above. Restored the head code afterwards: `Ran 129 tests ... OK`.

## Not checked

- The full suite (the checks file covers it, 776 tests, PASS).
- CON-6-1 (live delivery of 5,000 and 10,000 span sessions) and the new docs claims: CON's row. No AgentScope server was started.
- Mutation of the retry loop and the readback GET paths outside the round 6 delta.
- SEC questions (slow or hostile loopback server, huge body): SEC lens.

## Verdict

`NOT CLEAN` (no blocking finding; one Medium, finding 1, a surviving gate/parse drift mutant in the lines TST-6-1 covers). Counts: blocking 0, Medium 1, Low 2, Info 2. Mutants 42: 31 killed, 8 survived (not equivalent), 3 equivalent.
