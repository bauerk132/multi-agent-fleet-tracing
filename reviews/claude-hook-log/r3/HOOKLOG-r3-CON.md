# HOOKLOG r3 CON report

- **Reviewer:** Antigravity CON reviewer (subagent `d48686f7-fc70-495e-a741-89477650f5ad`)
- **Harness and model:** Antigravity (Google Gemini; exact model tag not exposed in subagent context), cost: not measured
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no
- **Independence:** `other vendor`

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-CON-2-1` | VERIFIED | `PYTHONPATH="$copy\observability" python -B _con_probe.py` (PostToolUse with `duration_ms` in `[-1, "10", True, 1e10+1, 1e308, nan, inf, -inf]`, without Pre and with Pre, plus boundary `0`, `1e10`): `CON-2-1 all 8 bad duration_ms values passed (without Pre -> start-missing; with Pre -> Pre start; durations_ignored=1)` / `CON-2-1 boundary usable durations (0, 1e10): durations_ignored=0, no start-missing` (`lines_unreadable == 0`). |
| `HOOKLOG-CON-2-2` | VERIFIED | Checked `observability/agentscope_importer/README.md:110-114` vs `agentscope_importer/cli.py:97-109` and probed `python -B -m agentscope_importer deliver <spans.json> --producer claude-code` with neither flag / both flags and empty stdin + unset `AGENTSCOPE_TOKEN`: `deliver (neither): rc=1, stderr={"error": "delivery requires an explicit acknowledgment (pass --synthetic-only for test data or --live for real observations)", "outcome": "rejected"}`; `deliver (both): rc=1, stderr={"error": "live and synthetic-only acknowledgments conflict; pass exactly one", "outcome": "rejected"}` (no `AgentScope token:` prompt). |
| `HOOKLOG-CON-2-7` | VERIFIED | Checked `reviews/claude-hook-log/SPEC.md:92,174-178` (`5008585`) vs `convert.py:503-516,596-615`; probed paired Pre+Post with `duration_ms=25`, Pre+Post without/bad duration, and untyped + typed trailing `SubagentStop`: `5.1 paired with usable duration: span dur_ns = 25000000`; `3 trailing stops (untyped & typed): trailing_stops= 2 role_fallbacks= 0` (`agent.role="subagent"`, `status="ok"`, `observation.completeness="start-missing"`). |

## Acceptance, scope, and documentation checks

- **Isolated copy & provenance:** Archive from `20eadf898b9a98e1a8be8304f7ae0fa51c19dd11` extracted to `%TEMP%\HOOKLOG-r3-CON` (deleted after probes). Recorded imports: `claude_hook_log: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r3-CON\observability\claude_hook_log\__init__.py`; `agentscope_importer: C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r3-CON\observability\agentscope_importer\__init__.py`.
- **Scope & packet facts:** `git rev-parse HEAD`=`bb27307...`; `git diff --name-only 20eadf8..HEAD` lists only `HOOKLOG-r3-checks.md` and `HOOKLOG-r3-review-packet.md`; `git diff --name-only c722cf1..20eadf8` lists the exact 10 files in `HOOKLOG-r3-checks.md`; `git merge-base 443c96f 20eadf8`=`443c96f...`; `git diff --name-only 6aa5b44..c722cf1` is r2 review/handoff files only; `bridge.py` diff in `c722cf1..20eadf8` is empty (settled rows unchanged). Targeted run (`PYTHONPATH="$copy\observability" AGENTSCOPE_SRC="C:/Users/kbaue/Claude Code/agentscope" python -B -m unittest tests.test_claude_hook_log tests.test_claude_hook_log_delivery tests.test_agentscope_bridge_live.LiveHookLogBridgeTests`): `Ran 171 tests in 6.657s OK` (0 skipped; `HookLogRealImport` passed).
- **Matching E2E through `convert_lines` (`_con_probe.py`):**
  ```
  (a) 1:1 -> 1 end-missing+parent-inferred
  (b) 2 calls + 2 starts -> inferred: 0 ambiguous: 2
  (c) 1 call + 2 starts -> inferred: 0 ambiguous: 2
  (d) no call -> inferred: 0 unmatched: 1
  (e) self/child/grandchild cycles -> unmatched: 1 2 3 inferred: 0
  (f) lasso X->Y<->Z + valid W->V -> inferred: 2 unmatched: 3
  ```
  Only 1:1 causally possible matches (`a`, `W`, `V`) received `parent-inferred`.
- **Boundary probes (`_con_probe.py`, `_con_probe2.py`):**
  ```
  cli (empty): rc=1, stdout={"error": "no_spans"}, out_exists=False
  cli (blank): rc=1, stdout={"error": "no_spans"}, out_exists=False
  cli (one): 0 2
  MAX_SPANS: 10000 ok; 10001 -> too_many_spans
  MAX_TOTAL_BYTES 16MiB+0: rc=0 ...; MAX_TOTAL_BYTES 16MiB+1: rc=2, out={"error": "input_too_large"}
  MAX_OUTPUT_BYTES=793 (raw=793): rc=0; MAX_OUTPUT_BYTES=792 (raw=793): rc=2, out={"error": "output_too_large"}
  Boundary OK: tool_name=128 / 129; agent_type=119 / 120; tool_use_id=256 / 257
  Float precision at 2026 epoch across 0..999ms: fail_w10=0 [], fail_j1=0 []
  Just outside window: 10.001s unmatched= 1 1.001s jitter unmatched= 1
  ```
- **Live gate & re-delivery probe (`_con_probe2.py`, `_con_probe3.py`):**
  `deliver_snapshot` refused `producer=copilot` (`hook-log spans are accepted only with producer claude-code`, `ledger imports=0`), `llm.call`, `gen_ai.usage.input_tokens`, and mixed `otel-export`+`hook-log`. Re-delivery against `_Stub`: `r1 outcome: partial fleet_receipt.already_imported: False deliveries: [False, False]`; `r2 outcome: partial fleet_receipt.already_imported: True deliveries: [True, True]`.
- **Claims checked against `20eadf8`:**
  - `SPEC.md` §2: stdlib-only package laid out like `claude_code_plugin/`; live gate accepts `{"otel-export","hook-log"}` for `--producer claude-code`, enforces `LIVE_HOOK_LOG_SPAN_NAMES`/`LIVE_HOOK_LOG_ATTRIBUTE_KEYS`, forbids mixed sources, pins `_vocab.py` (`_vocab.SPAN_NAMES == LIVE_HOOK_LOG_SPAN_NAMES`, `_vocab.OUTPUT_ATTRIBUTE_KEYS == LIVE_HOOK_LOG_ATTRIBUTE_KEYS`).
  - `SPEC.md` §3 & §3.1: offline grouping & `(traceId, spanId)` sorting; UUID `session_id` lowercased; `turn.id` decimal ordinal / `"0"` unattributed; tool pairing/status (`ok`/`error`/`cancelled`/`unknown`), error text withheld, bad `duration_ms` ignored; `SubagentStart..Stop` turn/role/128-cap fallback; start-less subagents & trailing stops (minor `own_first` nuance: Finding #2); `input`/`error`/`response_chars`/`agent_transcript_path`/`last_message_chars` dropped; duplicates & `span_id_collision`; `observation.completeness` sorted `+`-join; full `mcp__*` allowed while `claude_code_plugin/_sanitize.py:112` refuses it.
  - `SPEC.md` §4: 10 s window / 1 s jitter inclusive (`fail_w10=0`, `fail_j1=0`), `general-purpose` default, bidirectional 1:1 rule, `Agent`-only candidates, self-call exclusion + cycle/lasso withdrawal, child-outlives-parent allowed by `validate_artifact`.
  - `SPEC.md` §5: §5.1 duration/Pre fallback; §5.2 no tokens/cost/model; §5.3 multi-file + `--session`; §5.4 no input content; §5.5 ambiguous parallel subagents.
  - `SPEC.md` §6: all listed cases present in `claude_hook_log_synthetic.jsonl` + `day2`, `test_claude_hook_log.py`, `test_claude_hook_log_delivery.py`, `test_agentscope_bridge_live.py` (test-assertion nuance: Finding #3).
  - `CONTRACT.md` §9: 5 events, 1 run/session, live gate rules/message/no-write before refusal, mapping table, `observation.completeness` labels, inference & cycle withdrawal, MCP exception, never-carried fields, known gaps (timing sentence nuance: Finding #1).
  - `observability/README.md`: line 102 layout entry only; consistent.
  - `observability/agentscope_importer/README.md`: CLI flags (`cli.py:145-154`), `--producer claude-code`, plain-HTTP loopback & no proxy/redirect (`bridge.py:702-723,1576-1583`), `AGENTSCOPE_TOKEN`/prompt, `--synthetic-only | --live` mutual exclusion before prompt, span readback `limit=200`, non-empty events refusal.
  - `observability/claude_hook_log/README.md`: CLI usage, atomic write (`cli.py:87-112`), exit codes (`0`/`1`/`2`), all 10 refusal codes & `error: invalid arguments`, line-level identity & evaluation order, all 18 counters (`durations_ignored`, `inputs_not_carried`, `null_prompt_lines`, `role_fallbacks`, `tool_name_missing` incl. `""`, `tool_name_unsafe`, `tool_use_id_unsafe`, `trailing_stops`), privacy & layout.

## Findings

### 1. `CONTRACT.md` §9 timing summary omits the no-usable-duration Pre fallback

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/agentscope_importer/CONTRACT.md:372-375` at `20eadf8`
- **Failing scenario:** Reader reads §9 "Known gaps" alone → sentence states a paired tool span starts at `Post time - duration_ms`, without mentioning that `Pre.ts` is used when Post has no usable `duration_ms` (updated in `SPEC.md` §5.1 by `5008585`, while line 336-338 in §9 does note usable `duration_ms`).
- **Probe:** Inspected `CONTRACT.md:372-375` vs `SPEC.md:174-177` and `convert.py:598-601`.
- **Output:**
  ```
  CONTRACT.md:373-374: "A paired tool span ends at the Post time and starts at the Post time minus `duration_ms`, so its duration stays exact."
  SPEC.md:176-177:     "Pre `ts` is the start only when the Post has no usable `duration_ms` (including when there is no Post)."
  ```
- **Fix suggestion:** Add "when Post has a usable `duration_ms` (else Pre time)" to `CONTRACT.md:373-374`.

### 2. `SPEC.md` §3 trailing-stop parent wording assumes no subagent tool calls

- **Severity:** Info. **Blocking:** no
- **Where:** `reviews/claude-hook-log/SPEC.md:92` vs `observability/claude_hook_log/convert.py:508-511` at `20eadf8`
- **Failing scenario:** `SubagentStop` (no `SubagentStart`) at `prompt="p2"` for `agent_id="ag_t"` that also has `scope="subagent"` tool calls at `prompt="p1"` → converter parents the subagent span to `p1` (`tools[own_first[1]]["turn"]`), whereas SPEC §3 line 92 says `parent = turn of its own prompt_id` (assuming "usually ... no tool calls").
- **Probe:** `Case B` in `_con_probe2.py` (tool at `p1`, `SubagentStop` at `p2`).
- **Output:**
  ```
  Case B (trailing stop at p2 with tool at p1): spans= [('tool.exec', 'subagent', '1', ...), ('agent.run', 'subagent', '1', ..., 'start-missing'), ('agent.run', 'main', '1', None, 'derived')]
  ```
- **Fix suggestion:** Note "(or its earliest tool's turn if it ran tools)" in `SPEC.md:92` if keeping this precedence.

### 3. `SPEC.md` §6 end-to-end test description differs slightly from `HookLogRedelivery` assertions

- **Severity:** Info. **Blocking:** no
- **Where:** `reviews/claude-hook-log/SPEC.md:240-245` vs `observability/tests/test_claude_hook_log_delivery.py:157-188` at `20eadf8`
- **Failing scenario:** `SPEC.md` §6 states the e2e test uses a temp ledger and asserts `fleet_receipt.already_imported` and `outcome == "partial"`, whereas `HookLogRedelivery` uses `:memory:` SQLite and asserts only `deliveries[*].already_imported` (code itself returns `fleet_receipt.already_imported=True` and `outcome="partial"`, verified in `_con_probe3.py`).
- **Probe:** Inspected `test_claude_hook_log_delivery.py:157-188` and probed `deliver_snapshot` in `_con_probe3.py`.
- **Output:**
  ```
  r2 outcome: partial fleet_receipt.already_imported: True deliveries already_imported: [True, True]
  ```
- **Fix suggestion:** Align `SPEC.md:240-245` with the test or add `fleet_receipt.already_imported` assertion in `HookLogRedelivery`.

## Not checked

- Builder done notes (withheld on purpose per `HOOKLOG-r3-review-packet.md`; not read to preserve strict blindness).
- Full 746-test suite (not re-run per reviewer rules; `HOOKLOG-r3-checks.md` PASS accepted as facts; 171 targeted hook-log/live-gate tests ran and passed).
- Live `agentscope.exe` HTTP server end-to-end delivery (owned by APP lens).

## Verdict

`CLEAN`
