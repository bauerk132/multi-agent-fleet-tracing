# Claude Code hook-log import — spec (rev 2, for Kyle)

**Status:** Kyle **approved Rev 2 for build on 2026-12-04**. The implementation was reviewed at
`5de18777028476612262b7f34d3930c4d8d2cf03` and merged in PR #1. Rev 1 was reviewed by a Fable 5.2 (high) subagent,
verdict REVISE. Each finding (R-01..R-11) is resolved below and
listed in §9. Kyle decided §3.1 (MCP tool names): option A.
**Branch:** `claude/claude-hook-log-import-2472a4` (fast-forwarded
from `main` to `staging` 443c96f, because `main` has no
`agentscope_importer`).

## 1. What it does

It converts the async tool-call hook logs that Claude Code writes
(`~/.claude/tool-logs/<project>/<date>.jsonl`, producer
`job-search/.claude/hooks/log_tool_calls.py` @ 81a149d) into the flat
fleet v1 span array that the existing AgentScope bridge accepts. Then
it imports them with:

```
python -m claude_hook_log convert <day1.jsonl> [<day2.jsonl> ...] [--session <uuid>] --out <out.json>
python -m agentscope_importer deliver <out.json> --live --producer claude-code --data-dir <dir> --server http://127.0.0.1:<port>
```

Each Claude Code session becomes one AgentScope run. `convert`
accepts several files because the logs are split by local date, and
a session can cross midnight (R-07).

## 2. Where it lives (decision)

**In this repo:** a new package `observability/claude_hook_log/`
(stdlib only, laid out like `claude_code_plugin/`).

Options weighed:

- **New AgentScope ingest adapter: rejected.** It changes that
  product's repo, under its own review. Raw hook lines, including the
  redacted-but-still-personal `input` values, would reach
  AgentScope's process before anything strips them. And it loses the
  Fleet ledger, the allowlist and the readback.
- **Existing M7-B OTel path for the same sessions: not a
  replacement (R-09).** It gives native parentage, tokens and model.
  But it needs Claude Code telemetry switched on and a receiver
  running during the session. The hook logs already exist for every
  session in `job-search`, so this importer covers sessions OTel
  never saw. The two can coexist: spans say which one they came from
  (`observation.source`).
- **Extending Kyle's hook: follow-up, not this task (R-09).** The
  hook lives in the job-search repo, which this task must not edit.
  Logging `UserPromptSubmit`/`Stop`, for real turn and session
  bounds, and the spawned agent id from the Agent tool's response,
  for a native subagent edge, would remove two of the gaps in §5.
  Proposed as a follow-up.

**Changes to existing code (all in `agentscope_importer/bridge.py`),
each with tests (R-02, R-10):**

1. The live gate (`_check_live_claude_code_spans`) accepts
   `observation.source` in `{"otel-export", "hook-log"}`, and still
   only with `--producer claude-code`. No new producer: run metadata
   keeps `producer: claude-code`, and every span's
   `observation.source` says which path it came from.
2. **Per-source subset:** a `hook-log` span may use only span names
   `{agent.run, tool.exec}` and only the keys this converter emits
   (`agent.name`, `agent.role`, `session.id`, `turn.id`,
   `observation.source`, `observation.completeness`,
   `gen_ai.tool.name`, `gen_ai.tool.call.id`, `error.type`). It
   cannot borrow `llm.call`, `hook.exec` or token keys from the OTel
   path.
3. **No mixed arrays:** one snapshot must be all `otel-export` or all
   `hook-log`.
4. A pin test, like the existing one, keeps the bridge's hook-log
   lists equal to the converter's `_vocab.py`.

## 3. Mapping

All input lines are read first, then grouped. Nothing is paired while
streaming, because the async hooks write lines out of order. Output
order depends only on content, not on line order (R-10, R-11).

| Hook log | Fleet span (then canonical via existing mapper) | Notes |
|---|---|---|
| `session_id` (UUID) | `traceId` = the UUID without dashes (32 hex); `session.id` = the UUID | One run per session. A non-UUID `session_id` makes the line unreadable (counted). |
| `prompt_id` | one **turn span**: `agent.run`, `agent.role=main`, `turn.id`=decimal string of the 1-based ordinal by first timestamp, `observation.completeness=derived` | The hooks mark no turn bounds, so turn times are the min and max of its members. Ordinals count only turns with hook events (documented). Turn status: error if any member is error, cancelled if any is cancelled, ok if all are ok, otherwise unknown. Null `prompt_id`: the line joins a single `turn.id="0"` "unattributed" turn (counted). |
| Pre + Post/PostFailure, same `(session_id, tool_use_id)` | one **tool span**: `tool.exec`, `gen_ai.tool.name` (see §3.1), `gen_ai.tool.call.id`=`tool_use_id`, `agent.role` | Times: see §5.1. Turn = the Pre's `prompt_id`, else the Post's. Null `tool_use_id`: the line is unreadable (counted). |
| PostToolUse | status ok | |
| PostToolUseFailure, `is_interrupt=false` | status error, `error.type=ToolError` | The error **text is never carried**. |
| PostToolUseFailure, `is_interrupt=true` | status cancelled, `error.type=Cancelled` | |
| Pre with no Post | end null, status unknown, `end-missing` | |
| Post with no Pre | start from `ts − duration_ms` if usable, else null + `start-missing` | A usable `duration_ms` is a finite number from 0 to 1e10. A bad one (negative, non-numeric, NaN, infinite, too big) is ignored and counted (`durations_ignored`); the line stays readable. |
| SubagentStart..SubagentStop, same `(session_id, agent_id)` | one **subagent span**: `agent.run`, `agent.role=subagent:<agent_type>` | Turn = the **Start's** `prompt_id`. The Stop often carries the next turn's id. Status ok if a Stop was seen, else unknown + `end-missing`. `agent_type` must pass the safe-text check and the composed role is capped at 128 chars; otherwise the role is `subagent` (counted). |
| tool event with `scope=subagent` | tool span whose parent is that `agent_id`'s span | Native link: `agent_id` is on the hook line. If the agent has no Start or Stop, a start-less subagent span is made for it. |
| SubagentStop with no Start (the **trailing stops**) | subagent span, `agent.role=subagent`, start null, end = Stop `ts`, status ok, `start-missing`, parent = turn of its own `prompt_id`, or the turn of its earliest tool call when the agent ran tools | These are systematic: one closes almost every turn in the real log (7 so far), usually with `agent_type ""` and no tool calls. A typed one is handled the same way: it loses its type (role `subagent`) and is counted in `trailing_stops`. Kept and labelled. Status **ok**, not unknown, so they do not turn every turn and run to `unknown` (R-06). They get no `parent-*` label, because no match was attempted. |
| everything else (`input`, `error`, `response_chars`, `agent_transcript_path`, `last_message_chars`) | **not carried** | Metadata-only (CONTRACT §3). `input.subagent_type` is read only for matching (§4). |

**Duplicates and collisions (R-05).** Span ids must be unique before
emit, because a repeat drops the run in the mapper and refuses the
whole live snapshot.

- Byte-identical lines collapse into one, and are counted.
- Two different Pre (or Post) lines for one `(session_id,
  tool_use_id)`: keep the earliest by `(ts, canonical line bytes)`,
  count the rest as `conflicting_duplicates`.
- The same applies to Start/Stop per `(session_id, agent_id)`.
- Span ids are the first 16 hex of
  `sha256(session_id + "|" + kind + "|" + native key)`, with kinds
  `turn`/`tool`/`agent`. Before emit, a collision check refuses the
  conversion (exit 2) instead of emitting a doomed document.

Constant on every span: `agent.name=claude-code`,
`observation.source=hook-log`.

**`observation.completeness`** is new vocabulary for this source
(R-10): a sorted, `+`-joined set from `derived`, `end-missing`,
`start-missing`, `parent-inferred`, `parent-ambiguous`,
`parent-unmatched`. It is absent on a fully native, fully paired
span. The vocabulary is pinned in `_vocab.py` and documented in
CONTRACT.md.

### 3.1 MCP tool names: DECIDED, option A (Kyle, 2026-12-04) (R-03)

Kyle chose **A**: keep the full name, as an exception recorded in
CONTRACT.md for the hook-log source only. Background:

M7-B refuses `mcp__*` tool names
(`claude_code_plugin/_sanitize.py:112`), and M4 strips MCP server
names. 22 of 39 tool calls in today's real log are `mcp__*`. Options:

- **A. Keep the full name** (`mcp__hivemind__memory_write`), as an
  exception recorded in CONTRACT.md for the hook-log source only.
  Still safe-text checked and capped at 128. The destination is a
  loopback-only AgentScope on this PC. Most useful in the viewer.
  Reveals which connectors were used.
- **B. Keep only the tool part** (`mcp:memory_write`). Hides the
  connector, but actions stay readable.
- **C. Collapse to `mcp`**, matching M7-B. Safest, but more than
  half the spans become indistinguishable.

## 4. The inferred parent edge (R-01)

The hooks never say which Agent tool call started which subagent.
A wrong edge is P1 (ENGINEERING_STANDARDS §7), labelled or not. So
the rule **refuses to guess when there is more than one answer**:

- **Candidates** for a SubagentStart S: Agent PreToolUse events P in
  the same session with `P.ts <= S.ts + 1 s` (hook clocks jitter),
  `S.ts - P.ts <= 10 s`, and `P.input.subagent_type == S.agent_type`.
  When P has no `subagent_type`, it matches only `general-purpose`
  (UNVERIFIED default; checked in verification).
- **Exactly one candidate, and that P is a candidate for no other
  Start:** parent = that Agent tool span, label `parent-inferred`.
- **More than one candidate either way** (parallel same-type
  launches): parent = turn span, label `parent-ambiguous`. No pick.
- **No candidate:** parent = turn span, label `parent-unmatched`.
- Only tools named `Agent` are candidates. A subagent started any
  other way lands in `parent-unmatched`, which is visible and
  correct.
- An Agent call made by agent X is never a candidate for X's own
  Start. In the original inferred caller graph, every edge whose caller
  chain reaches a cycle is withdrawn to the turn with `parent-unmatched`,
  including edges feeding into a cycle.

Real sample: Agent Pre :52.226 (`Explore`) and Start :52.546
(`Explore`) give one candidate each way, so `parent-inferred`. The
Agent Post at :52.596 shows a background launch, so the subagent span
outlives its parent tool span. The bridge and AgentScope accept that
(checked by the reviewer).

## 5. Known gaps and choices

1. **Timing (R-08).** Hook `ts` values are stamped by separate async
   processes. They lag the real events by about 0.3 s, and up to
   1.6 s in the sample. Using Pre→Post would inflate quick tools
   about 10× (20 of 36 sample pairs run under 30 ms natively but
   would show ≥ 280 ms). **Choice:** a paired tool span ends at Post
   `ts` and starts at Post `ts − duration_ms`, which keeps the native
   duration exact. Pre `ts` is the start only when the Post has no usable
   `duration_ms` (including when there is no Post). Turn
   and subagent spans use hook times. Every span then sits about one
   hook latency late, consistently. A tool's start can therefore land
   slightly before its subagent's hook-stamped Start; the bridge and
   AgentScope accept that.
2. **No tokens, cost or model.** Transcript enrichment is a follow-up.
3. **Sessions span files; no session-end signal (R-07).** Pass every
   date file the session touches to one `convert`. The tool cannot
   tell a session is finished, so re-importing a grown session makes
   a **second** AgentScope run. For repeated identities, the Fleet ledger
   records `duplicate_span` for unchanged spans and `span_conflict` for
   changed spans, keeping the first version. New spans get neither note. Import yesterday's and
   older files, or sessions you know are closed. `--session` selects
   one.
4. **Input content is not visible** (commands, paths). Showing it
   would need a contract revision.
5. **Parallel same-type subagents stay ambiguous** until the hook
   logs a native link (the follow-up in §2).

## 6. Tests (synthetic fixture only)

Fixture: `observability/tests/fixtures/claude_hook_log_synthetic.jsonl`,
hand-written with the real file's shape and made-up values. No line
of the real log goes into the repo. It contains:

- two sessions with interleaved lines;
- a Bash pair;
- an Agent→Explore background subagent with Glob/Read written Pre,
  Pre, Post, Post;
- a Stop carrying the next prompt_id;
- a failure and an interrupt;
- a Pre-only, a Post-only, and a Post written before its Pre;
- two parallel same-type Agent launches (`parent-ambiguous`);
- an Agent call with no `subagent_type`;
- an unmatched Start;
- untyped trailing Stops;
- a turn whose only members are start-less;
- a malformed line, an exact duplicate, and a conflicting duplicate;
- a null `prompt_id`;
- a second "date file" continuing one session across midnight;
- canary strings in `input`, `error`, `agent_transcript_path`,
  `tool_name`, `agent_type` and `subagent_type`.

Tests:

- **Pairing and order:** out-of-order pairing; **shuffled-line
  determinism** (byte-identical output); a multi-file session equals
  the merged single file.
- **Status:** failure and interrupt; status roll-up; untyped trailing
  stops stay ok.
- **Edge inference:** one, ambiguous, none, outside the window,
  type mismatch, jitter tolerance, no `subagent_type`.
- **Duplicates:** collapse rules and the span-id collision refusal.
- **Privacy:** canaries absent from output bytes **and** from CLI
  stdout/stderr; every emitted key and value passes the bridge's
  `validate_artifact`.
- **Gate:** the live gate accepts hook-log with producer
  `claude-code` and refuses hook-log spans carrying `llm.call` or
  token keys; mixed-source arrays are refused.
- **Drift:** pin tests keep the converter vocab and the bridge
  subset equal.
- **Real pipeline:** an acceptance test through the real AgentScope
  `import_bytes`, skipped cleanly when AgentScope/pydantic are absent,
  with null-start, multi-root and child-outlives-parent spans.
- **End to end:** `deliver_snapshot` into an in-memory ledger
  (`:memory:`) against a stub server, then re-delivery. On the second
  delivery assert `fleet_receipt.already_imported` is true and every
  `deliveries[*].already_imported` is true (R-04). The top-level
  `outcome` is `partial` both times, and the test asserts it for the
  second delivery: tree-mode runs are always `partial` in AgentScope
  (CONTRACT §7, the product ladder; the fleet receipt quality is a
  separate ladder).

## 7. Verification (real data, local only)

1. Copy today's log to the session scratchpad, outside the repo (it
   is live and keeps growing).
2. Convert it.
3. `deliver --live --producer claude-code` to a loopback AgentScope
   with a fresh data dir.
4. The bridge's readback checks run, spans and parentage. Then read
   back spans and confirm:
   - main-turn spans;
   - the Explore subagent span with Glob and Read under it;
   - `parent-inferred` on its edge, cross-checked against the
     subagent transcript's metadata only (agent id and type, never
     content);
   - untyped trailing stops labelled `start-missing`.
5. Re-deliver and expect `already_imported` on both sides (R-04).

If a later log has a parallel same-type launch, check that it shows
`parent-ambiguous`. Evidence goes to Hivemind (ids, hashes, counts),
never log content.

## 8. Build split

Kyle writes the candidate-matching core of §4 (a short function,
`TODO(human)`). The rest is built and tested here. On 2026-12-04 Kyle
handed the core back ("You write it"), so Claude wrote it.

## 9. Review resolution (rev 1 → rev 2)

| ID | Sev | Resolution |
|---|---|---|
| R-01 | P1 | Accepted: ambiguity → `parent-ambiguous`, no pick; jitter tolerance; native-link hook change as follow-up (§4, §2). |
| R-02 | P1 | Accepted, verified at `bridge.py:1930`: `--producer claude-code`; the gate change is restated as three changes (§1, §2). |
| R-03 | P2 | Decided by Kyle: option A, full MCP names, hook-log-only exception (§3.1). |
| R-04 | P2 | Accepted, verified at `bridge.py:2049`: assert per-delivery `already_imported` (§6, §7). |
| R-05 | P2 | Accepted: collapse rules, counters, pre-emit collision refusal (§3). |
| R-06 | P2 | Accepted: untyped trailing stops are status ok and carry no `parent-*` label (§3). |
| R-07 | P2 | Accepted: multi-file `convert`; no session-end signal documented (§1, §5.3). |
| R-08 | P2 | Accepted: Post `ts − duration_ms` (§5.1). |
| R-09 | P2 | Accepted: OTel path and hook extension compared (§2). |
| R-10 | P3 | Accepted: per-source subset, no mixed arrays, pin test, `turn.id` as a decimal string, capped role, content-only ordering. |
| R-11 | P2 | Accepted: test list expanded (§6). |

## 10. Build routing (model-routing-planner, pending Kyle's OK)

| # | Task | Model | Effort | Why | Needs | Done check |
|---|---|---|---|---|---|---|
| 1 | Bridge live-gate change (§2 items 1-3) + tests in `test_agentscope_bridge_live.py` | sonnet | medium | security boundary; must stay consistent with existing pins | - | bridge_live, bridge, importer suites pass |
| 2 | `claude_hook_log` package (vocab, converter, CLI) + synthetic fixture + unit tests; §4 matching core left as a `TODO(human)` stub | sonnet | medium | new code; collapse/timing rules need judgment | - | `tests.test_claude_hook_log` passes except the stubbed inference tests |
| 3 | Kyle writes the §4 matching core | Kyle | - | Learn by Doing | 2 | inference tests pass |
| 4 | Integration tests: vocab/bridge pin, e2e `deliver_snapshot` re-delivery, real `import_bytes` acceptance (skip-clean) | haiku | high | cases listed in §6; patterns exist | 1, 2 | tests pass or skip with reason |
| 5 | CONTRACT.md + README: hook-log source, MCP exception, completeness vocab | haiku | medium | doc update from a decided spec | 1, 2 | sections present; no code changed |
| 6 | Fresh review of the full diff against this spec | sonnet | high | diff-vs-spec review; never the builder | 3, 4, 5 | findings with file:line |

Not routed (Primary): real-log verification against local AgentScope, commits, Hivemind memory. No push or PR without Kyle.
Escalation: row 2 fails -> sonnet/high -> opus/high root cause; row 4 fails -> sonnet/medium.
