# Claude Code transcript token and usage import: spec (rev 3)

**Status:** rev 3 incorporates the M1 wording Kyle approved on 2026-12-07 in the M1 G3 decision record. M1 was accepted at `8c03851` on 2026-12-08, under Kyle's one-round D7 exception for that pin (decision (g) in `m1-g3-decisions.md`). D7 in the table below is unchanged for later milestones. Kyle approved rev 2 for M0 on 2026-12-06, including O1 to show cost in the AgentScope UI as a separate AgentScope task. See Review resolution (rev 1 → rev 2).
**Date:** 2026-12-06. **Task id:** `HLUSAGE` (findings rows `HLUSAGE-<LENS>-<round>-<n>`).
**Branch:** `claude/charming-golick-cc29d3`.
**Plan:** `docs/plans/HOOKLOG-token-usage-plan.md`. Option B is chosen: a separate `observability/claude_transcript_usage/` reader with a closed field allow-list writes a usage sidecar (`claude-usage/1`). `python -m claude_hook_log convert --usage <sidecar>` merges it. The bridge live gate accepts the pair `hook-log` + `transcript-usage`.
**Schema verified against:** Claude Code 2.1.309 to 2.1.335 (M0 probe, 2026-12-06).

Markers used below:

- **VERIFIED (n)**: confirmed in the M0 probe or repo check; n is the assumption number from the plan §10.3.
- **DECIDED (Qn)**: Kyle's answer, 2026-12-06.
- **DECIDED (review r1)**: coordinator decision from SPEC review r1, 2026-12-06; Kyle confirms with SPEC approval (§14.3).
- **PROPOSED**: a choice made in this spec that Kyle has not answered. Each is listed in §14.
- **UNVERIFIED**: not confirmed. Each has a decided fallback.

No real data is in this file. Only key names, counts and facts from the M0 notes.

## Changes from the plan

Where the plan and the facts disagree, this spec follows the facts.

| # | Plan said | Now |
|---|---|---|
| C1 | §3.2: reader reads `message.content[].type` and the assistant content blocks | Reader needs no content from user records. It reads only `promptId` and `tool_result.tool_use_id` there (fact 5, 12) |
| C2 | §2.4/§5.2: `promptId` may exist on transcript records; segments from a `boundary` ordinal | `promptId` exists on **user records only**. Prompt boundaries are `promptId` changes. `boundary` and `seq` leave the sidecar (fact 5, 12) |
| C3 | §10.3 #12: a prompt is told from a tool result by content type | **Wrong.** Content type is not used for boundaries (fact 12) |
| C4 | §2.5: sidechain records in the main file attributed to `agentId` | Skipped and counted. None exist in 2.1.309 to 2.1.335 (fact 4) |
| C5 | §3.5: no recursion under `--subagents-dir` | One fixed extra depth: `workflows/<run>/agent-<id>.jsonl` (fact 4, Q12) |
| C6 | §2.5: max per field, "M0 verifies" | Verified. Last-line is wrong (fact 7) |
| C7 | §5.5 default carrier: attributes `fleet.cost_micro_usd`, `fleet.cost_basis` | Native `span.cost = {amount_micro_usd, basis: "estimated"}` plus one label attribute. Needs a mapper change and `supports_cost` handling (fact 17) |
| C8 | §5.4: cache tokens assumed to pass through | Plain attributes only. Not in the `llm` block, not in receipt tokens (fact 15) |
| C9 | §6: removing an old run "depends on AgentScope features" | No delete or replace API. Fresh data dir is the only way (fact 18) |
| C10 | §3.2: sidecar row has `cost_basis` per row | `cost_basis` moves to the header. Rows carry `cost_micro_usd` only |
| C11 | §5.2: no rule for a subagent file with no hook-log span | Placement rule added (§5.4) |
| C12 | §5.5: speed and long context ignored | Flagged; cost is null for such rows (§9) |
| C13 | CONTRACT §9 wording | `CONTRACT.md` lines 316 and 378 forbid tokens and model on the hook-log source and are revised in M3 (fact 16) |

## 1. What it does and does not do

**Goal.** For a Claude Code session imported through `claude_hook_log`, AgentScope shows model, input tokens and output tokens per turn and per subagent, with cache-read and cache-creation tokens as plain span attributes. Last, it carries an **API list-price equivalent estimate** of cost. The converter's guarantee stays literally true: `claude_hook_log` never opens a transcript and never carries `agent_transcript_path`.

**Non-goals** (plan §1):

- No prompt, tool input, tool output, thinking text, file content, path or error text leaves a transcript. Not into a file, a log line, an exception, a counter or a span.
- No change to the job-search hook (`log_tool_calls.py`). Extending it stays a follow-up (Q8).
- No change to the AgentScope repo or collector. So no cost display or run-level cost sum (§9).
- No turn spans for turns without hook events. Their usage is carried as unattributed root usage (§5.5).
- No billing-grade cost, and never a statement of money spent.
- No replacement of the M7-B OTel path (Q10).
- No automatic transcript discovery (Q6).
- `cost-state` records are not read in v1 (Q11).

**How "done" is checked:**

| # | Check | Evidence |
|---|---|---|
| D1 | A synthetic session with known usage imports with exactly the expected token totals per turn, per subagent and per run | Unit and end-to-end tests; receipt `tokens_in`/`tokens_out` equal the fixture's hand-computed totals |
| D2 | Every canary in the synthetic transcripts is absent from the sidecar, the span array, stdout, stderr and the ledger file | Canary suite (§11) |
| D3 | `convert` without `--usage` is byte-identical to today: output file and stdout JSON | Pin test against the current golden output, file and stdout (§7.4) |
| D4 | `convert --usage` output with the usage spans removed is byte-identical to `convert` without it | Pin test |
| D5 | A session or subagent with no transcript shows no usage span, never a zero | Unit tests; readback shows no `llm` block |
| D6 | The live gate refuses a hook-log span carrying a token key, a usage span carrying a tool key, and a usage-only array | Gate tests in `test_agentscope_bridge_live.py` |
| D7 | Two clean G3 rounds in a row for each trust-boundary milestone | Findings table and round log |
| D8 | One real session imports locally and its token totals match an independent count | Coordinator-only check (§12); evidence is ids, hashes and counts in Hivemind |

## 2. Verified transcript facts the design relies on

Probe of Kyle's own transcripts, 2026-12-06 (key names, types and counts only): 444 files (116 main, 162 under `subagents/`, 166 under `subagents/workflows/<run>/`), 26,185 assistant records, 17,491 user records. 4 files could not be opened (Windows long path) and were skipped.

| # | Fact | Result | Evidence |
|---|---|---|---|
| 1 | `message.usage` has the four token ints | **VERIFIED (1)** | All four `int` on 26,185 / 26,185 assistant records |
| 2 | `cache_creation.ephemeral_5m_input_tokens` and `ephemeral_1h_input_tokens` exist | **VERIFIED (2)** | Both `int` on 26,185 / 26,185 |
| 3 | `message.id`, `message.model`, `requestId`, `sessionId`, `timestamp`, `type` | **VERIFIED (3)** | `message.id` is `msg_` form on 26,123 and another form on 62 (the 62 synthetic). `requestId` null on 43. `sessionId` UUID on all 149,729 records that have it. `timestamp` ISO `Z` on 101,840 / 101,840 |
| 4 | Subagent records live only in `subagents/` files | **VERIFIED (4)** | Main files: `isSidechain` false on every record, no `agentId`. Subagent files: `isSidechain` true, `agentId` equals the file-name id on 31,181 / 31,181. Workflow layout: 153 `agent-*` files plus 13 non-`agent-` files |
| 5 | `promptId` exists and equals the hook `prompt_id` | **VERIFIED (5), user records only** | On 17,491 / 17,491 user records; never on assistant records. Per tool call, hook `prompt_id` equals the `promptId` of the user record holding that call's `tool_result`: 6 / 6 (4 main thread, 2 inside the subagent). **That equality was checked on ONE controlled child session only.** Subagent files carry the parent turn's `promptId` (same one session) |
| 6 | `tool_use` blocks have `id` equal to hook `tool_use_id` | **VERIFIED (6)** | 15,211 blocks, `id` starts `toolu_` on all. Controlled child: 3 / 3 match. 15,200 / 15,201 tool_use ids have a matching `tool_result.tool_use_id` in the same file |
| 7 | One response is written as several lines; per-field max is the final usage | **VERIFIED (7)** | 11,571 groups; 8,762 have 2+ lines. Usage identical on every line in 8,761 / 8,762. The exception: 8 lines, one `requestId`, block index `0,1,2,3,0,1,2,3`: written twice, the second copy all-zero usage. Max is right, last-line gives zeros |
| 8 | Failed attempts are synthetic records | **VERIFIED (8)** | 62 records, model `<synthetic>`, all four usage sums 0; 57 carry `isApiErrorMessage: true`. 78 `system` `api_error` retry records carry no usage |
| 9 | Compaction appends; is the compaction call's usage recorded? | Append **VERIFIED (9)**. Compaction usage **UNVERIFIED** | 143 `compact_boundary` system records; assistant records before the first boundary kept in 45 / 46 files. No assistant record for the compaction call was seen. **Fallback:** treat it as unrecorded; totals may undercount |
| 10 | Resume and fork copy earlier records with the old `sessionId` | **VERIFIED (10)** | 610 records in 2 main files and 221 in 1 subagent file carry a different `sessionId`; all 141 such message ids also appear in another file |
| 11 | Which calls are never written | **UNVERIFIED** (exact list). Lower bound **VERIFIED (11)** | 333 of 11,807 `api-request` ids (2.8%) match no assistant record. Title generation and compaction have no assistant record. Against Claude Code's own last `cost-state` (74 sessions), output tokens were within 1% in 32, 1-10% low in 21, more than 10% low in 18, above in 2. **Fallback:** transcript usage is a lower bound; the cause of the two "above" cases is unknown. The buckets sum to 73 of 74. The remaining session's last `cost-state` reported zero output tokens, so it is not comparable |
| 12 | A real prompt is told from a tool result by content type | **WRONG (12)** | `promptId` changes without any prompt-like record: tool results differ from the last real prompt's id 1,640 / 9,115 times. No list mixes text and tool_result. **Use `promptId` change as the boundary.** Nearest preceding user record's `promptId` equals the tool_result's for 9,102 / 9,115 main-thread tool-calling requests (99.86%) |
| 13 | Model id forms fit the plan regex | **VERIFIED (13)** | opus 11,760, sonnet 9,311, haiku 4,900, fable 152, `<synthetic>` 62. All non-synthetic undated and unbracketed. `requestedModel` has a bracket suffix on 130 records; use `message.model` |
| 14 | Retention | **VERIFIED (14)** ~30 days | No `cleanupPeriodDays` set (default 30). Oldest file 32 days; 431 files 0-29 days, 9 files 30-59 |
| 21 (new) | Hook `agent_id` equals the subagent file-name id | **Verified, one session** | Child: hook agent ids 1, subagent file ids 1, intersect 1. Same one-session caveat as facts 5 and 6 |

Repo facts: mapper copies cache keys as plain attributes and the `llm` block reads only model, input, output, reasoning tokens (**VERIFIED (15)**, `mapper.py:183-188`, `219-236`). AgentScope accepts `llm` spans under `run` spans and as roots in tree mode (**VERIFIED (16)**). Cost input is `cost: {amount_micro_usd, basis}` with `basis` a closed enum `reported`/`estimated`; dropped when `supports_cost` is false; no run-level sum and no UI display (**VERIFIED (17)**). No delete or replace API, only an uncalled library `delete_run` (**VERIFIED (18)**). `scripts/run_offline_tests.py` discovers `tests/test*.py` with no list (**VERIFIED (19)**).

## 3. Reader allow-list (replaces plan §3.2)

`claude_transcript_usage/reader.py` is the only code in the repo allowed to open a transcript. Only `type == "assistant"` and `type == "user"` records are processed. Every other record type is skipped after `type` is read, and counted.

### 3.1 Allowed paths

Anything not in this table is dropped before the per-line function returns.

| Path | Record | Check | May leave the reader as |
|---|---|---|---|
| `type` | all | lowercase `^[a-z][a-z0-9_-]{0,39}$` | not emitted; selects `assistant` or `user` |
| `sessionId` | all | UUID regex | `session_id` (header) |
| `isSidechain` | all | bool | not emitted; routing check |
| `agentId` | subagent files | `^[A-Za-z0-9_-]{1,64}$`, must equal the file-name id | `agent_id` |
| `timestamp` | assistant | ISO time, parsed to integer ns | `ts_ns` |
| `promptId` | **user only** | UUID regex | `prompt_id` |
| `requestId`, `message.id` | assistant | `^[A-Za-z0-9_-]{1,128}$` | not emitted; hashed into `row_key` |
| `message.model` | assistant | `^[a-z0-9][a-z0-9._:@+-]{0,63}$`; a model with a bracket fails and is treated as absent (counted `rows_field_invalid`) | `model` |
| six usage ints: `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `cache_creation.ephemeral_5m_input_tokens`, `cache_creation.ephemeral_1h_input_tokens` | assistant | int, not bool, 0 to 10^12 | token integers |
| `message.content[].type` | both | compared only to the literals `tool_use`, `tool_result` | not emitted |
| `message.content[].id` where type is `tool_use` | assistant | converter's safe-text check, up to 256 chars | `tool_use_ids` |
| `message.content[].tool_use_id` where type is `tool_result` | user | same check | not emitted; used for the join |
| `message.usage.speed` (PROPOSED, §14 O3) | assistant | closed literal set: `standard` is kept; any other non-null string becomes `other`; absent is null | `speed` (`standard`, `other` or null) |
| top-level `requestedModel` (PROPOSED, §14 O3) | assistant record (top level, not under `message`) | reduced inside the reader to a bool "has a bracket suffix" | `model_bracket`; the value is never emitted |

**Synthetic records.** `message.model` is first compared to the exact literal `<synthetic>`. On equality the record is dropped, counted `rows_synthetic_dropped`, and no other field of it is checked. Only then is the model regex applied.

A value that fails its check is treated as absent. Section 6 defines when an invalid field counts toward a row. Invalid values are never echoed. A non-`assistant`/`user` record is never inspected beyond `type`.

### 3.2 Must never leave the reader

Plan list kept: `message.content[].text`, `.thinking`, `.signature`, `.input`, `.content`, `.name`; `message.content` when it is a string; `toolUseResult`; `cwd`; `gitBranch`; `version`; `userType`; `uuid`, `parentUuid`; `summary`; the file path.

Added from the probe: `isMeta`, `isCompactSummary`, `turnPromptId`, `apiBlockIndex`, `requestRef`, `isApiErrorMessage`, `compactMetadata`, `modelUsage` and every `cost-state` field, `querySource`, `service_tier`, `inference_geo`, `iterations`, `server_tool_use`, `output_tokens_details`, `fallback_credit`, the raw `requestedModel` string, and everything inside `attachment`, `file-history-*`, `queue-operation`, `last-prompt`, `ai-title`, `derived-from`, `api-request`, `api-request-blob` and `cost-state` records.

### 3.3 Record types and counters

Known skipped types, each with its own counter: `system`, `attachment`, `cost-state`, `api-request`, `api-request-blob`, `derived-from`, `ai-title`, `queue-operation`, `last-prompt`, and the prefix `file-history-`. Any other type goes to one counter `records_skipped_other`. Counter names are fixed in `_vocab.py`; a type string from the file is never used as a counter name.

Literal counter names: `records_skipped_system`, `records_skipped_attachment`, `records_skipped_cost_state`, `records_skipped_api_request`, `records_skipped_api_request_blob`, `records_skipped_derived_from`, `records_skipped_ai_title`, `records_skipped_queue_operation`, `records_skipped_last_prompt`, `records_skipped_file_history`.

Check order: oversize line, bad JSON, `type`, skipped type, `sessionId`, `isSidechain`, `agentId`. Each record takes the first bucket that fits. `records_read` equals the sum of those buckets plus the assistant and user records kept.

### 3.4 Decode-time projection (DECIDED Q7)

1. The file is read in binary, one line at a time. No whole-file read.
2. Each line is decoded with `json.loads(line, object_pairs_hook=_project)`. `_project` runs on every object as it closes, innermost first, and keeps only allow-listed key names. A content string is discarded when its enclosing object is built.
3. Stage two picks exact paths from the projected skeleton and applies the checks. A string-typed `message.content` is dropped in stage one.
4. The per-line function returns a small tuple of ints, bools and checked short strings, or `None`.
5. `json.JSONDecodeError` keeps the document in `exc.doc`. Every exception is caught at the per-line function and becomes a counter. `RecursionError`, `MemoryError` and `UnicodeError` are caught at the per-line function and counted `records_bad_json`. No exception object, message or traceback leaves the reader. The CLI prints fixed error codes only, as `claude_hook_log/cli.py` does.

Raw line bytes are in memory for one line's decode. "Not held" means no reference to content survives the per-line function and nothing derived from content reaches a return value, exception, log, counter name, file or output. A byte scanner is not built unless SEC raises a concrete finding (Q7).

### 3.5 Paths (updated for Q12)

- The user passes `--session <uuid>`, `--transcript <main.jsonl>`, optional `--subagents-dir <dir>`, `--out`. Explicit paths only (DECIDED Q6).
- The main file's base name must equal `<session>.jsonl`, compared after lower-casing the UUID.
- The reader accepts exactly two shapes under `--subagents-dir`: `<subagents-dir>/agent-<id>.jsonl` and `<subagents-dir>/workflows/<run>/agent-<id>.jsonl`. `<id>` matches `^[A-Za-z0-9_-]{1,64}$`. `<run>` matches `^[A-Za-z0-9_-]{1,64}$`. Discovery stops at those depths. The reader skips every unselected name, including links and reparse points, without opening it and counts it in `files_ignored_name`. This covers the 13 non-`agent-` files seen in workflow directories.
- Starting at the filesystem, drive or share root, the reader opens each component of `--transcript` and `--subagents-dir`, and each component of selected discovery paths, relative to its already checked parent handle. Each open disables link following. The reader checks the opened object for links, reparse points, disk status and the expected type (directory or regular file). It refuses symlinks, junctions and other reparse points on every path it opens, including ancestors. It lists directories and reads files through those same checked handles. Pass fully resolved input paths. When the final POSIX open fails, the reader reports `input_not_regular` if no-follow metadata confirms a symlink or another non-regular object. Otherwise it reports `input_unreadable`.
- Caps: 256 MiB per file, 32 MiB per line, 2,000 subagent files (both layouts together), 1 GiB total, 40,000 rows, 16 MiB per sidecar. Every cap except the line cap is a fixed refusal (§6.1) with no partial output. The line cap counts the bytes of the physical line, including its LF or CRLF. The reader calls `readline(MAX_LINE_BYTES + 1)`. A line over the line cap is skipped to its newline in fixed-size chunks, counted once in `records_oversize`, and reading continues. All caps are module-level constants read at call time, so tests patch them.
- Paths are never printed, written to the sidecar or put in an error. The writer fsyncs a sibling temporary file and publishes it atomically and exclusively with `os.rename` on Windows or `os.link` on POSIX. After a successful POSIX link, unlinking the temporary file is best effort. An existing destination yields `output_exists`. On POSIX a filesystem without hard link support yields `output_unwritable`.
- Windows long paths: 4 files in the probe could not be opened. PROPOSED: the reader opens through the extended-length prefix on Windows and never prints the path. See §14 O6.
- `agent_transcript_path` in the hook log stays unread and uncarried.

## 4. Dedupe and filtering

1. **Session filter.** Records whose `sessionId` is not `--session` are dropped and counted (`records_foreign_session`). Copied history keeps its old `sessionId` (VERIFIED 10). The filter applies to user records too, so a foreign `promptId` is never used.
2. **Group** assistant records by `message.id`; fallback `requestId`. A record with neither is dropped and counted (`rows_no_id`). When the sidecar's `rows_no_id` is above 0, the converter adds `usage-partial` to every usage span in the document and prints `usage_rows_dropped` = `rows_no_id`. Synthetic drops add no label (DECIDED, see §14.3).
3. **Per-field MAX** over the group, for each of the six usage ints. Max is order-independent. The probe found one group written twice with the second copy all zero: a "last line wins" rule gives zeros there (VERIFIED 7). The reader counts zeroed copies (`group_zero_copies`).
4. **Synthetic rows.** Rows with model `<synthetic>` are dropped and counted (`rows_synthetic_dropped`). VERIFIED 8. Synthetic detection happens before the id and field checks, so a synthetic record never increments `rows_no_id` or `rows_field_invalid`.
5. **Across files.** Dedupe by group key across the main file and every subagent file. A group that appears in two files with different file-derived values is merged by the same max rule; a differing `prompt_id` from two files sets `prompt_id` null (counted `rows_prompt_conflict`).
6. **Sidechain in main.** A main-file record with `isSidechain: true` is skipped and counted (`records_sidechain_in_main`). None were seen in 2.1.309 to 2.1.335 (VERIFIED 4). Older versions are **UNVERIFIED**; the counter makes it visible.
7. **Agent id.** A subagent record whose `agentId` differs from its file-name id is dropped and counted (`records_agent_mismatch`). A record in a subagent file whose `isSidechain` is not `true` is dropped and counted `records_agent_mismatch`.
8. Rows are written sorted by `(ts_ns, row_key)`, nulls last. Output does not depend on the order of input files, the directory listing order, or the order of lines inside one response group. Line order across records is data: it decides `prompt_id` for position-basis rows (§5.1).
9. **Merging a group.** Applies to a group of lines, and to a group seen in two files.
   (a) `ts_ns` = the minimum valid timestamp over the group's lines; null if none.
   (b) `model` = the single non-null value if all non-null values are equal; otherwise null and counted `rows_model_conflict`.
   (c) `speed` follows the same rule as `model`, counted `rows_speed_conflict`.
   (d) `model_bracket` = logical OR over the group.
   (e) `tool_use_ids` = sorted union over all lines of the group.
   (f) `agent_id`: if all lines agree, that value. If two files give different `agent_id` values (including null versus a value), `agent_id` and `prompt_id` become null, basis null, counted `rows_owner_conflict`, and the row is unattributed (root) under §5.5.
   (g) §5.1 derives `prompt_id` per file. If a group occurs in two files and the derived `prompt_id` values differ, item 5 applies. If they agree, the basis is `tool_result` if either file gave `tool_result`, else `position`.

## 5. Turn join (replaces plan §2.4 and §5.2 where they differ)

A wrong edge is P1 (ENGINEERING_STANDARDS §7). No rule below picks between two candidates.

### 5.1 In the reader: `prompt_id` per row

For each deduplicated row, the reader works inside the file the row came from.

1. **Anchor (`tool_result`).** If the row has `tool_use` ids, find the user records in the same file whose `tool_result.tool_use_id` equals one of them. Take their `promptId` values. Exactly one distinct value: `prompt_id` = it, `prompt_id_basis = "tool_result"`. This is exact and native; it equaled the hook `prompt_id` in the controlled child (VERIFIED 5, one session).
2. **Conflict.** Two or more distinct values: `prompt_id` null, basis null, counted (`rows_prompt_conflict`). No fallback to position.
3. **Position.** If the row has no tool call, or none of its tool ids has a matching `tool_result` (1 of 15,201 in the probe), `prompt_id` = the `promptId` of the nearest preceding user record in the same file, `prompt_id_basis = "position"`. The row's position is its first line in the file. This holds for 9,102 / 9,115 tool-calling requests (99.86%). For requests with **no** tool call the same rule is **UNVERIFIED**: the probe only shows previous and next user records share a `promptId` in 5,575 / 6,908, which does not show the preceding one is right. It is used because it is one candidate, and it is labelled.
4. No preceding user record: `prompt_id` null, basis null.
5. Meta and compact-summary user records count as user records here, as in the probe. The reader does not read `isMeta` or `isCompactSummary`.
6. Prompt boundaries are `promptId` changes. Content types are never used.

### 5.2 Subagent rows

Rows from a subagent file carry `agent_id`. The owner is the subagent span for that `agent_id`. Subagent files carry the parent turn's `promptId` (VERIFIED 5, one session), so the same two reader rules fill `prompt_id` inside the subagent file.

### 5.3 In the converter: owner resolution, in this order

| Step | Rule | Label |
|---|---|---|
| 1 | Row has `agent_id` and a subagent span exists for it: that span. Exact | none |
| 2 | Main-thread row: take the `tool_use_ids` that map to a hook tool span of the main thread. If at least one maps and all mapped ones share one turn, that turn. Ids with no hook span are ignored. If mapped ids span two or more turns, step 5 and count `usage_anchor_conflict`. A turn with null hook `prompt_id` (the `turn.id` 0 turn) is valid for step 2 only; step 3 never matches a null `prompt_id`. Exact | none |
| 3 | Main-thread row: `prompt_id` equals a turn's hook `prompt_id` and basis is `tool_result`: that turn | none if step 2 also gave that turn; otherwise `usage-inferred` |
| 4 | Same, basis `position`: that turn | `usage-inferred` |
| 5 | None of the above: root usage span | `parent-unmatched` |

The `promptId` equality is verified on one session (fact 5), so step 3 is exact only when step 2 corroborates it (DECIDED, see §14.3).

Steps 2 and 3 must agree. If both give a turn and the turns differ, the row is unattributed (step 5) and counted (`usage_anchor_conflict`). A row whose `tool_use_ids` match tool spans in two different turns is also step 5.

### 5.4 Subagent rows with no subagent span (PROPOSED, §14 O4)

The row's `agent_id` has no span in the hook log. Rule: rows from a subagent file whose `agent_id` has no span are grouped by (`agent_id`, `model`, `prompt_id`). A group whose `prompt_id` is non-null and equals the hook `prompt_id` of exactly one turn span becomes one usage span, a child of that turn, labelled `agent-unmatched+usage-inferred`, owner key `agentx:<agent_id>:<prompt_id>` (§7.1). `prompt_id` is unique per turn span, so this is one candidate, never two. It is always `usage-inferred`, whatever the basis, because "a subagent file's `promptId` is the turn that started it" is verified on one session only. A group with null `prompt_id`, or whose `prompt_id` matches no turn span, joins the root group `root:<prompt_id or none>` of §5.5 (one span per (`prompt_id`, model)), labelled `parent-unmatched+agent-unmatched`. Labels of merged rows are unioned. Counted (`usage_agent_unknown`).

### 5.5 Unattributed usage (DECIDED Q4)

Usage from turns with no hook-log turn span becomes root `llm.call` spans, one per (`prompt_id`, model), labelled `parent-unmatched`. A null `prompt_id` forms one group per model. No new turn spans. No existing span bytes change.

## 6. Sidecar schema `claude-usage/1`

One JSON file. A reviewer can read exactly what crossed the boundary.

```
{"schema": "claude-usage/1",
 "session_id": "<uuid>",
 "price_table": "<version or null>",
 "cost_basis": "<api-list-price-equivalent:<version> or null>",
 "counters": {"<fixed name>": <int>, ...},
 "rows": [{"row_key": "<16 hex>", "agent_id": "<id or null>",
           "prompt_id": "<uuid or null>", "prompt_id_basis": "tool_result" | "position" | null,
           "ts_ns": <int or null>, "model": "<id or null>", "tool_use_ids": ["toolu_..."],
           "input": <int or null>, "output": <int or null>,
           "cache_read": <int or null>, "cache_write": <int or null>,
           "cache_write_5m": <int or null>, "cache_write_1h": <int or null>,
           "speed": "standard" | "other" | null, "model_bracket": <bool>,
           "cost_micro_usd": <int or null>}]}
```

- **Counters (reader):** `files_read`, `files_subagent`, `files_workflow`, `files_ignored_name`, `records_read`, `records_bad_json`, `records_oversize`, the literal `records_skipped_*` names in §3.3, `records_skipped_other`, `records_foreign_session`, `records_sidechain_in_main`, `records_agent_mismatch`, `rows_synthetic_dropped`, `rows_no_id`, `rows_field_invalid`, `group_zero_copies`, `rows_written`, `rows_prompt_tool_result`, `rows_prompt_position`, `rows_prompt_none`, `rows_prompt_conflict`, `rows_model_conflict`, `rows_speed_conflict`, `rows_owner_conflict`. In M4 also `rows_unpriced_model`, `rows_cost_modifier`, `rows_cost_incomplete` (§9).
- **Counter definitions.** `group_zero_copies` = lines whose six values are all 0 inside a group whose per-field max has any value above 0. A row counts once in `rows_field_invalid` if a field of its own assistant records or of any user record consulted to derive a contributing file group's prompt link is invalid. This includes identifiable matched tool-result sources and any positional source consulted as a fallback, even when it yields a null prompt. An invalid user value that no row consults is not counted. `rows_written` = `rows_prompt_tool_result` + `rows_prompt_position` + `rows_prompt_none` + `rows_prompt_conflict`.
- **Canonical bytes:** UTF-8, sorted keys, compact separators, rows sorted as in §4.8, `tool_use_ids` sorted, trailing newline. Same input gives the same bytes on every run.
- **Closed key set.** `convert --usage` validates every key and value again with its own copy of the checks, refuses any unknown key, and refuses wrong types. The converter does not import `claude_transcript_usage`; a pin test keeps the two key sets equal.
- **Validation errors** are fixed codes: `usage_invalid` (schema, key, type, range), `usage_session_mismatch` (`session_id` differs from `--session`). `--usage` requires `--session`.
- `usage_invalid` also applies if any row `cost_micro_usd` is non-null while the header `cost_basis` is null, or any row cost is outside 0 to 10^12. `price_table` must match `^[0-9A-Za-z.\-]{1,32}$`, or `extract` refuses `usage_invalid`.
- `convert --usage` applies `safe_text(model, 64)` to `model`. A failure is treated as a null model and counted `usage_model_unsafe`.
- The sidecar holds no path, no file name, no raw message id and no raw request id.

### 6.1 Refusal codes

Fixed codes only. No path or value is printed.

`extract` (exit 2 unless noted): `session_invalid`, `input_unreadable`, `input_name_invalid`, `input_not_regular`, `file_too_large`, `too_many_files`, `input_too_large`, `too_many_rows`, `output_exists`, `output_too_large`, `output_unwritable`, `internal_error`, `no_rows` (exit 1).

`convert --usage`: `usage_requires_session`, `usage_unreadable`, `usage_too_large`, `usage_invalid`, `usage_session_mismatch`. A bad JSON or `RecursionError` in the sidecar is `usage_invalid`.

Shared cap: the sidecar may not exceed 16 MiB. `extract` refuses `output_too_large` above 16 MiB, and `convert --usage` refuses `usage_too_large` above 16 MiB.

## 7. Span mapping

### 7.1 Which span gets which numbers (DECIDED Q2)

| Span | Gets |
|---|---|
| Turn and subagent `agent.run`, `tool.exec` | Nothing. Numbers on parents and children would be double counted by a tree sum |
| New usage `llm.call`, one per (owner, model) | `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_creation.input_tokens`; in M4 the cost carrier (§9) |

Usage span details:

- `name` `llm.call`. `parentSpanId` is the owner (turn span or subagent span), or absent for unattributed usage. For an `agent-unmatched` span the parent is the turn (§5.4).
- `spanId`: first 16 hex of `sha256(session_id | "usage" | owner key | model)`. Owner key is one of `turn:<native turn key>`, `agent:<agent_id>`, `agentx:<agent_id>:<prompt_id>` (§5.4), `root:<prompt_id or none>`. A null model is the empty string in the hash input. The existing pre-emit collision check covers the new kind.
- Attributes: `agent.name=claude-code`, `agent.role` and `turn.id` copied from the owner (absent for roots), `session.id`, `observation.source=transcript-usage`, `observation.completeness`, the model and token keys. For an `agent-unmatched` usage span, `agent.role` is the literal `subagent` and `turn.id` is the turn's.
- Start is the earliest and end the latest member `ts_ns`. Status `ok`.

### 7.2 Aggregation

1. Group rows by (owner, model). Sum each token field over rows where it is present.
2. A field absent on **every** row of a group is omitted. Absent on some: summed over the rest, and the span gets `usage-partial`.
3. A row with no usable model goes to a model-less usage span: tokens carried, `gen_ai.request.model` omitted, no cost.
4. Subagent rows are never summed into a turn's main-thread group.
5. A group with no token field present on any row emits no span. It is counted `usage_rows_empty`, and its owner is counted in `owners_without_usage`.

### 7.3 Completeness labels

Always `aggregated` and `derived`. Added when they apply: `usage-inferred` (any member joined by position, or any `agent-unmatched` member), `usage-partial` (a field missing on a member row, or the sidecar reports `rows_no_id` above 0), `parent-unmatched` (root), `agent-unmatched` (§5.4). The new labels `aggregated`, `usage-inferred`, `usage-partial`, `agent-unmatched` are pinned in vocabulary on both sides.

### 7.4 Unknown is not zero

- No transcript, or no rows for an owner: no usage span. Nothing is emitted with zeros.
- A token key exists only when at least one row supplied it. `0` appears only when the transcript said `0`.
- `convert` prints counters: `usage_rows_read`, `usage_rows_used`, `usage_rows_unattributed`, `usage_rows_inferred`, `usage_agent_unknown`, `usage_anchor_conflict`, `usage_spans_written`, `usage_rows_empty`, `usage_rows_dropped`, `usage_model_unsafe`, `owners_without_usage`, `usage_skew_detected`. These print only when `--usage` is given and live in a separate tuple `USAGE_COUNTER_NAMES`, not in `COUNTER_NAMES` (D3). In M4, `models_unpriced` = sidecar `rows_unpriced_model` and `usage_rows_cost_modifier` = sidecar `rows_cost_modifier`, both printed by `convert` from the sidecar, plus `usage_cost_estimate_micro_usd`, `usage_spans_unpriced` and the string `usage_cost_basis` (§9).
- Ledger `tokens_in`/`tokens_out` are `NOT NULL`, so a hook-log import with no usage shows 0. For this source, receipt 0 with `owners_without_usage > 0` means unknown. The README says so.

### 7.5 Token semantics (VERIFIED 15)

- `gen_ai.usage.input_tokens` is uncached input only, as on the OTel path.
- Cache-read and cache-creation tokens are carried as plain attributes only. The `llm` block holds model, input and output; the receipt's `tokens_in` and `tokens_out` exclude cache tokens. **No mapper change for tokens in this plan.** Whether the `llm` block should also carry cache tokens is open (§14 O2, default no).
- Transcript usage is a **lower bound** of the API usage Claude Code itself counted. In the probe, 18 of 74 sessions were more than 10% low on output tokens against Claude Code's own totals, and 2 were above (VERIFIED 11). README and CONTRACT must say "often materially low", not "slightly low".

## 8. Bridge live-gate change (plan §5.7)

- `LIVE_CLAUDE_CODE_SOURCES` (`bridge.py:85`) gains `transcript-usage`.
- Per-source subset for `transcript-usage`: span name only `llm.call`; attribute keys only `agent.name`, `agent.role`, `session.id`, `turn.id`, `observation.source`, `observation.completeness`, `gen_ai.request.model`, the four `gen_ai.usage.*` keys, and in M4 the cost label key.
- The no-mix rule becomes: one source, **or** exactly the pair `hook-log` + `transcript-usage`. In the pair, every `transcript-usage` span's parent is absent or a `hook-log` span in the same array, and at least one `hook-log` span exists. A usage-only array is refused (D6). `otel-export` still mixes with nothing.
- Hook-log spans still cannot carry a token or model key. Only with `--producer claude-code`. The raw-bytes pre-check `_carries_hook_log_source` gets a sibling for the new source.
- **CONTRACT.md must be revised in M3:** line 316 ("The hook-log source cannot use `llm.call`, `hook.exec` or any token or model key") needs the `transcript-usage` carve-out, and line 378 ("No tokens, cost or model.") is no longer true when `--usage` is used. The mixed-array rule at line 314 changes to the pair rule.

## 9. Cost (M4)

**Label rule.** Cost is an **API list-price equivalent estimate**. Kyle is on a Claude Max subscription, so the figure is never his bill and never money spent. The label appears on every surface: sidecar `cost_basis`, the span label attribute, `convert` output, README, CONTRACT, and the HON lens checklist. Wording that implies a charge ("cost you", "spent", or any word for an invoice) is a finding.

| Topic | Decision |
|---|---|
| Unit | Integer micro-USD |
| Where computed | In `claude_transcript_usage/pricing.py`, per sidecar row, because only the sidecar has the 5-minute and 1-hour cache-write split. The converter only sums |
| Formula | Per row: `round_half_even(sum(tokens_bucket * price_micro_usd_per_million[bucket]) / 1_000_000)` in integer arithmetic. Span cost is the sum of its rows' costs |
| Price table | Hand-transcribed from Anthropic's public pricing page at build time into `prices/<version>.json`. **Never from model memory.** The builder reads the page and loads the `claude-api` skill. A fresh agent re-checks the table against the page |
| Table contents | `version` (date), `source_url`, `retrieved`, per exact model id: input, output, cache-read, cache-write-5m, cache-write-1h as integer micro-USD per million tokens; `standard_speed` values; an explicit alias list for dated ids |
| Versioning | Passed with `--prices`. A new table is a new file, never an edit |
| Model match | Exact id or listed alias. No prefix or fuzzy match |
| Unknown model | Cost null, tokens carried, counted `rows_unpriced_model`. A span with any unpriced row has no cost |
| Missing 5m/1h split | Cost null |
| Incomplete buckets | Cost null if any of the five buckets (input, output, cache read, cache write 5m, cache write 1h) is null, or if `cache_write` and `cache_write_5m + cache_write_1h` are both present and unequal; counter `rows_cost_incomplete`. Priced buckets are exactly those five; `cache_write` itself is never priced |
| Not covered | Batch, server-tool (web search) and any discount or subscription effect |

**Pricing modifiers (PROPOSED, §14 O3).** `usage.speed` (fast mode) and a bracket `requestedModel` (long context) may change the price. The reader emits `speed` and `model_bracket` (§3.1). v1 rule: a null `speed` counts as standard and is priced (**DECIDED**, HLUSAGE-SPEC-1-17(b), §14.3). A non-null `speed` not in the table's `standard_speed` list, or a row whose `model_bracket` is true, is **unpriced** (cost null) and counted (`rows_cost_modifier`). The span then has no cost at all; tokens are still carried. A labelled partial total was rejected because a partial figure reads as a full one. The `speed` values seen in the probe are `standard` and null only; fast mode has not been observed. What the bracket means is **UNVERIFIED**. The table lists the standard values the builder confirms against the pricing page; any other value is unpriced.

**Carrier (VERIFIED 17).** Native AgentScope `span.cost = {amount_micro_usd: int, basis: "estimated"}`. `basis` is a closed enum (`reported`/`estimated`), so the label cannot go there. The label travels as one allow-listed attribute: `fleet.cost_estimate = "api-list-price-equivalent:<table version>"`. The fleet span carries two new allow-listed attributes on `transcript-usage` spans only: `fleet.cost_estimate` and `fleet.cost_micro_usd` (int >= 0). The mapper turns `fleet.cost_micro_usd` into the canonical `cost` block with `basis: "estimated"` and strips that key from `attributes`, so the canonical `cost` block is the single source of truth.

**What must change, and how other producers stay unchanged:**

- Carrier rules (HLUSAGE-SPEC-1-15): (1) `ATTRIBUTE_ALLOWLIST` (`bridge.py:60`) gains the two keys, and `_validate_flat_spans` refuses them unless the span has `observation.source = transcript-usage` and the producer is `claude-code`. (2) The mapper honours `fleet.cost_micro_usd` only on a span with `observation.source = transcript-usage` and kind `llm`; on any other span the key stays an ordinary attribute and the existing rules apply. (3) The mapper removes the key with its own `attrs.pop`, not through `STRIPPED_KEYS`; `STRIPPED_KEYS` and `sanitized_dropped` do not change. (4) `_attribute_value` validates `fleet.cost_micro_usd` as int, not bool, 0 to 10^12, and `fleet.cost_estimate` against the label regex in this section. Pin tests for (1) and (2) use a Copilot fixture span carrying the key.

- `supports_cost` is false today at `contract.py:35`, `verify.py:299` and `CONTRACT.md:132`. AgentScope drops cost when it is false. PROPOSED (§14 O5): the mapper sets `supports_cost: true` in the document's source block **only when the snapshot has at least one cost-bearing span**. Every other producer's document, and a hook-log import without cost, keeps `false` and is byte-identical. Pin tests prove it with the existing Copilot and OTel fixtures. `verify.py` is not edited; its self-check document keeps `false`.
- The readback at `bridge.py:1575` fails if cost comes back non-null. It is relaxed for **exactly** spans whose `observation.source` is `transcript-usage`; for every other span the check is unchanged. For a `transcript-usage` span: if the expected canonical span has a `cost` block, readback `cost_micro_usd` must equal `amount_micro_usd` and `cost_basis` must equal `estimated`; if the expected span has no `cost` block, both must be null. `finish_reason` must still be null for every span.
- The live-gate per-source subset gains the two cost keys for `transcript-usage` only, and the value check: int, not bool, 0 to 10^12; label matches `^api-list-price-equivalent:[0-9A-Za-z.\-]{1,32}$`.
- `agentscope_importer` and `claude_hook_log` share no code. Cost reaches the converter only as `cost_micro_usd` per sidecar row.

**Open item for Kyle (§14 O1): where the number is seen.** AgentScope stores cost per span but has no UI display and no run-level sum (VERIFIED 17). Changing AgentScope is a non-goal. After M4 the figure is readable in: (a) the AgentScope span API and the bridge readback, per usage span; (b) a labelled total printed by `convert`: `usage_cost_estimate_micro_usd` (int, sum of priced usage spans), `usage_spans_unpriced` (int) and `usage_cost_basis` (string, the validated header value `api-list-price-equivalent:<version>`). If `usage_spans_unpriced` is above 0 the README says the total is partial. This needs no new surface. It is not in the fleet receipt (a ledger change is out of scope). Default: (a) plus (b). If Kyle wants it in the AgentScope UI, that is a separate task in the AgentScope repo.

Not read in v1: the transcript `cost-state` record (DECIDED Q11). It stays a possible later cross-check.

## 10. Re-import and idempotency

| Situation | Fleet ledger | AgentScope | Guidance |
|---|---|---|---|
| Same inputs delivered twice | `already_imported` | `already_imported` | Needs deterministic `extract` and `convert` (shuffled-input tests) |
| Imported without usage, now with usage | New import. Every hook-log span is byte-identical (D4), so each is `duplicate_span`. Usage spans are new. No `span_conflict` | A **second run** for the session. No cross-import merge | **Fresh data dir** (DECIDED Q5). AgentScope has no delete or replace API; `delete_run` exists only as an uncalled library function (VERIFIED 18) |
| Closed session re-extracted, transcript unchanged | Identical bytes | `already_imported` | Fine |
| Session grew between imports | Old turns' usage spans unchanged. The last turn's usage span changed: `span_conflict`, ledger keeps the older, smaller numbers | Second run | Import only closed sessions. Added to the CONTRACT §9 paragraph |
| Price table changed | Cost keys differ: `span_conflict` on every priced span; first write wins | Second run | Re-pricing needs a fresh data dir |
| Transcript gone (about 30 days, VERIFIED 14) | No sidecar; `convert` without `--usage` | Run without usage | Usage stays unknown, not zero |

- Usage is **additive**: `--usage` never changes a hook-log span's bytes (D4).
- Skew guard: `convert --usage` prints `usage_skew_detected: 1` when the latest sidecar `ts_ns` is more than 600 seconds later than the latest hook-log event of the session, or more than 600 seconds earlier than that event. The constant is `USAGE_SKEW_TOLERANCE_S = 600`, read at call time so tests patch it. Tests at 600 and 601 seconds. It does not refuse, because a tool-less final turn legitimately runs later. **DECIDED** (HLUSAGE-SPEC-1-19, §14.3).

## 11. Tests

### 11.1 Synthetic fixtures (hand-written, made-up values)

Paired with a new hook-log fixture `tests/fixtures/claude_hook_log_usage_synthetic.jsonl` (M2 scope) whose `prompt_id` values are UUIDs and whose session id, `tool_use_id` and `agent_id` values match the transcript fixtures. The shared id table is `ids.json` (plain JSON) in `tests/fixtures/claude_transcript_synthetic/`. The existing hook-log fixtures stay untouched (D3). No real line goes into the repo. Contents:

- a main transcript, a flat subagent file and a **workflow subagent file** at `workflows/<run>/agent-<id>.jsonl`; a non-`agent-` file and a deeper nested directory (ignored, counted);
- a response written over three lines with growing `output_tokens`, and one **response written twice with the second copy zeroed** (block index `0,1,0,1`);
- `promptId` on **user records only**, none on assistant records; `meta` and `compact-summary` user records carrying a `promptId`; a user record whose `promptId` differs from its predecessor but has no prompt-like content;
- a tool-calling request with a matching `tool_result`; a tool-calling request whose result is missing; a request whose tool ids map to two `promptId` values; a text-only final answer; a thinking-only reply; a turn with no tool calls;
- two models in one turn; a synthetic-error record (`<synthetic>`) whose id is not `msg_` form; a record with neither id; **foreign-`sessionId` copies** of assistant and user records;
- a compaction boundary with records on both sides; a sidechain record inside the main file; a subagent file whose `agent_id` has no hook-log span;
- `cost-state`, `api-request`, `api-request-blob`, `attachment`, `file-history-*`, `queue-operation`, `last-prompt`, `ai-title`, `derived-from` records, each with canary content, that must be skipped;
- `speed` and a bracket `requestedModel` on some rows;
- missing, null, negative, boolean, float, string and over-range token values; a malformed line, an empty line, a 5 MB content line (built by the generator at test time in a temp directory, not committed), a lone surrogate in an id.

**Canary markers.** Every non-allow-listed field, at every depth, in every record type including the new ones, holds a unique marker naming its own path (`CANARY/message/content/0/input/command`). Markers also go into: unknown key names, a string-typed `message.content`, allow-listed fields with wrong types, over-long ids, a `tool_use` id with spaces, the directory name, the run directory name and a non-matching file name.

### 11.2 Canary suite and structure tests

- `CANARY` is absent from sidecar bytes, span-array bytes, CLI stdout and stderr (success and every refusal), the text of every forced exception, and the ledger SQLite file after an end-to-end delivery.
- Projection property test: the key names in the stage-one skeleton are a subset of the allow-list.
- Pins: allow-list constants equal literal sets in the test file. Converter and bridge vocabularies equal each other. The `transcript-usage` subset equals literals. The sidecar key sets on both sides are equal. The reader's `tool_use_id` check and the converter's `safe_text(…, 256)` give the same verdict on a shared 40-string corpus.
- AST tests: `reader.py` imports only needed stdlib; no `print`, `logging`, `traceback`, `repr` or f-string over record data; `claude_hook_log` does not import `claude_transcript_usage`; no module outside `reader.py` opens a file named by a transcript or hook-log value.
- SEC's standing probe each round: add one new content field to a copy of the fixture with a marker; it must appear nowhere.

### 11.3 Contract and join tests

- Sidecar schema: closed keys, types, sort order, canonical bytes.
- Every usage span passes the bridge's `validate_artifact`; real `import_bytes` acceptance, skipped cleanly without AgentScope or pydantic.
- Join cases: tool_result anchor; position; conflict (two `promptId` values); missing tool_result falls to position; steps 2 and 3 disagree; ambiguous; unknown agent (§5.4) with and without a matching turn; tool-less turn; subagent usage.
- Owner label: an `agent-unmatched` usage span has `agent.role` = `subagent` and the `turn.id` of its turn (§7.1).
- Other producers unchanged: Copilot and OTel Claude Code suites pass without edits.

### 11.4 Mutation targets (each killed by a named test)

| Mutation | Killed by |
|---|---|
| Add `text` or `input` to the allow-list | Canary suite |
| Remove the string-`content` drop | Canary suite |
| Read a field of a skipped record type | Canary suite (new-record-type markers) |
| Let an exception message through the CLI | Forced-exception canary test |
| `max` to `sum` in dedupe | Streaming-duplicate totals |
| **`max` to "last line"** | **The twice-written fixture (second copy zeroed)** |
| Drop the `sessionId` filter | Foreign-session fixture |
| Drop the `isSidechain` routing | Main-thread total test |
| Accept `bool` as a token count | Type tests |
| `>` to `>=` at each cap | At-cap and one-over tests |
| Allow recursion past the fixed workflow depth | Deep-nesting fixture |
| Pick the first turn when anchors disagree | Conflict and ambiguous tests |
| **Position join used when a `tool_result` anchor exists** | **Fixture where the anchor and the preceding record differ** |
| Content type used as a prompt boundary | Fixture with a `promptId` change on a tool-result record |
| Emit zeros for an owner with no rows | Unknown-versus-zero tests |
| Unknown model priced at 0 | Null-cost test |
| Row with `speed` or bracket priced anyway | Modifier fixture |
| Round half up instead of half even | Half-micro fixture |
| Remove the symlink refusal | Symlink test (skipped with a reason where the OS forbids creating one) |
| Hook-log span accepted with a token key | Gate test |
| Usage-only array accepted | Gate test |
| `--usage` alters a hook-log span byte | D4 pin |
| `supports_cost` true for a document with no cost span | Other-producer pin |
| Readback relaxed for a non-`transcript-usage` span | Readback test |
| Position derived from the last line instead of the first line of a group | Three-line fixture (position join) |
| `>` to `>=` at the 32 MiB line cap | At-cap and one-over line test (`records_oversize`) |
| Readback accepts cost on a `transcript-usage` span that has none | Readback test (span without a `cost` block) |
| Keep `<synthetic>` rows | Synthetic fixture (`rows_synthetic_dropped`) |
| Skip cross-file dedupe | Fixture with one group in two files |
| Accept an `agentId` that differs from the file name | Mismatch fixture |
| Drop usage that fails to match a turn instead of rooting it | Unattributed fixture; total equals all rows |
| Sum subagent rows into the main-thread group | Subagent usage test; receipt equals the sum with no overlap |
| Place one row under both a turn and a subagent | Double-count test |
| Group root usage by model only | Two-prompt-ids fixture |
| Take `agent_id` from the first file | Owner-conflict fixture |
| Accept a usage span parented to a usage span | Gate test |
| Accept `transcript-usage` mixed with `otel-export` | Gate test |
| Accept the pair under a producer other than `claude-code` | Gate test |

New module `observability/tests/test_claude_transcript_usage.py` is found by `scripts/run_offline_tests.py` with no edit (`unittest discover -s tests -t .`, VERIFIED 19).

## 12. Real-data check (coordinator alone, never committed)

1. Pick one **closed** session. Copy its hook-log files and transcript folder to the session scratchpad, outside the repo. Skip any project folder Kyle has marked private.
2. `extract`, `convert --usage`, `deliver --live --producer claude-code` to a loopback AgentScope with a fresh data dir.
3. Count the same session with a throwaway script that prints only integers. Compare with the receipt and the usage spans read back. Also count how many subagent files match a hook subagent span by id, and report the integer.
4. If Kyle has the session's `/cost` or status-line figure, compare. Expect equal or lower (lower bound, VERIFIED 11).
5. Re-deliver; expect `already_imported` on both sides.
6. Grep the sidecar and span array for strings Kyle knows are in that session's prompts. Expect none.
7. For M4: confirm the cost label reads "API list-price equivalent estimate" on every surface Kyle can see.
8. Record ids, hashes and counts in Hivemind. Delete scratchpad copies. Confirm `git status` shows no data.

No reviewer and no builder subagent receives real data.

## 13. Build split

Paths are under `observability/` unless stated. Anything not listed for a milestone is out of scope. A builder who needs another file stops and asks. All acceptance commands run from `observability/`. "Full suite" is `python scripts/run_offline_tests.py` plus `python -m agentscope_importer verify` (15 checks pass). The baseline is the failure list on the parent commit, recorded in the handoff before the build starts.

| M | Allowed scope (create or change) | Acceptance | Gate |
|---|---|---|---|
| **M0** | `reviews/claude-usage/SPEC.md`; review reports under `reviews/claude-usage/` | Each assumption marked; SPEC rev 2 after review; Kyle approves | Low: G1 + one fresh spec review |
| **M1** reader and sidecar | `claude_transcript_usage/__init__.py`, `__main__.py`, `_vocab.py`, `reader.py`, `sidecar.py`, `cli.py`, `README.md`; `tests/test_claude_transcript_usage.py`; `tests/claude_transcript_fixtures.py` (generator); `tests/fixtures/claude_transcript_synthetic/*`; one line in `README.md` (layout list). No `pricing.py`; `cost_micro_usd` is always null | `python -m unittest tests.test_claude_transcript_usage -v` passes, 0 skipped except the symlink/junction test and the long-path test, each of which may skip only with a printed reason naming the OS limit (the G3 reviewer runs both on a machine where they run). Canary suite: zero hits. Bytes identical when the files are processed in reverse order and the lines of each response group are permuted; a fixture with only `tool_result`-basis rows is also identical under a full line shuffle. `python -m claude_transcript_usage extract --session <fixture uuid> --transcript <fixture main> --subagents-dir <fixture dir> --out <tmp>` exits 0 and its output equals the checked-in golden sidecar. Twice-written and three-line fixtures give hand-computed totals. Each cap tested at the cap and one over. Workflow depth and name rules tested. Full suite: no new failures | **G3** |
| **M2** converter merge | `claude_hook_log/convert.py`, `cli.py`, `_vocab.py`, `usage.py` (sidecar validation), `README.md`; `tests/test_claude_hook_log.py`; `tests/fixtures/claude_usage_sidecar_synthetic.json`, `tests/fixtures/claude_hook_log_usage_synthetic.jsonl` | `python -m unittest tests.test_claude_hook_log -v` passes. D3 and D4 pins. §11.3 join tests. Unknown-versus-zero tests. Collision refusal works with the new kind. No import of `claude_transcript_usage` | Reviewed with M3 |
| **M3** bridge gate, end to end | `agentscope_importer/bridge.py`, `CONTRACT.md`, `agentscope_importer/README.md`; `tests/test_agentscope_bridge_live.py`, `tests/test_claude_hook_log_delivery.py` | `python -m unittest tests.test_agentscope_bridge_live tests.test_claude_hook_log_delivery tests.test_agentscope_bridge tests.test_agentscope_importer -v` passes. D6 refusals, each with a test that fails on the parent commit. First delivery receipt equals fixture totals; second has `already_imported` on receipt and every delivery. With-usage after without-usage: only `duplicate_span`, no `span_conflict`. `CONTRACT.md` lines 314, 316, 378 revised; CONTRACT §9 lists the `transcript-usage` span name and attribute keys. Full suite: no new failures | **G3**, one gate over M2 + M3 |
| **M4** cost | `claude_transcript_usage/pricing.py`, `prices/<version>.json`, `_vocab.py`, `cli.py`, `sidecar.py`, `README.md`; `claude_hook_log/convert.py`, `cli.py`, `_vocab.py`, `usage.py`, `README.md`; `agentscope_importer/mapper.py`, `bridge.py`, `contract.py` (only if the conditional `supports_cost` needs it), `CONTRACT.md`; new test methods in the test files above and `tests/test_agentscope_bridge.py`. Existing assertions are not edited. `verify.py` and `reader.py` are out of scope | Hand-computed cost fixtures match to the micro-dollar, including exactly half. Unknown model, speed and bracket rows give null cost with tokens carried. A table with a non-integer or negative price is refused. `tests.test_agentscope_bridge` and `tests.test_agentscope_bridge_real_exporter` pass **untouched**. Other-producer source block and readback pins pass. The label appears on every §9 surface. CONTRACT.md line 132 and the capability paragraph state the conditional `supports_cost` | **G3** (mapper, source block and readback change). Drop to G2 only if Kyle accepts it after the diff shows no change to other producers |
| **M5** guide and real-data check | `claude_transcript_usage/README.md`, `claude_hook_log/README.md`, `README.md` | D8 recorded in Hivemind as ids, hashes, counts. `git status` shows no data. Guide commands run as written on the synthetic fixture | Low: G1 + coordinator spot-check |

Command sequence after the build:

```
python -m claude_transcript_usage extract --session <uuid> --transcript <main.jsonl> [--subagents-dir <dir>] [--prices <table.json>] --out <usage.json>
python -m claude_hook_log convert <day1.jsonl> [...] --session <uuid> --usage <usage.json> --out <out.json>
python -m agentscope_importer deliver <out.json> --live --producer claude-code --data-dir <dir> --server http://127.0.0.1:<port>
```

Standing rules: git only through the GitKraken MCP tools; no push or PR without Kyle; M1 G3 includes an other-vendor SEC reviewer by Hivemind handoff, same-vendor fallback if unclaimed (DECIDED Q9).

## 14. Decisions and open questions

### 14.1 Decisions (Kyle, 2026-12-06)

| Q | Answer |
|---|---|
| Q1 | Yes. Transcripts are read in a separate `claude_transcript_usage` package under G3. The hook-log converter's guarantee is unchanged |
| Q2 | One usage `llm.call` per (owner span, model). Not per API request |
| Q3 | Yes, cost wanted as M4, labelled an API list-price equivalent estimate (Claude Max, never a bill). Null for unknown models. Separable from tokens |
| Q4 | Usage from turns with no hook-log turn span becomes unattributed root `llm.call` spans, one per (`prompt_id`, model), `parent-unmatched`. No new turn spans |
| Q5 | Fresh data dir for sessions already imported without usage |
| Q6 | `extract` takes explicit paths only. No search of the projects folder |
| Q7 | Decode-time projection (`object_pairs_hook`), not a byte scanner, unless SEC raises a concrete finding |
| Q8 | Extending the job-search hook stays a separate follow-up |
| Q9 | Other-vendor SEC reviewer for M1 by Hivemind handoff, same-vendor fallback |
| Q10 | Switching on the M7-B OTel path for future sessions is worth doing, outside this plan |
| Q11 | `cost-state` is not read in v1. The allow-list stays minimal |
| Q12 | Workflow subagent transcripts are read only at `<subagents-dir>/workflows/<run>/agent-<id>.jsonl`. Other names ignored and counted |

### 14.2 Open questions for Kyle

O3 is settled by probe 4: `speed` and `requestedModel` are read in M1, as recommended. Kyle's approval of SPEC rev 2 accepts every recommended default in §14.2 unless he changes it.

**Answered by Kyle, 2026-12-06, with SPEC approval:** O2 to O8 take the recommended default, and the four §14.3 judgment calls are confirmed. **O1 differs from the default:** the estimate is read from the span API and the labelled `convert` total (as recommended) **and** Kyle wants it shown in the AgentScope UI. The UI work is a separate follow-up task in the AgentScope repo, outside this plan (changing AgentScope stays a non-goal here). M4 is unchanged by this answer.

| # | Question | Recommended default |
|---|---|---|
| O1 | Where do you want to see the cost estimate? AgentScope has no UI or run total, and changing it is a non-goal | Read it from the span API and from a labelled total printed by `convert`. If you want it in the UI, open a separate AgentScope task |
| O2 | Should the `llm` block also carry cache tokens (needs a mapper change)? | No. Plain attributes only (VERIFIED 15). Revisit if you want cache tokens in the receipt |
| O3 | Read `usage.speed` and bracket `requestedModel` in M1 (bool and enum only, the raw value never leaves), so M4 does not reopen the reader? | Yes. Rows with a non-standard `speed` or a bracket get null cost |
| O4 | Subagent usage whose `agent_id` has no hook-log span: place under the turn with the same `promptId` (labelled `agent-unmatched+usage-inferred`) or as a root span? | Under the turn, labelled. The link is verified on one session only, so it is always `usage-inferred` |
| O5 | `supports_cost` in the document source block: true only for snapshots that carry cost, or true for every producer? | Only for snapshots that carry cost, so other producers' bytes do not change |
| O6 | Windows long paths blocked 4 files in the probe. Open through the extended-length prefix, or skip and count? | Open through the prefix, never print the path, test it on a long fixture path |
| O7 | Transcript totals can be materially low and, in 2 of 74 sessions, above Claude Code's own totals. Accept "lower bound, not exact" without reading `cost-state`? | Accept for v1 (Q11). Revisit `cost-state` as a read-only cross-check if the gap bothers you |
| O8 | Sidechain records inside a main file (older Claude Code): skip and count, or attribute by `agentId`? | Skip and count. None exist in 2.1.309 to 2.1.335 |

### 14.3 Review r1 judgment calls

Decided by the coordinator on the four judgment items of SPEC review r1. Each is written as DECIDED in the section named.

- HLUSAGE-SPEC-1-2 (decided by coordinator 2026-12-06, Kyle confirms with SPEC approval): step 3 of §5.3 is exact only when step 2 corroborates it; otherwise `usage-inferred`.
- HLUSAGE-SPEC-1-6 (decided by coordinator 2026-12-06, Kyle confirms with SPEC approval): when `rows_no_id` is above 0, the converter adds `usage-partial` to every usage span (§4.2, §7.3).
- HLUSAGE-SPEC-1-17(b) (decided by coordinator 2026-12-06, Kyle confirms with SPEC approval): a null `speed` counts as standard and is priced; a non-null `speed` other than `standard` is unpriced (§9).
- HLUSAGE-SPEC-1-19 (decided by coordinator 2026-12-06, Kyle confirms with SPEC approval): skew tolerance is `USAGE_SKEW_TOLERANCE_S = 600` (§10).

## Review resolution (rev 1 → rev 2)

Review r1 found 30 rows (1 P1, 21 P2, 8 P3). Each row was applied as written in the review, except where the coordinator triage overrode it.

| ID | Sev | Resolution |
|---|---|---|
| HLUSAGE-SPEC-1-1 | P1 | Applied |
| HLUSAGE-SPEC-1-2 | P2 | Applied |
| HLUSAGE-SPEC-1-3 | P2 | Applied with override: triage replaces the fix; hook `agent_id` recorded as fact 21, verified on one session |
| HLUSAGE-SPEC-1-4 | P2 | Applied |
| HLUSAGE-SPEC-1-5 | P2 | Applied |
| HLUSAGE-SPEC-1-6 | P2 | Applied |
| HLUSAGE-SPEC-1-7 | P2 | Applied |
| HLUSAGE-SPEC-1-8 | P2 | Applied |
| HLUSAGE-SPEC-1-9 | P2 | Applied |
| HLUSAGE-SPEC-1-10 | P2 | Applied |
| HLUSAGE-SPEC-1-11 | P2 | Applied |
| HLUSAGE-SPEC-1-12 | P2 | Applied |
| HLUSAGE-SPEC-1-13 | P2 | Applied |
| HLUSAGE-SPEC-1-14 | P2 | Applied with override: triage's verified values replace the probe; `requestedModel` is top-level and `speed` is `standard` or null in the probe |
| HLUSAGE-SPEC-1-15 | P2 | Applied |
| HLUSAGE-SPEC-1-16 | P2 | Applied |
| HLUSAGE-SPEC-1-17 | P2 | Applied with override: sidecar counter named `rows_cost_incomplete` to match 1-18 |
| HLUSAGE-SPEC-1-18 | P2 | Applied |
| HLUSAGE-SPEC-1-19 | P2 | Applied |
| HLUSAGE-SPEC-1-20 | P2 | Applied |
| HLUSAGE-SPEC-1-21 | P2 | Applied |
| HLUSAGE-SPEC-1-22 | P2 | Applied with override: triage's one-sentence approval wording replaces the gating sentence |
| HLUSAGE-SPEC-1-23 | P3 | Applied |
| HLUSAGE-SPEC-1-24 | P3 | Applied with override: triage's cost-state note replaces the reviewer's sentence |
| HLUSAGE-SPEC-1-25 | P3 | Applied |
| HLUSAGE-SPEC-1-26 | P3 | Applied |
| HLUSAGE-SPEC-1-27 | P3 | Applied |
| HLUSAGE-SPEC-1-28 | P3 | Applied |
| HLUSAGE-SPEC-1-29 | P3 | Applied |
| HLUSAGE-SPEC-1-30 | P3 | Applied |

## 15. Build routing (model-routing-planner, pending Kyle's OK)

**M1 D7 owner override (Kyle, 2026-12-07).** Use fresh GPT reviewers for both M1 D7 rounds, including SEC. This supersedes the rev 2 M1 G3 reviewer plan on line 560, which called for fresh Sonnet lenses and SEC from another vendor. Each reviewer is a fresh agent distinct from the builder. See decision (f) in the M1 G3 decision record.

Prefer Haiku and Sonnet. Opus only on a named signal: a gap in this spec, a root cause after two failed Sonnet fixes, or adjudication of a disputed P1. Every review is a fresh agent, never the builder. Work moves between agents by Hivemind handoff, never a pasted message. The coordinator reviews nothing it built.

| M | Task | Model | Effort | Why | Done check |
|---|---|---|---|---|---|
| M0 | Spec review (fresh) | Sonnet | high | Diff-vs-facts review, not the author | Findings with line refs |
| M0 | Rev 2 fixes | Haiku | medium | Fixes spelled out in findings; Sonnet if not | SPEC updated |
| M1 | `reader.py`, `_vocab.py`, `sidecar.py`, `cli.py` | Sonnet | high | Trust boundary code; every rule in §3-§6 is fixed | `tests.test_claude_transcript_usage` passes |
| M1 | Fixture generator and canary fixtures | Haiku | high | Fully specified by §11.1 | Fixtures match the §11.1 list |
| M1 | G1 checks, review packet | Coordinator | - | Reviews nothing | Full suite, SHAs frozen |
| M1 | G3 lenses CON, SEC, HON, APP, TST, ZOO | Fresh GPT reviewers (D7 owner override above) | high | Six independent lenses | Findings table; two clean rounds |
| M2 | Converter merge, `usage.py` | Sonnet | high | Join rules in §5 are decided; if not, back to Opus (spec gap) | `tests.test_claude_hook_log` passes |
| M3 | Gate change and end-to-end tests | Sonnet | high | Gate is a trust boundary | M3 acceptance command passes |
| M3 | `CONTRACT.md` and README text | Haiku | medium | Doc update from a decided spec | Lines 314, 316, 378 revised; no code changed |
| M2+M3 | G3 lenses | Fresh Sonnet lenses, with SEC from another vendor by handoff. APP uses loopback AgentScope with a fresh data dir | high | One gate over the pair | Two clean rounds |
| M4 | `pricing.py`, sidecar cost, converter cost | Sonnet | high | Integer rounding and label rules | Hand-computed fixtures match |
| M4 | Price table transcription from the public page | Sonnet | medium | Must read the page, not memory | Table matches page |
| M4 | Price table re-check (fresh) | Haiku | medium | Compare table to page, line by line | Zero differences, or a list |
| M4 | Mapper, source block, readback change | Sonnet | high | Touches shared code; pins protect other producers | Other-producer pins pass untouched |
| M4 | G3 lenses | As M1 | high | See §13 | Two clean rounds |
| M5 | Operator guide | Haiku | medium | Doc from a finished build | Guide commands run on the fixture |
| M5 | Real-data check | Coordinator alone | - | Real data never goes to a subagent | D8 in Hivemind |

Escalation: a Sonnet build row fails twice, then Opus high for root cause only; the fix goes back to Sonnet. A disputed P1 goes to Opus high with evidence. Review round logs record harness-reported usage or "not measured". The last hook-log G3 round reported about 0.8 million reviewer tokens, and this plan has at least two G3 gates, so review is the main cost.
