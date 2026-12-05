# HOOKLOG r2 ZOO report

- **Reviewer:** zoo
- **Harness and model:** Antigravity / Gemini 4 Hydrogen (High)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Source proof & acceptance (`[ZOO]`)

Isolated copy extracted via `git archive 6aa5b44` into `%TEMP%\HOOKLOG-r2-ZOO`. `git diff --name-only 6aa5b4479f9433627351d442300aa1964e719329..HEAD` listed only `HOOKLOG-r2-checks.md` and `HOOKLOG-r2-review-packet.md`.

```
claude_hook_log: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r2-ZOO\observability\claude_hook_log\__init__.py
agentscope_importer.bridge: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r2-ZOO\observability\agentscope_importer\bridge.py
```

**Does the change deliver the task?** Yes. Converting both synthetic fixtures and delivering `--live --producer claude-code` to `agentscope.exe serve` on `127.0.0.1:18766` created one AgentScope run per session (`2` deliveries, `verified: True`, `outcome: partial`), with derived `agent.run` turns, `tool.exec` tools, `subagent:*` runs, `parent-inferred` subagent edges pointing to `tool.exec` (`Agent`), and `input_payload`/`output_payload` all `None`:

```
deliver outcome: partial verified: True deliveries: 2 failures: []
  subagent=subagent:Explore completeness=parent-inferred parent_name=tool.exec parent_tool=Agent
  any input/output payload: False
```

**Biggest risk left & doc status:** Re-importing an active/growing session (lack of a session-end signal), paired with heuristic `[-1s, +10s]` `subagent_type` parent inference. Re-importing a grown session creates a second AgentScope run (`run_2a49510a5dfacea4` vs `run_be4d27822bdfb1af`) while the Fleet ledger records `span_conflict` and keeps the first write; parallel same-type launches remain `parent-ambiguous`. `SPEC.md` (§4, §5.1, §5.3, §5.5) and `CONTRACT.md` §9 state both risks clearly, though `observability/claude_hook_log/README.md` omits the closed-session warning.

## Verification of table rows

None (no ZOO rows in packet).

## Required ZOO probes (summary)

- **Duplicate mechanisms:** `convert.py` copies `SAFE_METADATA_RE`, `EMAIL_RE`, `SECRET_VALUE_RE`, `ABSOLUTE_PATH_RE`, `safe_text` (from `bridge.py`), `UUID_RE` (from `claude_code_plugin/_sanitize.py`), `TOOL_ERROR_MESSAGE`, and `serialize` (from `claude_code_plugin/mapping.py`), and `cli.py` copies `_write_atomic`/`_Refusal` (from `claude_code_plugin/cli.py`) to keep `claude_hook_log` stdlib-only with zero cross-package imports. All regexes and `safe_text(..., limit=256)` match `bridge._safe_text` on a 19-case corpus (`mismatches: []`), and `bridge.LIVE_HOOK_LOG_*` is pinned to `_vocab`.
- **Settled rows (verified as recorded):**
  - *Growing session re-import:* Fleet ledger logged `span_conflict` on the turn span and `duplicate_span` on `toolu_1` (3 spans, 1 run); predicted AgentScope `run_id` changed (`run_2a49510a5dfacea4` → `run_be4d27822bdfb1af`).
  - *F-2 quadratic scaling:* `N=(200, 400, 800, 1600)` distinct agents+calls took `(0.0189, 0.0517, 0.1693, 0.5985)` s (bounded by `MAX_SPANS = 10_000`).
  - *F-1 missing counters:* unsafe `tool_use_id` drops `gen_ai.tool.call.id` and `--session` drops other sessions with no counter incremented.
  - *Year-9999 timestamps:* `endTimeUnixNano=253402300799000000000 > 2**63-1`; `real_import_check` returned `pass`.
- **`agentscope_importer verify`:** `15/15 checks passed` (RC 0).

## Findings

### 1. Stale `--synthetic-only` requirement in `agentscope_importer/README.md`

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/agentscope_importer/README.md:110-113` at `6aa5b44`
- **Failing scenario:** The diff updated line 68 to `[--synthetic-only | --live]` and added `### Claude Code hook logs` (lines 93–105) instructing `deliver ... --live`, but lines 110–113 still state delivery requires `--synthetic-only` or refuses.
- **Probe:** `python -B -m agentscope_importer deliver --help` and `deliver nonexistent.json --live --producer claude-code`
- **Output:**

  ```
  --synthetic-only  acknowledge the snapshot is synthetic-only test data (required unless --live)
  --live            acknowledge the snapshot is a real Copilot or Claude Code observation (required unless --synthetic-only)
  deliver --live missing file RC: 1 STDERR: {"error": "input file could not be read", "outcome": "rejected"}
  ```

- **Fix suggestion:** Update lines 110–113 of `observability/agentscope_importer/README.md` to say delivery requires either `--synthetic-only` or `--live`.

### 2. Dead constant and unused dict key in `claude_hook_log`

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/_vocab.py:35`, `observability/claude_hook_log/convert.py:346` at `6aa5b44`
- **Failing scenario:** `_vocab.ERROR_TYPES` is never imported or referenced anywhere (`convert.py` hardcodes `"ToolError"`/`"Cancelled"`), and `tools[tuid]["role_src"]` (`convert.py:346`) is assigned and never read.
- **Probe:** Grep `observability/` for `ERROR_TYPES` and `role_src`; remove both lines in the temp copy and run `AGENTSCOPE_SRC="C:/Users/kbaue/Claude Code/agentscope" python -B -m unittest tests.test_claude_hook_log tests.test_claude_hook_log_delivery`.
- **Output:**

  ```
  claude_hook_log\_vocab.py:35: ERROR_TYPES = frozenset({"ToolError", "Cancelled"})  # 0 external refs
  occurrences of 'role_src' in convert.py: 1
  tests after dead-code removal RC: 0 -> Ran 107 tests in 3.662s / OK
  ```

- **Fix suggestion:** Delete `_vocab.ERROR_TYPES` (or use it in `convert.py` and pin it in `bridge.py`) and remove `"role_src": first`.

### 3. Copied bridge regexes and `safe_text` in `convert.py` lack a drift test

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:31-45,92-105` at `6aa5b44`
- **Failing scenario:** Unlike `tests/test_claude_code_plugin.py` (`test_safe_text_matches_bridge_on_corpus`), `tests/test_claude_hook_log.py` pins `_vocab` sets and `TOOL_ERROR_MESSAGE` but does not compare `convert.SAFE_METADATA_RE`/`EMAIL_RE`/`SECRET_VALUE_RE`/`ABSOLUTE_PATH_RE`/`safe_text` against `bridge._safe_text`, risking silent divergence if `bridge.py` changes.
- **Probe:** Grep `tests/test_claude_hook_log*.py` for `SAFE_METADATA_RE` / `_safe_text`; compare regexes and 19-string corpus in Python.
- **Output:**

  ```
  SAFE_METADATA_RE/EMAIL_RE/SECRET_VALUE_RE/ABSOLUTE_PATH_RE equal to bridge: True
  safe_text(limit=256) vs bridge._safe_text mismatches: []
  (0 tests in test_claude_hook_log*.py reference _safe_text or the copied regexes)
  ```

- **Fix suggestion:** Add a drift test in `tests/test_claude_hook_log.py` comparing the copied regexes and `safe_text(..., limit=256)` against `bridge._safe_text`.

## Not checked

- Full 699-test suite (not re-run per reviewer rules; `HOOKLOG-r2-checks.md` reports PASS).
- Line-level edge-case conformance, adversarial injection/DoS, counter completeness on crafted edge files, and mutation testing (CON/SEC/HON/TST scope).
- Real hook logs under `~/.claude/tool-logs` (forbidden by privacy/never-open rules).

## Verdict

`CLEAN`
