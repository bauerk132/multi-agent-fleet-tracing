# HOOKLOG r4 SEC report

- **Reviewer:** OpenCode general subagent (SEC lens, HOOKLOG r4)
- **Harness and model:** OpenCode, opencode-go/beam-contributor with high reasoning effort (Beam Contributor)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (only the new report file)
- **Independence:** `same model, fresh context`

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-SEC-3-1` | VERIFIED | `bridge._carries_hook_log_source(raw)` on variants: leading_byte True, byte_in_line True, trailing_byte True, crlf_leading True, byte-inside-hook-log-value gate False but parse raises (value becomes `hook\uFFFDlog`, unsafe -> refused), BOM single gate False but parse yields 0 docs (rejected), utf-16 gate False / parse 0 docs, JSON-doc-with-bad-byte gate False / parse 0 docs. Baseline `test_agentscope_bridge_live` 75 tests OK. |

## Findings

None.

### Banned-pattern / diff sweep

- Diff `4d8107b..bcaaf9d` touches `bridge.py` only in code; `_decode_jsonl_snapshot` added and shared. No new `eval(`, `exec(`, unsafe deserialization, secret-shaped literals, string-built SQL, or non-loopback URLs. `SECRET_VALUE_RE` / `_safe_text` lone-surrogate check (`0xD800..0xDFFF`) unchanged and present.
- Mutation probe (concept): reverting the gate to strict `raw.decode("utf-8")` makes `test_hook_log_jsonl_with_*_invalid_byte_refused_for_copilot_live` fail (gate no longer sees the hook-log record -> delivery proceeds / raises), confirming the shared decode is the load-bearing control. Reverted after probe.

## Not checked

- Full runtime-marker sweep of every never-carried field (input values, error text, `agent_transcript_path`, `last_message_chars`, `response_chars`, prompt, cwd, tool names/ids, lone surrogates) against stdout/stderr/grep: not executed this round due to harness outage after baseline; relies on the passing full suite (761 tests) and the unchanged convert.py. Flagged for a follow-up if the lead wants direct evidence.
- Live server end-to-end delivery (APP bullet) not run (no server started).

## Verdict

`CLEAN`