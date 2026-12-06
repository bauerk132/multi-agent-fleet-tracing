# HOOKLOG r6 CON report

- **Reviewer:** CON lens worker, HOOKLOG review round 6 (G3)
- **Harness and model:** Claude Code subagent, Claude Sonnet 5.5 (claude-sonnet-5-5)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (all probes ran in `%TEMP%\HOOKLOG-r6-CON`, a `git archive 5a230b0` copy; I also patched `bridge.py` there for one probe and restored it)
- **Independence:** `same model, fresh context`

Setup proof: `PYTHONPATH` pointed at the copy. `claude_hook_log.__file__` and `agentscope_importer.__file__` both resolve under `C:\Users\kbaue\AppData\Local\Temp\HOOKLOG-r6-CON\observability\`. Packet facts checked: both SHAs match; `87fa7bc..5a230b0` is exactly four files (CONTRACT.md, claude_hook_log/README.md, two test files); no non-test `.py` changed since `bcaaf9d`; `convert.py:465` iterates `set(pre) | set(post)`; `:484` is the earliest-tool compare; `:494` and `:666` are the redundant expressions; HEAD `788c132` adds only the two r6 packet and checks files. No stale packet fact.

## Verification of table rows

None. There are no CON-owned rows this round (the rows to verify belong to TST, HON and ZOO).

## Acceptance bullet: matching end to end through `convert`

Each case was built as synthetic JSONL and run through the real `convert`. Output lines are `(labels, turn/parent)`.

| Case | Probe output (head) | Result |
|---|---|---|
| one-to-one | `subagent:Explore/eab2 ('parent-inferred','c1')`; counters inferred 1 | OK |
| two parallel same-type calls + two Starts | both `parent-ambiguous`; ambiguous 2, inferred 0 | OK |
| one call + two Starts | both `parent-ambiguous`; ambiguous 2 | OK (see finding 4) |
| two calls + one Start | `parent-ambiguous`; ambiguous 1 | OK |
| no call | `parent-unmatched`; unmatched 1 | OK |
| only candidate made by itself | `parent-unmatched` | OK |
| only candidate made by its child | X and Y both `parent-unmatched` (unmatched 2) | OK |
| only candidate made by its grandchild (tight timing, p2) | all three withdrawn to `parent-unmatched` | OK |
| lasso cycle (tail W called by loop A<->B) | all three `parent-unmatched`, inferred 0 | OK (see finding 3) |
| chain control, no loop | all three `parent-inferred` | OK |

Only a one-to-one, causally possible match gets `parent-inferred`.

Boundary probes:

- **Brute force (p8):** 30,000 random sessions, `match_subagent_parents` + `withdraw_cyclic_parents` against a brute-force reference. Output: `trials 30000 mismatches 0 trials with a withdrawal 364`.
- **Window (p3):** exactly 10.000000 s before and +1.000000 s after are inside; 1 microsecond past either is outside; 401 random bases, 0 mismatches.
- **Caps (p4):**
  - 10,000 spans OK; 10,001 gives `too_many_spans`.
  - Input of exactly 16 MiB OK, +1 byte gives `input_too_large`; the same across two files: `two files total=CAP+1: 2 {"error": "input_too_large"}`.
  - tool name 128 carried, 129 unsafe; `tool_use_id` 256 carried, 257 unsafe.
  - `agent_type` 119 gives role 128 (kept); 120 and longer give the fallback role.
- **Empty and one:** an empty file gives `{"error": "no_spans"}`, exit 1; a single Pre gives `['agent.run', 'tool.exec']`, `lines_used` 1, exit 0.
- **Determinism (p9):** 40 shuffles across 8 `PYTHONHASHSEED` values gave one output hash. Split-concat equals the single file; `--session` equals the filtered file.
- **Counters (p6):** the identity `lines_read == lines_unreadable + events_ignored + duplicate_lines + conflicting_duplicates + lines_other_sessions + lines_used` held with and without `--session`.
- **CLI (run):** every README refusal code and exit code matched. `output_exists` came before the input read; `session_invalid` came first; bad args print `error: invalid arguments`, exit 2.
- **Live gate (p10):**
  - `copilot` and other producers refused hook-log.
  - Token key, `llm.call`, mixed source, extra field and an invalid byte each refused, with 0 ledger spans.
  - A valid array under `claude-code` was accepted.
- **Durations, surrogates, rollup:** every README `durations_ignored` case and boundary matched. A lone surrogate in the six listed fields counts the line unreadable; other fields do not. A key-order-only duplicate counts as `conflicting_duplicates`. Turn status rollup error > cancelled > ok > unknown, as in SPEC.
- **Growth against the real ledger (CONTRACT §9; p7/p7b):**

  | Case | Ledger result |
  |---|---|
  | G1 new turn only | `duplicate_span` only, no conflict |
  | G2 turn gains a tool | 1 `span_conflict` (the turn) |
  | G3 parent-inferred subagent gains Stop | only the subagent conflicts; the turn does not move |
  | G3b subagent under the turn gains Stop | subagent and turn conflict |
  | G4 Pre gains Post | tool and turn conflict |
  | G5 new turn after an open turn | `duplicate_span` only |
  | G6 subagent gains a tool | new span only |

### Claims checked against the head (SPEC §2-§6, CONTRACT §9, three READMEs)

Checked and matching the code:

- SPEC §2 stdlib only, no `agentscope_importer` import from `claude_hook_log`.
- SPEC §3: span kinds, full MCP tool names, no inputs carried, role fallback, tool start = Post `ts` minus `duration_ms` clamped to `[0, end]`.
- SPEC §4: self-call exclusion, window, one-to-one rule, cycle withdrawal.
- SPEC §5: the exit-code table, one trace per session.
- CONTRACT §9: bridge sets equal `_vocab` (9 keys, 6 labels); caps; growth cases above, except the parenthetical in finding 4.
- `claude_hook_log` README: refusal codes equal the codes in the code; counter names equal `COUNTER_NAMES`; `durations_ignored` cases; turn rule for each span kind; Usage; exit codes.
- Importer README: 10,000 spans and 16 MiB bounds match the converter caps.
- `observability/README.md`: package listing.

Contradicted or narrower than the code: findings 2, 3 and 4 below.

## Findings

### 1. Live delivery of a session the converter accepts times out and is reported as a transport failure, although the server imported it

- **Severity:** Medium. **Blocking:** no
- **Where:** `observability/agentscope_importer/bridge.py:1622` (`opener.open(request, timeout=5)`) at `5a230b0`. The line is not in this diff (it is base line 1600), but the hook-log cap and docs are.
- **Failing scenario:** a session with 5,001 spans (well under the 10,000 cap) is converted, then delivered with `--live --producer claude-code`. The server needs more than 5 s to answer the single POST, so the client reports `server_unavailable` / "AgentScope transport failed". The server finished the import anyway: re-delivering with a patched timeout returns `already_imported`.
- **Probe:** synthetic sessions of N Pre-only tool spans (+1 turn), real AgentScope server on port 18861, `deliver --live --producer claude-code`, fresh ledger dir each time. Then `timeout=5` changed to `120` in my copy only, same files, new ledger dir.
- **Output:**

  ```
  N=500   spans 501    upload 303,989 B    2 s   partial (delivered)
  N=1500  spans 1501   upload 910,490 B    5 s   partial (delivered)
  N=3000  spans 3001   upload 1,820,990 B  13 s  partial (delivered)
  N=5000  spans 5001   upload 3,034,990 B  21 s  server_unavailable "AgentScope transport failed"
  cap     spans 10000  upload 6,069,383 B  31 s  server_unavailable (same)
  timeout=120: N=5000 -> already_imported (span_count 5001)
  timeout=120: cap    -> already_imported (span_count 10000)
  ```

  The failure entry in the `failures` list carries an `agentscope_run_id`, so the run exists. The original is restored (`grep` shows `timeout=5` again).
- **Impact:** the README and CONTRACT advertise a 10,000-span cap but say nothing about a delivery timeout. A long session that passes `convert` can show a false failure, and the natural retry then reports `already_imported`. The threshold depends on server speed; this machine is Windows ARM64.
- **Fix suggestion:** make the timeout scale with `upload_bytes` or configurable, or document the practical limit and that `server_unavailable` can follow a completed import.

### 2. SPEC is stale on status and on what a grown session records

- **Severity:** Low. **Blocking:** no
- **Where:** `reviews/claude-hook-log/SPEC.md` header ("Not implemented") and §5 item 3 ("records `span_conflict`").
- **Failing scenario:** growth by new turns only (G1, G5) records `duplicate_span` and no conflict; CONTRACT §9 says so; SPEC says `span_conflict` unconditionally.
- **Probe:** p7/p7b, real ledger. G1 output: `duplicate_span` only, 0 `span_conflict`.
- **Fix suggestion:** one-line edit to SPEC §5.3, and drop "Not implemented".

### 3. Lasso tail withdrawal is wider than the docs say

- **Severity:** Low. **Blocking:** no
- **Where:** `convert.py` `withdraw_cyclic_parents`; SPEC §4 (line ~159) and CONTRACT §9.
- **Failing scenario:** tail W is called by loop member A (A and B call each other). The docs describe withdrawing an edge back to the subagent itself or above it in the caller chain. The code also withdraws W, which is not on the loop.
- **Output (p2 case 6):** `W/3c94 parent-unmatched; XA/245b parent-unmatched; XB/39f1 parent-unmatched`; inferred 0. 30,000-trial brute-force fuzz agrees with the code, so it is by design.
- **Fix suggestion:** say "or any chain that reaches a loop".

### 4. Several doc definitions are narrower than the code

- **Severity:** Low. **Blocking:** no
- **Where, and the failing scenario for each:**
  - CONTRACT `parent-ambiguous` ("more than one Agent call could be the parent") omits one call + two Starts, which is also `parent-ambiguous` (case 3 above).
  - README `role_fallbacks` ("missing or unsafe") omits a safe `agent_type` of 120-128 chars whose composed role would exceed 128. Output (p4): `agent_type len 120 role len 8 fallback: 1`.
  - CONTRACT §9 "(and the turn above it, whose end moves)" holds only when the subagent's parent is the turn (G3b), not when it is `parent-inferred` (G3: the turn does not move).
  - The candidate text omits the `general-purpose` default for an Agent call with no `subagent_type`.
- **Fix suggestion:** word each sentence to match.

### 5. A subagent whose Stop is stamped before its Start is emitted with end before start

- **Severity:** Low. **Blocking:** no
- **Where:** `convert.py:500`, `:512`, `:648` (agent spans are not clamped; tool spans are, at `:605`).
- **Failing scenario:** Stop `ts` one second before Start `ts` (hook skew) gives an agent span with a negative duration.
- **Probe:** p11 through the real importer. Output: `subagent span start/end ns: 1796119203000000000 1796119202000000000 end-start ms: -1000.0`; importer note `end_before_start ... duration treated as unknown`; quality `warnings`.
- **Fix suggestion:** clamp like tool spans, or label and document it.

### 6. `output_too_large` is documented but cannot be reached from the CLI

- **Severity:** Info. **Blocking:** no
- **Where:** `claude_hook_log/README.md` refusal table; `convert.py` output cap.
- **Probe:** a 10,000-span session (the span cap) serializes to 6,604,413 bytes against the 16 MiB (16,777,216) cap, ratio 0.394. The 10,000-span cap always trips first.

### 7. The matcher does not require the call's maker to have started

- **Severity:** Info. **Blocking:** no
- **Probe (p13):** A makes the call at 0 s but A's Start is at 20 s; B starts at 0.3 s. Output: `subagent:Y/39f1 ('end-missing+parent-inferred','cB')`. The docs claim only cycle exclusion, so nothing is contradicted; recorded for completeness.

## Not checked

- Done-note accuracy: the packet withholds it from this worker, so I did not read it.
- Full-suite re-run (the checks file is the fact: PASS, 770 tests), mutation testing (TST), the stress fixture timing and the app readback (APP).
- Whether the timeout threshold holds on a faster or slower machine than this one (only measured here).
- `output_too_large` beyond the size measurement above.

## Verdict

`NOT CLEAN`. Counts: blocking 0, Medium 1, Low 4, Info 2. The only reason is the Medium in finding 1 (G3 rule: no Medium).
