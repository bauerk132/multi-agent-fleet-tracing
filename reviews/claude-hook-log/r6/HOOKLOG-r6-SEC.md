# HOOKLOG r6 SEC report

- **Reviewer:** SEC lens subagent (HOOKLOG r6, G3)
- **Harness and model:** Claude Code subagent, Claude Sonnet 5.5 (claude-sonnet-5-5)
- **Fresh context:** yes
- **Read another report before writing:** no (the r6 folder listing showed other report file names; I opened none)
- **Edited anything in the repo:** no (one new file, this report; probes ran in a `git archive 5a230b0` copy under `%TEMP%\HOOKLOG-r6-SEC`, since deleted)
- **Independence:** `same model, fresh context`

Setup: `PYTHONPATH` pointed at the copy's `observability`; every probe printed the module `__file__` from the copy. Synthetic data only. Loopback stub on 127.0.0.1:18863 counted requests; the token went only through `AGENTSCOPE_TOKEN` and was never printed.

## Verification of table rows

None; SEC owns no rows this round.

## Findings

Counts: blocking 0, Medium 0, Low 2, Info 3.

### 1. Copilot live delivery of a hook-log array with a malformed byte before the `[` writes a ledger `imports` row

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/agentscope_importer/bridge.py:2026` (`_carries_hook_log_source` gate) and `:2036` (`import_bytes`), at `5a230b0`
- **Failing scenario:** the acceptance bullet asks for the one-change refusals "before any ledger write", each also with malformed bytes. Producer `copilot` plus `b"\xff" + <hook-log array>`: the bytes decode to `�[...`, which is neither one JSON document nor a JSONL line, so the gate finds no hook-log record and does not refuse. The Copilot parse then reads no spans, and `import_bytes` stores one `quality=invalid` row (content hash, zero spans, zero runs). The refusal is "snapshot produced no deliverable canonical runs", not the hook-log refusal.
- **What held:** no upload (stub saw 0 requests). The row holds a hash and counts only, no span or hook-log content. The gate cannot be bypassed to deliver anything: 24000 mutated snapshots, 4787 of which the Copilot parse delivered hook-log spans from, gave 0 cases where the gate said False but the parse delivered hook-log spans.
- **Probe:** `p5_gate.py` (producers claude-code and copilot; 8 one-change shapes x 6 byte placements) plus `p6_fuzz.py`.
- **Output:**

  ```
  control              clean-array          rc=1 requests=1 ledger={'imports': 1, 'spans': 4, ...}  rejected|AgentScope rejected the request (HTTP 404)
  producer-copilot     bad-leading-array    rc=1 requests=0 ledger={'imports': 1}  rejected|snapshot produced no deliverable canonical runs
  75 of the 77 rows (after the 3 header lines) show requests=0 ledger=empty; the other two are the control and this case.
  imports row: quality='invalid' stats runs=0 spans=0 producer='copilot' warnings 'no readable spans in file'
  mutants: 24000 ... delivered hook-log spans (copilot live): 4787 BYPASSES (gate False but parse delivers hook-log): 0
  ```

- **Fix suggestion:** either accept this as "no deliverable record, no hook-log span", and reword the acceptance clause to "no hook-log record is imported or uploaded", or have the gate refuse any live copilot snapshot whose raw bytes contain the string `hook-log` outside a JSON-parsed record.

### 2. A surviving mutant: the `atype` pre-check on the subagent role is untested

- **Severity:** Low (test gap). **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:494`, at `5a230b0`
- **Failing scenario:** the check is `if atype and safe_text(atype) and safe_text(role) and ...`. A secret-shaped or leading-dash `agent_type` (`sk-1a2b3c4d`, `-abc123`) makes the composed role `subagent:sk-...` pass `safe_text` (it no longer starts with `sk-` or a dash), so only the `safe_text(atype)` pre-check refuses it. Deleting the pre-check passes the whole suite, so a regression would let an `sk-` shaped `agent_type` reach `agent.role`.
- **Probe:** mutant `C-role-drop-atype-check` run against `tests/test_claude_hook_log.py` in a second copy; plus `p9_misc.py (a)`.
- **Output:**

  ```
  C-role-drop-atype-check   SURVIVED  fails=0  [OK (skipped=3)]
  (a)  atype safe_text: False | composed safe_text: True | roles emitted: ['subagent'] | role_fallbacks: 1
  (a2) leading dash atype safe_text: False composed: True
  ```

- **Fix suggestion:** add a test: `agent_type` `sk-<hex>` and `-<hex>` emit role `subagent` and `role_fallbacks == 1`.

### 3. `--synthetic-only` skips the hook-log producer gate (by design, undocumented in the CLI help)

- **Severity:** Info. **Blocking:** no
- **Where:** `observability/agentscope_importer/bridge.py:2026` (gate is `if live and ...`), docstring `:2003`
- **Failing scenario:** `deliver <hook-log array> --synthetic-only --producer copilot` imports and uploads. The ledger row says `producer=copilot`. The docstring says "Live delivery also refuses", so this matches the written contract, and the span attributes are already the converter's scrubbed set. The only risk is a user who labels real converter output "synthetic".
- **Probe:** `p12_synth.py` (stub counts requests).
- **Output:**

  ```
  synthetic-only + copilot (hook-log array)  rc=1 requests=1 ledger imports producer=[('copilot',)]
  synthetic-only + claude-code               rc=1 requests=1 ledger imports producer=[('claude-code',)]
  synthetic-only + fleet-tracing(default)    rc=1 requests=1 ledger imports producer=[('fleet-tracing',)]
  ```

  (rc=1 is the stub's 404; the request was made.)
- **Fix suggestion:** none needed; optionally one README line that the producer gate is live-only.

### 4. A `duration_ms` integer over 4300 digits makes the whole line unreadable

- **Severity:** Info. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:156` (`json.loads`), at `5a230b0`
- **Failing scenario:** Python's int-string limit raises on a 5000-digit number, so the line is counted `lines_unreadable` and its tool end is lost, where a `1e999` value is only counted `durations_ignored`. No crash, no leak, no output change beyond one dropped line; the count is visible.
- **Probe:** `p9_misc.py (c)`.
- **Output:**

  ```
  (c)  5000-digit duration_ms: lines_unreadable=1 durations_ignored=0 lines_used=1
  (c2) 1e999 duration_ms:      lines_unreadable=0 durations_ignored=1 lines_used=2
  ```

- **Fix suggestion:** none needed.

### 5. Two `safe_text` clauses are redundant with `SAFE_METADATA_RE` (equivalent mutants)

- **Severity:** Info. **Blocking:** no
- **Where:** `observability/claude_hook_log/convert.py:108` (control chars), `:113` (`ABSOLUTE_PATH_RE`)
- **Failing scenario:** none. `SAFE_METADATA_RE` (`[A-Za-z0-9][A-Za-z0-9._:@+-]{0,255}\Z`) already refuses control characters, `/` and `\`, so removing either clause changes no result. Both mutants survived for that reason; the clauses match the bridge's own `_safe_text` and are kept as a copy of its rules.
- **Probe:** mutants `C-safe-ctrl`, `C-safe-abspath`; differential fuzz `p8_safetext.py`.
- **Output:**

  ```
  C-safe-abspath SURVIVED fails=0     C-safe-ctrl SURVIVED fails=0
  compared 240000 diffs: 0     (converter safe_text vs bridge _safe_text, limits 128 and 256, seeds + lone surrogates)
  ```

- **Fix suggestion:** none.

## Attack per threat, and what held

**Never-carried fields (markers).** One hook log, every never-carried field and every carried-but-hashed field filled with a unique marker, including lone surrogates (`\ud800`, `\udfff` as JSON escapes) in names, ids, roles, prompt_id, agent_id, agent_type and input values: input values with a fake path, error text, `agent_transcript_path`, `last_message_chars`, `response_chars`, prompt, cwd. Converted, then delivered through the bridge to the stub:

```
deliver exit 1 requests 1 [('POST', '/api/v1/imports')]
token in stdout/stderr/ledger/upload body: [False, False, False, False]
stdout       size=2886     markers found: []
stderr       size=0        markers found: []
ledger db    size=77824    markers found: []
upload body  size=24708    markers found: []
upload attribute keys: agent.name agent.role error.type fleet.span fleet.trace gen_ai.tool.call.id gen_ai.tool.name observation.completeness observation.source session.id turn.id
(b) prompt_id/agent_id marker in output: False False
```

Tool names and ids that fail `safe_text` (email, `sk-`, `Bearer `, `token=`, path, control char, over 128 / 256 characters, lone surrogate) were dropped and counted, never carried. A 129-character name was dropped and 128 kept; 257 and 256 for ids. Mutants removing the name, id and role checks, the surrogate pre-checks (all six fields), the regex, the length and the secret rules were all killed.

**Refusals and `internal_error`.** Every CLI code run with a marker in the input, output path and `--session`: output, stdout and stderr contain no marker.

```
no_spans exit=1 | input_unreadable (missing, dir) exit=2 | input_too_large (one file, two files) exit=2
output_exists exit=2, existing file content after: KEEP | output_unwritable exit=2 | session_invalid exit=2
argparse errors (no args, unknown flag, bad subcommand, --session without value) exit=2 stderr='error: invalid arguments'
ALL LEAKS: []     leftover temp files in WORK: []
```

`too_many_spans`: in-process, 100000 distinct tools (15.5 MiB) refused in 4.1 s. (My CLI rerun of this row hit my own leftover output file, so I rely on the in-process run and the killed `C-max-spans` mutant.) The `internal_error` catch-all prints only `{"error":"internal_error"}`; the mutant removing it was killed. Abbreviated flags (`--ou`) are accepted by argparse and still hit the `output_exists` check. The `lexists` check runs twice (CLI and atomic write); the mutant removing either was killed.

**Bridge gate, one change at a time** (live, claude-code and copilot; each with clean array, clean JSONL, bad bytes inside, trailing, leading, a bad JSONL line): producer `copilot`, foreign key, foreign span name (`llm.*`, hook names), foreign span field, mixed `otel-export` + `hook-log`, missing source, wrong-case source, wrong `agent.name`.

```
control (clean array, claude-code)  requests=1 ledger imports=1   (the only uploading row)
74 other rows: rc=1 requests=0, each with a fixed refusal text (73 with an empty ledger; the 74th is finding 1)
producer-copilot (5 shapes)         "hook-log spans are accepted only with producer claude-code" (4 of 5 shapes; the 5th is finding 1)
p11 echo: 12 cases, marker_echoed=False token_echoed=False in all
```

Order in `deliver_snapshot`: gate, parse, `_check_live_claude_code_spans`, then `import_bytes`, then upload. The CLI opens the ledger first, so an empty DB file exists even on refusal (unchanged from before this round). Refusal text never contains the offending value (`p11_echo.py`).

**Gate decode drift.** Differential fuzz of 24000 mutated snapshots (invalid bytes, BOMs, U+2028, U+0085, NUL, CR, lone `\ud800`) across array, JSONL, canonical and OTLP forms: 0 snapshots where the gate says no hook-log but the Copilot parse delivers hook-log spans. Mutants `B-decode-helper-ignore`, `B-decode-gate-only-ignore`, `B-decode-parse-only-ignore`, `B-gate-no-lines`, `B-gate-no-otlp-kv`, `B-gate-no-descend-*` and `B-gate-no-flat` were all killed.

**Resource attacks.** 4000 Agent calls x 4000 starts in one window: 8001 spans in 0.4 s, `ambiguous=4000`. A 4000-deep caller chain: 8001 spans in 0.4 s, no recursion error. 100000 tools: refused in 4.1 s. Input and output 16 MiB caps and the 10000-span cap hold (mutants killed).

## Break each touched control (mutation testing)

48 mutants (names in `mut.log` / `mut2.log`, in the deleted work folder), each applied in a separate copy and run against the converter and bridge test files: 45 killed, 3 survived (finding 2, and the two equivalents in finding 5). Areas: `safe_text` rules, surrogate pre-checks per field, role/name/id carry checks, duration and span caps, collision, parser fixed text and catch-all, `lexists` checks and temp cleanup, input and output caps, session check, gate on/off and call sites, hook-log span names / keys / fields, mixed-source, source allowlist, agent-name, gate and parse decode, gate record shapes, `_check_live_claude_code_spans` call.

Grep of `claude_hook_log/*.py` for `eval`, `exec`, `pickle`, `marshal`, `importlib`, `subprocess`, `os.system`, `shell=True`, `yaml.load`, `urlopen`, `__import__`, `socket`, `urllib`, `http`: no call hit (matches were only `re.compile` and the string `"tool.exec"`). File access is `open(path, "rb")` for each input (`cli.py:69`) and `mkstemp` in the output folder then `os.replace` (`cli.py:90,105`). No network import in the converter.

## Not checked

- A real AgentScope server (only the loopback stub, which answers 404, so server-side parsing of the upload is untested).
- Windows-only path cases beyond the copy's own run (`\\?\` and device names such as `NUL`, ADS) for `--out`.
- Concurrent writers racing the `lexists` check and `os.replace` (single-process probes only).
- Real hook logs (forbidden by the brief); only synthetic logs.
- Tests under skip (3 skipped in the suite; I did not check why).

## Verdict

`CLEAN`. No blocking finding, no Medium. Finding 1 is a narrow gap against the acceptance wording "before any ledger write", with no hook-log content stored or uploaded; the coordinator may choose to treat it as a fix or as a wording change.
