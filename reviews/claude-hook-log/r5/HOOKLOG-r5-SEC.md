# HOOKLOG r5 SEC report

- **Reviewer:** sec (Antigravity swarm)
- **Harness and model:** Antigravity (Gemini 4 Neon (High) / gemini-4-neon-high)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Verification of table rows

None assigned to SEC in r5 (`HOOKLOG-r5-review-packet.md` lists only TST and HON rows; earlier SEC rows are settled/verified and no code file changed in `b239e5c..98b4d23`). Whole SEC scope was re-probed from scratch against frozen head `98b4d238e79d204f91c23ba6cebd5a6eab5443a1` in isolated archive copy `%TEMP%\HOOKLOG-r5-SEC`.

## Probes and evidence

### 0. Source isolation proof (`sec_probe_attacks.py`)

```
claude_hook_log: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r5-SEC\observability\claude_hook_log\__init__.py
claude_hook_log.convert: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r5-SEC\observability\claude_hook_log\convert.py
claude_hook_log.cli: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r5-SEC\observability\claude_hook_log\cli.py
agentscope_importer.bridge: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r5-SEC\observability\agentscope_importer\bridge.py
```

### 1. Markers in never-carried fields, tool names/IDs, and lone surrogates

Planted 44 runtime-built markers (`"MRK_" + tag + "_" + "x9k" * 5`, plus runtime-concatenated path/email/token/over-cap shapes) across `input` (nested dict/list, fake Win/POSIX paths, `command`, `prompt`, `subagent_type`), `error` (failure + interrupt), `agent_transcript_path`, `last_message_chars`, `response_chars`, `prompt`, `cwd`, `tool_response`, extra raw fields, `prompt_id`, `agent_id`, unsafe `tool_name`/`tool_use_id`/`agent_type` (incl. unsafe/over-cap `mcp__*`), and lone surrogates (`\ud800`) in all 6 read fields plus never-carried `input`.

```
CLI exit=0, spans_written=31, Markers tested: 44, leaked: 0
Bridge live check + validate_artifact PASSED on 31 hostile-input spans
Counters: lines_unreadable=6, tool_name_unsafe=13, tool_use_id_unsafe=8, role_fallbacks=4
```

Additional adversarial probe (`sec_probe_edgecases.py`): raw invalid UTF-8, NUL, 5000-level nesting, non-dict JSON, trailing `\n` (`\Z` check), path traversal (`../../etc/passwd`, `..\..\secret`), and hostile `duration_ms` (`1e308`, `NaN`, `Infinity`, `true`) -> 9 spans passed `_check_live_claude_code_spans` + `validate_artifact`; `lines_unreadable=8, tool_name_unsafe=2, tool_use_id_unsafe=1, role_fallbacks=1, durations_ignored=4`.

### 2. Every CLI refusal path and `internal_error`

Triggered all 18 cases (bad flag/subcommand/missing `--out`, `output_exists` file/dir/mocked-lexists, `session_invalid`, `input_unreadable`, `input_too_large` single/multi, `no_spans` exit 1, `too_many_spans`, `span_id_collision`, `output_too_large`, `output_unwritable` bad-dir/replace-error, `internal_error` via RuntimeError & embedded NUL in `--out`) with markers in paths, args, bodies, and exceptions:

```
All 18 refusal/internal_error paths PASSED with 0 marker leaks & 0 leftover temp files
```

### 3. Bridge gate refusals + malformed bytes (before ledger write or upload)

Ran 113 `deliver_snapshot(..., live=True)` probes against in-memory SQLite ledger and fail-on-call `urllib.request.urlopen`:
- `producer="copilot"` with `hook-log` in JSON array, JSONL, OTLP (`key="observation.source"`), canonical, real-exporter (`invoke_agent`), mixed copilot+hook-log JSONL, duplicate JSON keys, UTF-8 BOM, 500-deep nesting, plus malformed bytes (invalid UTF-8 prefix/inline/trailing, truncated tail, NUL line, invalid JSON line): all carrying a parseable `hook-log` record raised `BridgeError('hook-log spans are accepted only with producer claude-code')` with **0 ledger rows** and **0 uploads**. (Truncated/NUL/invalid single-doc inputs with 0 parseable JSON records returned `outcome='rejected'` with 0 runs/spans/uploads.)
- `producer="claude-code"` with foreign keys (`gen_ai.usage.input_tokens`, custom marker key), foreign span names (`llm.call`, `hook.exec`, marker name), mixed source (`hook-log` + `otel-export`), missing `observation.source`, foreign span field (`events`), and 5000-deep nesting — clean and with invalid UTF-8 / truncated / NUL / invalid JSON: all raised `BridgeError` with **0 ledger rows**, **0 uploads**, and **0 marker leaks**.

### 4. Security control mutation probes (36 mutations; baseline 244 tests OK)

Ran covering modules (`test_claude_hook_log`, `test_claude_hook_log_delivery`, `test_agentscope_bridge_live`) in fresh subprocesses per mutation; restored file after each:
- **33 / 36 KILLED:** `safe_text` always-True / len-limit / `EMAIL_RE` / `sk-` prefix / `SECRET_VALUE_RE` / `SAFE_METADATA_RE`; `_has_surrogate` disabled (`test_every_bucket_is_hit_and_the_identity_holds_with_a_session_filter`); `TOOL_ERROR_MESSAGE` changed; never-carried `input` leaked to attrs (`test_vocab_pinned_to_live_hook_log_gate`); `MAX_SPANS` disabled & `+1` (`test_10001_spans_are_refused`); `span_id_collision` disabled; role 128-char cap disabled; `_Parser.error` no-echo disabled (`test_usage_error_from_the_real_command_line_is_fixed_text`); `MAX_TOTAL_BYTES` & `MAX_OUTPUT_BYTES` disabled / `+1`; `output_exists` precheck & `_write_atomic` check disabled; `session_invalid` disabled; `internal_error` catch-all disabled; temp cleanup disabled; bridge copilot gate disabled & moved after `import_bytes` (`test_hook_log_jsonl_refused_for_copilot_live`); `_decode_jsonl_snapshot` `errors="strict"` (`test_copilot_jsonl_with_invalid_byte_and_no_hook_log_source_not_refused_by_the_gate`); `_carries_hook_log_source` strict-UTF-8 bypass (`test_hook_log_jsonl_with_crlf_and_invalid_byte_refused_for_copilot_live`), JSONL fallback dropped, OTLP attr check dropped (`test_hook_log_otlp_attribute_refused_for_copilot_live`), flat check dropped; `_check_live_claude_code_spans` `LIVE_HOOK_LOG_SPAN_NAMES` / `LIVE_HOOK_LOG_ATTRIBUTE_KEYS` / mixed-source / `LIVE_CLAUDE_CODE_SOURCES` / `LIVE_CLAUDE_CODE_SPAN_KEYS` mutations.
- **2 / 36 SURVIVED (strictly equivalent):** `ABSOLUTE_PATH_RE` and control-char check (`ord < 32 or == 127`) in `convert.py:safe_text` are shadowed by `SAFE_METADATA_RE` (`[A-Za-z0-9][A-Za-z0-9._:@+-]{0,255}\Z`, no `/`, `\`, or control chars).
- **1 / 36 SURVIVED (non-equivalent):** Finding 1 below.

### 5. Whole-change diff grep (`443c96f..98b4d23`, 4,730 added lines in `observability/` + `SPEC.md`)

- `eval`/`exec`/`compile`/`__import__`: 0 dangerous calls (6 `re.compile` only).
- Unsafe deserialization/shell: 0 in production code (4 `subprocess.run` in tests).
- Real user paths (`kbaue`, real tool-logs): 0.
- Outbound URLs/network: 0 non-loopback URLs (17 matches all `127.0.0.1` or test `urllib.parse`).
- String-built SQL: 0.
- Secret-shaped literals: 3 synthetic test-corpus lines in `test_claude_hook_log.py` (Finding 2 below).

## Findings

### 1. Broken-symlink `os.path.lexists` guard is not pinned by unit tests

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/cli.py:102,115` at `98b4d23`
- **Failing scenario:** Mutating both `os.path.lexists(out_path)` calls to `os.path.exists(out_path)` survives `tests.test_claude_hook_log` (no test exercises a dangling symlink or asserts `lexists` is used). Production code itself is correct and `os.replace` replaces a symlink entry rather than following its target.
- **Probe:** `sec_probe_mutations2.py` (`M21_both_lexists_to_exists`) running `python -B -m unittest -f tests.test_claude_hook_log`.
- **Output:**

  ```
  === test_claude_hook_log.py symlink/lexists mentions ===
    NONE
  [SURVIVED] M21_both_lexists_to_exists
  ```

- **Fix suggestion:** Add a unit test checking `output_exists` on a dangling symlink (using `os.symlink` with Windows-privilege fallback to patching `os.path.lexists`/`os.path.exists`).

### 2. Synthetic secret-shaped literals written verbatim in test corpus

- **Severity:** Info. **Blocking:** no
- **Where:** `observability/tests/test_claude_hook_log.py:1960,1976,1980` at `98b4d23`
- **Failing scenario:** Lines 1977–1979 build synthetic token patterns via runtime concatenation, but lines 1960, 1976, and 1980 contain literal `Bearer`-prefixed, `sk-`-prefixed, and PEM private-key header test strings that can trigger static secret-scanner false positives. No real credential is present.
- **Probe:** `sec_probe_diffgrep.py` scanning `git diff -U0 443c96f..98b4d23 -- observability/ reviews/claude-hook-log/SPEC.md`.
- **Output:**

  ```
  [secret_shaped] 3 match(es):
    observability/tests/test_claude_hook_log.py:1960, 1976, 1980 (synthetic safe_text rejection corpus)
  ```

- **Fix suggestion:** Construct those three synthetic test strings via concatenation like lines 1977–1979 if static secret scanning is enabled later.

## Not checked

- Live NTFS dangling-symlink creation in `cli.py` (`os.symlink` requires elevated privilege / Developer Mode on this Windows host; verified `os.path.lexists` behavior via `unittest.mock.patch` instead).
- Live AgentScope HTTP server upload/readback (owned by APP; SEC verified zero upload attempts on all refused paths by intercepting `urllib.request.urlopen`).

## Verdict

`CLEAN`
