# HOOKLOG r7b TST report

- **Reviewer:** TST lens subagent, r7b verification round
- **Harness and model:** Claude Code (Agent SDK) running Sonnet 5.5 (`claude-sonnet-5-5`)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (only this file was added, uncommitted)
- **Independence:** `same model, fresh context`

Setup: repo HEAD is `f6e1949`; `git diff --name-only 5de1877..HEAD` lists only the two r7b review files, so I reviewed frozen head `5de1877`. Each mutant ran in its own `git archive 5de1877` copy under `%TEMP%\HOOKLOG-r7b-TST\<mutant>`, from `observability/`, with `AGENTSCOPE_SRC="C:/Users/kbaue/Claude Code/agentscope"`, running only `tests.test_agentscope_bridge`, `tests.test_agentscope_bridge_live` and `tests.test_claude_hook_log_delivery`. Each run printed the loaded module path first, for example
`...\HOOKLOG-r7b-TST\M1-gate\observability\agentscope_importer\bridge.py`. Mutation script: scratchpad `mut.py`, outside the repo. Synthetic data only.

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-TST-6b-1` | VERIFIED | Unmutated copy M0: `Ran 129 tests ... OK`. Mutants each on their own, all three modules (129 tests): see below. |

Mutants (a copy of `bridge.py` with one edit; `bridge.py:1962` is the gate strip, `bridge.py:1118` the parse strip):

```
M1 gate strip removed (line = line)      FAILED (failures=3)
  FAIL ...test_the_gate_and_the_parse_agree_on_every_byte_variant (case='NBSP-prefixed hook-log line')                          AssertionError: False != True
  FAIL ... (case='x1f-prefixed hook-log line')                                                                               AssertionError: False != True
  FAIL ... (case='NBSP-prefixed hook-log line after another source')                                                         AssertionError: False != True
M2 parse strip removed                   FAILED (failures=3), same three cases, AssertionError: True != False
M3 both removed                          FAILED (failures=3), same three cases, AssertionError: False != True
   (gate and parse agree here, both False; only the expected=True assertion catches it)
```

All three mutants are killed, and no other test fails (129 run). The new cases test what their comment says. The whole-text `json.loads` fails on each input (probe output, unmutated copy):

```
new1 NBSP prefix         whole-text-json fails  gate True  parse True
new2 x1f prefix          whole-text-json fails  gate True  parse True
new3 NBSP after other    whole-text-json fails  gate True  parse True
```

Extra prefix. I enumerated every non-surrogate code point that `str.strip()` removes and `json.loads` does not accept as leading whitespace (25 code points), prefixed each to a hook-log line, and ran gate and parse under M0, M1, M2 and M3:

```
M1/M2/M3: detected 17: U+001F U+00A0 U+1680 U+2000..U+200A U+202F U+205F U+3000
M1/M2/M3: NOT detected 8: U+000B U+000C U+001C U+001D U+001E U+0085 U+2028 U+2029
U+3000   M1 gate False parse True | M2 gate True parse False | M3 gate False parse False  -> would fail the test
U+2028   M1 gate True  parse True | M2 True True | M3 True True                           -> test still passes
U+000B   same as U+2028
```

So the extra prefix the packet names: U+3000 is caught if a case is added (17 of 25 strip-only characters are caught). U+2028 and `\x0b` are not catchable by any prefix test, because they are `str.splitlines()` boundaries: the line is split off before `.strip()` runs, so removing the strip changes nothing. The three new cases use only characters in the catchable set, which is the right choice.

## Findings

### 1. Strip direction is only half pinned: an `lstrip()`-only gate or parse survives

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/agentscope_importer/bridge.py:1962` (gate) and `:1118` (parse) at `5de1877`; cases in `observability/tests/test_agentscope_bridge_live.py` (the three HOOKLOG-TST-6b-1 entries)
- **Failing scenario:** `line.strip()` replaced by `line.lstrip()` in the gate (M4) or the parse (M7): the full suite stays green. A hook-log line with a trailing non-JSON whitespace (`line + NBSP`, `line + \x1f`) is then read by one side and not the other, which is the same gate/parse divergence the row was about. All three new cases are prefixes only.
- **Probe:** build M4 and M7 copies, run the three modules; then feed `line + NBSP` through gate and parse.
- **Output:**

  ```
  M4-gate-lstrip     Ran 129 tests ... OK
  M7-parse-lstrip    Ran 129 tests ... OK
  M4 extra NBSP suffix   gate False parse True -> test FAILS (if a suffix case existed)
  M7 extra NBSP suffix   gate True  parse False -> test FAILS (if a suffix case existed)
  M5 gate rstrip-only    FAILED (failures=3)  (prefix cases catch rstrip-only)
  ```

- **Fix suggestion:** add one case `(line + b"\xc2\xa0", True)` to `cases`.

### 2. A narrowed strip set survives

- **Severity:** Info. **Blocking:** no
- **Where:** same two lines
- **Failing scenario:** `line.strip(' \t\r\n\xa0\x1f')` in the gate (M6) or the parse (M8), that is a strip limited to exactly the characters the new cases use, passes everything. U+3000 and the other 15 strip-only code points are then not pinned. Unlikely as a real regression; the full-removal mutants the row names are killed.
- **Probe and output:**

  ```
  M6-gate-asciionly   line 1962: line = line.strip(' \t\r\n\xa0\x1f')   Ran 129 tests ... OK
  M8-parse-asciionly  line 1118: line = line.strip(' \t\r\n\xa0\x1f')   Ran 129 tests ... OK
  M9 gate strip(' \t\r\n') (NBSP and x1f no longer stripped)  FAILED (failures=3)
  ```

- **Fix suggestion:** optional. Add a U+3000 prefix case, and note in the comment that U+2028 and `\x0b` cannot discriminate because `splitlines()` already splits on them.

### 3. New case 3 adds no mutation kill beyond case 1

- **Severity:** Info. **Blocking:** no
- **Where:** `test_agentscope_bridge_live.py`, case `NBSP-prefixed hook-log line after another source`
- **Failing scenario:** none. Across M1 to M9 it fails exactly where cases 1 and 2 fail. It guards the strip path when a prior non-hook-log record exists, which TST-6-1 already pins for blank lines. Harmless; none of the new cases pass for the wrong reason (all three fail under M1, M2 and M3, and the whole-text parse fails on each).
- **Fix suggestion:** none needed.

## Not checked

- Production code outside the strip lines: the delta contains none, so no other function was mutated.
- New tests against the parent commit: `add03b9` has identical production code, so the cases pass there too. They are pins on existing behavior; their ability to fail is shown by M1 to M3, not by a parent run.
- The full suite (checks file covers it), other lenses' scope, and any real hook log.

## Verdict

`CLEAN` (0 blocking, 0 Medium, 1 Low, 2 Info). `HOOKLOG-TST-6b-1` is VERIFIED.
