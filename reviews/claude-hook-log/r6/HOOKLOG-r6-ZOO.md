# HOOKLOG r6 ZOO report

- **Reviewer:** ZOO lens worker, round 6 (G3)
- **Harness and model:** Claude Code subagent, Claude Sonnet 5.5 (claude-sonnet-5-5)
- **Fresh context:** yes
- **Read another report before writing:** no
- **Edited anything in the repo:** no (this report is the only file written)
- **Independence:** `same model, fresh context`

Probes ran in `%TEMP%\HOOKLOG-r6-ZOO`, extracted with `git archive 5a230b0`.
Module origin check (PYTHONPATH = the copy's `observability`):

```
...\Temp\HOOKLOG-r6-ZOO\observability\claude_hook_log\convert.py
...\Temp\HOOKLOG-r6-ZOO\observability\agentscope_importer\bridge.py
```

AgentScope server: `agentscope.exe serve --port 18865`, data dir inside the copy,
token passed only through `AGENTSCOPE_TOKEN` and masked in all output.

## Verification of table rows

| Row | Result | Probe and its output |
|---|---|---|
| `HOOKLOG-ZOO-5-1` | VERIFIED | README Usage line 20: "Import only sessions that are closed. There is no session-end signal, and re-importing a session that has grown makes a second AgentScope run. See `agentscope_importer/CONTRACT.md` §9." Each clause run. (a) No end signal: a log with a `SessionEnd` and a `Stop` line added to a one-turn session converts with `events_ignored: 2, lines_read: 4, lines_used: 2, spans_written: 2`, so a closed session looks the same as an open one. (b) Second run: case c1 (below) gave AgentScope `run_cc97975d10366890` for v1 and `run_7bcc7b955b3366d9` for the grown v2; Fleet run ids `run_e7abbc42350ec49a` and `run_13dabdb65c4ee10a`. (c) The `CONTRACT.md` §9 pointer resolves; the section exists at line 288. (d) Neighbouring Usage claims: a second convert onto the existing `--out` prints `{"error": "output_exists"}` and exits 2; both date fixtures in one call convert to 48 spans, 2 sessions. |
| `HOOKLOG-ZOO-5-3` | VERIFIED (with two wording Lows, findings 1 and 2) | Every growth case §9 names was built (synthetic, one session, v1 then grown v2). Each was converted with the real `claude_hook_log convert`, then delivered with the real `deliver --live --producer claude-code` into a fresh data dir (real Fleet ledger), then v2 was delivered again. Table below. The ledger kept the older version in every case. Read from `agentscope-ledger.sqlite3`: c2 stored turn `end_ns` 1796464801200000000 (v1) and the v2 end was 1796464803200000000; c3b stored subagent `status=unknown`, `end_ns=None` (v1), where v2 has `ok` and an end. |

Growth cases, real convert plus real ledger (`fleet_receipt.warning_codes` of the v2 import):

| Case | v1 to v2 span diff (convert output) | v2 ledger notes | §9 claim | Result |
|---|---|---|---|---|
| c1 new turn only | new: turn 2 and its Bash; changed: none; unchanged: 2 | `duplicate_span: 2`, no `span_conflict` | "`duplicate_span` for the old spans and no conflict" | matches |
| c2 turn gains a tool | new: Bash; changed: turn 1 (`endTimeUnixNano` moves); unchanged: Bash | `duplicate_span: 1, span_conflict: 1` | "`span_conflict` for each changed span" | matches |
| c3 subagent gains Stop (Agent call already has its Post in v1) | changed: subagent only (`end-missing` label gone, `status` unknown to ok, end set); turn unchanged | `duplicate_span: 4, span_conflict: 1` | "subagent gains its Stop (and the turn above it, whose end moves)" | subagent conflicts; the turn does not move here, so the parenthesis is not always true |
| c3b same, Agent call still open in v1 (the natural mid-run snapshot) | changed: subagent, Agent tool span (gains its Post), turn (end moves) | `duplicate_span: 2, span_conflict: 3` | as above | 3 conflicts; the Agent tool span is not named |
| c4 unchanged | none | v2 `already_imported: true`, no notes | not claimed | idempotent |

Re-delivering the same v2 a second time gave `already_imported: true` with the same
run ids and the same notes in every case, matching "idempotency is per delivery".

## Acceptance bullet: one run per session, turn/tool/subagent spans, labelled inferred parent, no inputs

Probe: convert `claude_hook_log_synthetic.jsonl` and `claude_hook_log_synthetic_day2.jsonl`
in one call, deliver live, read back `/api/v1/runs/<id>` and `/spans` from my own server.

```
spans_written 48; sessions [...0551, ...0552]; deliver rc=0, failures [], outcomes [('partial', True), ('partial', True)]
run_614242e45057caa3 (session 0551): 42 spans {'agent.run': 21, 'tool.exec': 21}
run_baf6de1c58c40973 (session 0552):  6 spans {'agent.run': 2, 'tool.exec': 4}
orphans 0 in both; roots are the turn spans only (6 and 2)
parent labels read back: parent-inferred 4, parent-ambiguous 2, parent-unmatched 1 (matches the converter counters 4/2/1)
inferred subagents hang under the tool.exec "Agent" span; ambiguous and unmatched hang under the turn
input_payload None x48, output_payload None x48, model None x48; the planted CANARY string: absent
```

Result: two sessions gave two runs, one each; turn (`agent.run`/main), tool (`tool.exec`)
and subagent (`agent.run`/`subagent:<type>`) spans are present; the inferred edge is labelled and
the other two outcomes keep the turn as parent; no input, output or model is stored. The top-level
`outcome: partial` on a clean delivery is the settled known gap.

## Findings

None blocking. Two Low, one Info.

### 1. CONTRACT §9 counts the ledger notes and the changed spans loosely

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/agentscope_importer/CONTRACT.md:~96-104` (§9 Known gaps, "No session-end signal") at `5a230b0`
- **Failing scenario:** the text says the ledger "records one note per span of the second import", and that a subagent gaining its Stop changes "the turn above it". Real output: c1 re-import has 4 spans and 2 notes (a new span gets no note); c2 has 3 spans and 2 notes; c3b changes three spans (subagent, turn and the Agent tool span that gains its Post), and the text names two.
- **Probe:** `drive.py` (convert v1, v2, deliver v1, v2, re-deliver v2) for c1, c2, c3, c3b; counts of `warning_codes`.
- **Output:**

  ```
  c1  v2 warning_codes {'duplicate_span': 2}                      (4 spans in v2)
  c2  v2 warning_codes {'duplicate_span': 1, 'span_conflict': 1}  (3 spans in v2)
  c3  v2 warning_codes {'duplicate_span': 4, 'span_conflict': 1}  (turn end did not move)
  c3b v2 warning_codes {'duplicate_span': 2, 'span_conflict': 3}  (subagent, Agent tool, turn)
  ```

- **Fix suggestion:** say "one note per span already stored (a new span gets none)" and name the Agent tool span that gains its Post.

### 2. §9 lists three growth cases, but a still-open tool and a second parallel subagent also conflict

- **Severity:** Low. **Blocking:** no
- **Where:** `observability/agentscope_importer/CONTRACT.md:~96-104` at `5a230b0`
- **Failing scenario:** an open tool that gains its Post (c6: two `span_conflict`, the tool and the turn) and a second same-type subagent started later (c5: the first subagent changes from `parent-inferred` to `parent-ambiguous` and its parent moves from the Agent call to the turn, one `span_conflict`) are not named. The general sentence "`span_conflict` for each changed span" does cover them, so this is a completeness gap, not a false statement.
- **Probe:** same driver, cases c5 and c6.
- **Output:**

  ```
  c5 v2 warning_codes {'duplicate_span': 3, 'span_conflict': 1}  changed subagent: 'end-missing+parent-inferred' -> 'end-missing+parent-ambiguous', parentSpanId changed
  c6 v2 warning_codes {'duplicate_span': 1, 'span_conflict': 2}  changed turn (end, status) and Bash (end-missing label gone, start 3.000 -> 3.100, status unknown -> ok)
  ```

- **Fix suggestion:** add "any span whose fields change, for example a tool that gains its Post or a subagent whose parent label changes".

### 3. Docs say to import only closed sessions but not how to know a session is closed

- **Severity:** Info. **Blocking:** no
- **Where:** `observability/claude_hook_log/README.md:20`
- **Failing scenario:** the README states there is no session-end signal (verified: `SessionEnd` and `Stop` lines are ignored) and says to import only closed sessions, with no practical test, such as "no new line for N minutes". The user cannot tell closed from open.
- **Probe:** see the ZOO-5-1 row (a).
- **Fix suggestion:** one line giving a quiet-time rule of thumb, or accept it as is.

## Biggest remaining risk, and whether the docs state it

Importing a session that is still running. It makes a second AgentScope run for the same
session with no marker linking the two runs, and the Fleet ledger keeps the older, partial copy
of every changed span (c3b: the ledger still holds the subagent as `unknown` with no end, while
the newer AgentScope run has it `ok`). The docs state this in two places: README Usage line 20 and
CONTRACT §9 (including "keeps the older version"). What the docs leave out is how to
recognise "closed" (finding 3). The second risk, an inferred parent that can change as later
subagents appear (c5), is covered by "inferred, not native" and the Known gaps, and is stated.

## Not checked

- The other lens bullets (CON, SEC, HON, APP, TST) and the mutation rows `HOOKLOG-TST-4-1`, `HOOKLOG-TST-5-1`, `HOOKLOG-HON-5-1`; they are owned by other lenses.
- The 545-line stress fixture timing (APP's bullet).
- Re-checks of the settled and "verified, not changed" rows; nothing in the delta touched code, and I raised no regression.
- A live (not synthetic) hook log; not opened by rule.
- Dead-code sweep: a reference count over `claude_hook_log/*.py` found only the constants pinned by tests and the bridge (`SPAN_NAMES`, `OUTPUT_ATTRIBUTE_KEYS`, `COMPLETENESS_LABELS`) and the `Usage` string, which are intended. The copied sanitizer helpers are a declined row.

## Verdict

`CLEAN`
