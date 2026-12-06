# HOOKLOG r4b SEC report

- **Reviewer:** sec (Antigravity swarm)
- **Harness and model:** Antigravity swarm, Gemini 4 Hydrogen (High) (gemini-4-hydrogen-high)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-SEC-3-1` | VERIFIED | Ran 20 live `producer="copilot"` variants in `%TEMP%\HOOKLOG-r4b-SEC` (provenance: `bridge.__file__` = `...\HOOKLOG-r4b-SEC\observability\agentscope_importer\bridge.py`) plus unicode escape `\u0068ook-log`. Every readable hook-log variant (invalid UTF-8 at first/middle/last line, inside key/value, LF/CRLF/CR, Latin-1, JSON array valid/invalid-byte, OTLP JSON, single span object, BOM before copilot+hook-log, `\u0068ook-log`) was refused before ledger write or upload (`send=0, imp=0, imports=0`); unreadable variants (outside-quotes invalid byte, leading BOM on hook-log line, UTF-16 LE/BE) were skipped as `unreadable_lines` (`sent_traces=[]` for hook-log, `db_spans` contained 0 hook-log spans). |

Trimmed output from `sec_probes.py` and `sec_extra_probes.py`:

```text
bridge.__file__  = C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r4b-SEC\observability\agentscope_importer\bridge.py
first_line_prefix_invalid_byte_lf: ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
middle_line_invalid_byte_lf:       ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
last_line_invalid_byte_lf:         ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
inside_key_invalid_byte_in_hook_line: ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
inside_val_invalid_byte_in_hook_line: ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
outside_quotes_in_hook_line_only:  ('RETURN', 'rejected', 0, 1, 1)
crlf_leading_invalid_byte:         ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
cr_only_line_endings_with_invalid_byte: ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
utf8_bom_before_hook_line_alone:   ('RETURN', 'rejected', 0, 1, 1)
utf8_bom_before_cop_then_hook:     ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
utf8_bom_before_hook_then_cop:     outcome=partial, unreadable=1, sent_traces=['aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa']
utf16_le_with_bom_hook_jsonl:      outcome=rejected, unreadable=2, sent_traces=[], db_spans=[]
utf16_be_with_bom_hook_jsonl:      ('RETURN', 'rejected', 0, 1, 1)
latin1_in_hook_line:               ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
json_array_hook_valid_utf8:        ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
json_array_hook_invalid_byte:      ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
json_array_with_utf8_bom:          ('RETURN', 'rejected', 0, 1, 1)
json_otlp_object_hook:             ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
json_single_span_object_hook:      ('REFUSED', 'hook-log spans are accepted only with producer claude-code', 0, 0, 0)
escaped_hook_log_under_copilot:    REFUSED (hook-log spans are accepted only with producer claude-code), ledger_imports=0
```

## Findings

None.

### Summary of SEC probes run

1. **Targeted suites on isolated copy (`bcaaf9d`)**:
   - `python -B -m unittest tests.test_claude_hook_log_delivery tests.test_agentscope_bridge_live -v` -> `Ran 79 tests in 2.003s — OK`.
   - `python -B -m unittest tests.test_claude_hook_log` (via mutation baseline / targeted classes) -> all passed.
2. **Never-carried fields, lone surrogates, and CLI refusal no-echo (`sec_probes_b_c.py`, `sec_mutations_and_checks.py`)**:
   - Runtime-built `MK-*-<uuid>` markers in `input` (incl. Windows fake path + `subagent_type`), `error`, `agent_transcript_path`, `last_message_chars`, `response_chars`, `prompt`, `cwd`, unsafe/surrogate (`\ud800`) `tool_name`, `tool_use_id`, `agent_id`, `prompt_id`, `agent_type`, `session_id`, and CLI args/exception message.
   - Successful conversion (`rc=0`, `spans_written=4`, `lines_unreadable=6`, `inputs_not_carried=3`) and live bridge delivery (`outcome=partial, verified=True`): `leaks=[]` in output bytes, stdout, and stderr.
   - All 10 refusals (`output_exists`, `session_invalid`, `input_unreadable`, `input_too_large`, `no_spans` rc=1, `too_many_spans`, `span_id_collision`, `output_too_large`, `output_unwritable` incl. `os.replace` failure leaving `leftover=[]`, `internal_error` with marker in `RuntimeError`) plus `invalid_args` (in-process and subprocess): `leaks=[]`.
3. **Bridge gate one-change refusals + malformed bytes (`sec_probes_b_c.py`, `sec_extra_probes.py`)**:
   - `copilot` producer, foreign attr key (`gen_ai.usage.input_tokens`), foreign span field (`kind`), foreign span names (`llm.call`, `hook.exec`), mixed sources (both orders), missing `observation.source`, unknown `observation.source` (`hook-logs`), each tested as clean JSON array, JSON array with invalid byte `\xff`, JSONL with leading/trailing invalid bytes, and JSONL with inline invalid byte. All 36 combinations returned `REFUSED` with `send=0, imp=0, imports=0`.
   - Loopback HTTP server on `127.0.0.1:18763` (started and stopped): `claude-code` live delivery `outcome=partial, verified=True, deliveries=1`; `copilot` refused with `hook-log spans are accepted only with producer claude-code`.
4. **Mutation probes on touched security controls (`sec_mutations_and_checks.py`, `sec_extra_probes.py`)**:
   - `M1` strict UTF-8 fallback returning `False` in `_carries_hook_log_source` -> 4 failures in `LiveHookLogBridgeTests`.
   - `M2` `_carries_hook_log_source` returning `False` -> 1 failure in `HookLogProducerGate`.
   - `M3` allow OTel span names/keys for `hook-log` -> failures in `LiveHookLogBridgeTests`.
   - `M4` allow mixed sources -> `test_mixed_sources_refused` failed.
   - `M5`/`M5b` echo span name / offending attribute key in refusal -> `LiveHookLogBridgeTests` failed.
   - `M6` disable `_has_surrogate` in `convert.py` -> `CounterIdentity` and `LoneSurrogates` errored.
   - `M7b`/`M7c` emit extra attr or non-safe error message -> `Privacy` and `Status` failed.
   - `M8` bypass `safe_text` -> `Privacy` and `BoundaryCaps` failed.
   - `M9a`/`M9b` echo exception in `internal_error` / argparse error -> `CliRefusals` failed.
5. **Dangerous-pattern grep (`4d8107b..bcaaf9d` and `claude_hook_log/*`, `bridge.py`)**:
   - 197 added lines in `4d8107b..bcaaf9d`: 0 `eval`, `exec`, `pickle`, `marshal`, `yaml.load`, `subprocess`, `os.system`, SQL string-building, or secret literals; only URL match is `"http://127.0.0.1:8765"` in test code. Full scan of `claude_hook_log/*` and `bridge.py`: 0 dangerous patterns (`bridge.py:2075` `base_result.update({` was a benign dict update).

## Not checked

- Full 761-test suite (excluded per review rules; facts taken from `docs/coordination/handoffs/HOOKLOG-r4-checks.md`).
- Real `agentscope.exe` binary delivery (run against loopback stub on `127.0.0.1:18763` and `tests.test_claude_hook_log_delivery.HookLogRealImport`; full binary E2E is owned by APP).
- Non-SEC lenses (CON, HON, APP, TST, ZOO).

## Verdict

`CLEAN` (0 blocking, 0 Medium, 0 Low/Info).
