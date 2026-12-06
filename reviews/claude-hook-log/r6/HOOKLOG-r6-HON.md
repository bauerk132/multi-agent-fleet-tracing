# HOOKLOG r6 HON report

- **Reviewer:** HON lens worker, HOOKLOG review round 6 (G3)
- **Harness and model:** Claude Code subagent, Claude Sonnet 5.5 (claude-sonnet-5-5)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (this report is the only new file; all probes ran in a `git archive 5a230b0` copy under `%TEMP%\HOOKLOG-r6-HON`)
- **Independence:** `same model, fresh context`

Setup proof: `PYTHONPATH` pointed at the copy's `observability/`; every probe module printed a path under `...\Temp\HOOKLOG-r6-HON\observability\claude_hook_log\` (convert.py, cli.py). Own AgentScope server on 127.0.0.1:18862, data dir inside the copy, token only via `AGENTSCOPE_TOKEN`, never printed. Synthetic data only, built at runtime.

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-HON-5-1` | VERIFIED | README line 72 now reads "a subagent with no Start (a stop with no Start, or one seen only through its tools, with no Stop either) takes the turn of its earliest tool (by first timestamp, then `tool_use_id`), even if that tool's turn is null, or its Stop's `prompt_id` when it ran no tools". Built each case through `convert_lines`: (a) tools only, no Stop, tools `y`@4 prompt P5 and `x`@5 prompt P6: subagent `turn=1`, which is P5's ordinal (the earliest tool's), `end-missing+start-missing`. (b) Stop with prompt P9 plus tool `z`@3 with null prompt plus tool `y`@4 prompt P5: subagent `turn=0`, no P9 turn span (the Stop's id is ignored, a null earliest tool wins as the README says). (c) Stop only with P9: `turn=1` (P9's). (d) Stop only, no prompt: `turn=0`. (e) Tie: same ts, `c`/P2 and `b`/P1: subagent turn is P1's under `PYTHONHASHSEED` 0, 1 and 2 (`seed 1 [(None,'1')]`, `seed 2 [(None,'1')]`). (f) Start with null prompt plus Stop P9: `turn=0` (Stop ignored). (g) tool Pre null / Post P: tool `turn=1` (Post's); Pre P1 / Post P2: Pre's. The 12-line mixed file also hit A5 (tools only, earliest tool null): `agent.run subagent turn 0 end-missing+start-missing`, as written. |

Rows owned by other lenses (TST-4-1, TST-5-1, ZOO-5-1, ZOO-5-3) were not probed here. Settled and "verified, not changed" rows were not regressed in anything I touched (no code file changed since `bcaaf9d`; the checks file confirms).

## What I ran for the HON bullet

1. **Mixed file hitting every counter** (generator in my copy, 47 physical lines, one session `1111...` plus 3 lines of session `2222...`, expectations written beside each line as I built it). With `--session 1111...` the CLI printed, and my expectations matched exactly, for all 18 counters:
   `conflicting_duplicates 3, duplicate_lines 1, durations_ignored 3, events_ignored 2, inputs_not_carried 5, lines_other_sessions 3, lines_read 47, lines_unreadable 10, lines_used 28, null_prompt_lines 5, parent_ambiguous 1, parent_inferred 1, parent_unmatched 3, role_fallbacks 2, tool_name_missing 2, tool_name_unsafe 1, tool_use_id_unsafe 1, trailing_stops 1, spans_written 32`.
   Without `--session`: `lines_other_sessions 0, lines_used 31, null_prompt_lines 6, trailing_stops 2, spans_written 36`, the other 3 session lines now used (expected).
2. **Line identity, exact.** With session: `47 = 10 + 2 + 1 + 3 + 3 + 28`. Without: `47 = 10 + 2 + 1 + 3 + 0 + 31`. Then a 400-seed fuzz (random events, ids, timestamps, durations, prompt ids, blank and garbage lines, planted duplicates; filters none, lowercase and uppercase-origin session): the identity held in every run, `lines_read == len(lines)`, and an independent re-count of `null_prompt_lines`, `inputs_not_carried` and `durations_ignored` agreed, as did `parent_*` total vs the number of Start-bearing subagent spans. Output: `fuzz failures: 0`.
3. **Real fixtures against the input.** Both synthetic fixtures (70 physical lines per `wc -l`): printed `lines_read 70, lines_unreadable 5, duplicate_lines 1, conflicting_duplicates 2, lines_used 62, inputs_not_carried 47, null_prompt_lines 2, trailing_stops 3, spans_written 48`. An independent re-count (plain json, no import of the converter) gave `unread 5, dup 1, inputs 47, nullprompt 2, groups 62, conflicting 2, trailing 3`. Identity: `70 = 5 + 0 + 1 + 2 + 0 + 62`.
4. **Counter wording vs behavior.** `durations_ignored` (string, bool, -1, 1e11, list counted; null not counted; Pre, Post and Failure only), `inputs_not_carried` (null `input` counted), `null_prompt_lines` (non-string and empty counted, counted on a conflicting line), `tool_name_missing` (empty name), `tool_name_unsafe` ("has space", 129 chars; 128 passes), `tool_use_id_unsafe` (256 passes, 257 flagged), `trailing_stops` (typed Stop with no Start counts here, not under `role_fallbacks`), `parent_*` (final label after the cycle guard), and unmapped event with a bad `ts` is unreadable, not ignored: all as the README says. One mismatch: finding 1.
5. **Turn per span kind vs the README:** see the HON-5-1 row; tool, Start-bearing, Stop-only and tools-only subagent, `turn.id="0"` and the `parent-inferred` hang-under-tool case (mixed file: `subagent:reviewer ... parent-inferred` has parent = the `ag1` tool span) all as written.
6. **Exit codes and refusals vs the README table**, each run through `python -m claude_hook_log`: `output_exists` 2 (also checked before inputs are read), `session_invalid` 2 (no file written), `input_unreadable` 2 (missing path and a directory), `no_spans` 1 for an empty file, a junk-only file and an other-session-only file (no file written), no args / missing `--out` / unknown flag: `error: invalid arguments` exit 2 (stderr, no value echoed), `output_unwritable` 2 (out dir missing). `input_too_large`: exactly 16 MiB gives `no_spans` exit 1, 16 MiB + 1 gives `input_too_large` exit 2; two files of 1 byte + (16 MiB - 1) pass, 1 byte + 16 MiB refuse. `too_many_spans`: 9,999 tool lines (+1 turn = 10,000 spans) exit 0, 10,000 tool lines (10,001 spans) `too_many_spans` exit 2. `internal_error` and `output_too_large` could not be reached with real input (a 1,500-deep nested line is read fine; 100,000-deep is counted `lines_unreadable`, not an error); I forced each through `cli.main` (patched `serialize` raising, then `MAX_OUTPUT_BYTES=10`): `{"error": "internal_error"}` and `{"error": "output_too_large"}`, both exit 2, no output file, no `.tmp` left, nothing about the cause printed. `--help` prints usage and exits 0 (not in the README table; not a bad-argument case).
7. **Deliver output against AgentScope.** `convert` of both fixtures, `deliver --live --producer claude-code` on port 18862: two deliveries, `span_count` 42 and 6, `verified true`, `failures []`. Readback of `/api/v1/runs/<id>/spans?limit=200`: 42 and 6 spans held (48 = `spans_written` = `fleet_receipt.stats.spans`). Every span's `native_id` matched a source span; statuses matched (`ok 39, error 4, unknown 4, cancelled 1`); `started_us`/`ended_us` equal the source nanos / 1000 or are both null; `input_payload` and `output_payload` null on every span. Re-delivery: both deliveries `already_imported true`, `fleet_receipt.already_imported true`, 3 runs listed total (no new run). The mixed file (32 spans, with missing and unknown pieces) delivered as `verified true`, 32 spans held, completeness labels equal source on every span; its receipt carried 3 `tool_name_missing` warnings (finding 3). Top-level `outcome: partial` appears on a first and a repeat delivery; settled (CONTRACT §9 / packet), not re-reported.

## Findings

Most severe first. No Critical, High or Medium.

### 1. README says `role_fallbacks` counts an "unsafe" `agent_type`, but a safe 120 to 128 character type also counts

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/claude_hook_log/README.md:74` at `5a230b0` (code `convert.py:494`)
- **Failing scenario:** `SubagentStart` with `agent_type` of 120 `a` characters (passes the safe-text check) → the role `subagent:aaaa...` is 129 characters, over the 128 cap, so the role becomes `subagent` and `role_fallbacks` is 1. The README says the counter counts only a Start "whose `agent_type` is missing or unsafe". SPEC §3 says "the composed role is capped at 128 chars; otherwise the role is `subagent` (counted)", so the SPEC is right and the README is incomplete. The count itself is true; the explanation of why a Start was counted is not.
- **Probe:** `convert_lines` with one Start per `agent_type` length, printing `safe_text(type)`, role length and `role_fallbacks`.
- **Output:**

  ```
  type len 119 role len 128 role_fallbacks 0 safe_text(type) True
  type len 120 role len 8   role_fallbacks 1 safe_text(type) True
  type len 128 role len 8   role_fallbacks 1 safe_text(type) True
  type len 129 role len 8   role_fallbacks 1 safe_text(type) False
  ```

- **Fix suggestion:** README: "whose `agent_type` is missing, unsafe, or so long that `subagent:<type>` exceeds 128 characters".

### 2. Info: a derived turn span can have no times and status `unknown` when a subagent's own tools carry another turn's `prompt_id`

- **Severity:** Info. **Blocking:** no
- **Where:** `convert.py:546-552, 660-678` at `5a230b0`
- **Failing scenario:** `SubagentStart` with null `prompt_id` plus a subagent-scope tool with `prompt_id` P: the tool span says `turn.id=1`, its parent is the subagent (turn 0), so turn 1 has no member and shows status `unknown`, no start, no end, while it holds a real tool call. Same class as the declined HOOKLOG-HON-3-4 (empty `unknown` turn); the trigger here is a Start-less or null-prompt subagent whose tools sit in another turn, not an inferred cross-turn parent. The README rule for which turn a span gets is followed exactly. The mixed file reproduced it (`mixed turn 5: unknown None None`).
- **Probe:** `convert_lines` on Start(null prompt) + subagent tool(P).
- **Output:**

  ```
  tool turn.id 1 parent is agent
  turn 1 status unknown start None end None
  turn 0 status unknown start 1767225601000000000 end None
  ```

- **Fix suggestion:** none needed beyond the existing HON-3-4 decision; optionally cover this trigger in that note.

### 3. Info: `convert` counts a tool name that fails the safe-text check as `tool_name_unsafe`, but the Fleet receipt calls every nameless tool span `tool_name_missing`

- **Severity:** Info. **Blocking:** no
- **Where:** converter counters vs `agentscope_importer` warnings
- **Failing scenario:** the mixed file printed `tool_name_missing 2, tool_name_unsafe 1`; delivery returned `warning_codes ['tool_name_missing','tool_name_missing','tool_name_missing']`. The omitted name is absent in the output, so "missing" is not false, and the two counters are not documented as the same thing. Only a reader who compares the two outputs sees 2 + 1 turn into 3.
- **Probe:** `deliver --live --producer claude-code` of the mixed output, read `fleet_receipt.warning_codes`.
- **Output:** `.fleet_receipt.warning_count 3`, `warning_codes ['tool_name_missing', 'tool_name_missing', 'tool_name_missing']`.
- **Fix suggestion:** none; at most one README sentence that the receipt lumps both under `tool_name_missing`.

## Not checked

- `internal_error` and `output_too_large` with organically produced input: not reachable (output stays under about 9 MB at the 10,000-span cap); checked with forced failures only, as stated above.
- `span_id_collision` (needs a 64-bit hash collision; owned by TST via patching).
- Deliver exit codes: the importer README has no exit table to compare against; I only confirmed exit 0 on `verified true` deliveries.
- A UI: this change has none.
- CONTRACT §9 claims about grown-session ledger notes (ZOO-5-3's row), parent matching (CON), mutation strength (TST).

## Verdict

`CLEAN`
