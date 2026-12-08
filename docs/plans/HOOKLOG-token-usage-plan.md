# HOOKLOG token, cost and model usage: plan

**Status:** plan; M0 facts verified 2026-12-06 (see §10.3); SPEC in reviews/claude-usage/SPEC.md. Nothing built. Written 2026-12-06 by a Claude Fable 5.2 planning subagent for Kyle.
**Branch it was written against:** `claude/claude-hook-log-import-2472a4` at `c825c2a`.
**Task id for reviews:** `HLUSAGE` (findings rows `HLUSAGE-<LENS>-<round>-<n>`).

How to read the markers in this document:

- **[DOC]** confirmed from public Claude Code documentation fetched on 2026-12-06 (`code.claude.com/docs/en/hooks`, `/monitoring-usage`, `/statusline`).
- **[REPO]** confirmed by reading this repo at the commit above.
- **[ASSUMED]** not confirmed from any source I could read. Community parsers suggest it, or it is my guess. Each one is listed again in section 10.3 and must be verified in milestone M0 before code depends on it.

No real transcript or hook log was opened to write this plan.

---

## 1. Goal and non-goals

### Goal

For a Claude Code session imported through `claude_hook_log`, AgentScope shows model, input tokens, output tokens, cache-read tokens and cache-creation tokens per turn and per subagent, and (last milestone) an estimated cost. The converter's existing guarantee stays literally true: `claude_hook_log` never opens a transcript and never carries `agent_transcript_path`.

### Non-goals

- No prompt, tool input, tool output, thinking text, file content, path or error text leaves a transcript. Not into a file, a log line, an exception, a counter or a span.
- No change to the job-search hook (`log_tool_calls.py`). Extending it stays a separate follow-up (SPEC §2).
- No change to the AgentScope repo or the collector.
- No turn spans for turns that have no hook events. Their usage is carried, but as unattributed usage (section 5.3).
- No billing-grade cost. Cost is a labelled list-price estimate.
- No replacement of the M7-B OTel path. A session observed by OTel already gets `llm.call` spans with tokens and model.
- No automatic discovery of transcripts from hook-log content.

### How "done" is checked

| # | Check | Evidence |
|---|---|---|
| D1 | Synthetic session with known usage imports with exactly the expected token totals per turn, per subagent and per run | Unit and end-to-end tests; fleet receipt `tokens_in`/`tokens_out` equal the fixture's hand-computed totals |
| D2 | Every canary in the synthetic transcripts is absent from the sidecar, the span array, stdout, stderr and the ledger file | Privacy canary suite (section 9.4) |
| D3 | `convert` without `--usage` produces byte-identical output to today | Pin test against the current golden output |
| D4 | `convert --usage` output with the usage spans removed is byte-identical to `convert` without it | Pin test |
| D5 | A session with no transcript, or a subagent with no transcript, shows no usage span, never a zero | Unit tests; readback shows no `llm` block for it |
| D6 | The live gate refuses a hook-log span carrying a token key, a usage span carrying a tool key, and a usage-only array | Gate tests in `test_agentscope_bridge_live.py` |
| D7 | Two clean G3 rounds in a row for each trust-boundary milestone | Findings table and round log |
| D8 | One real session imports locally, and its token totals match an independent count | Coordinator-only check (section 9.5); evidence is ids, hashes and counts in Hivemind |

---

## 2. Where the data lives

### 2.1 Sources that hold usage

| Source | Has usage? | Covers past sessions? | Content risk | Verdict |
|---|---|---|---|---|
| Hook log lines (the five events logged today) | No. [DOC] none of the eight hook events I checked carries tokens or cost | Yes | Low | Stays the span skeleton |
| Agent tool `tool_response` (`usage`, `totalTokens`, `resolvedModel`, `modelsUsed`) | Partly. [DOC] "cover only the subagent's final API request, not the whole run" | No, the hook logs only `response_chars` | Low | Not enough. Rejected |
| Status line input `cost.total_cost_usd`, `context_window.*` | Session-cumulative only. [DOC] cost is "computed client-side at list price" | No, not logged | Low | Useful only as a cross-check |
| OTel `claude_code.api_request` events (`input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_creation_tokens`, `cost_usd_micros`, `model`, `request_id`, `session.id`, `prompt.id`, `agent_id`) | Yes, complete and metadata-only [DOC] | No, telemetry must be on during the session | Low | Best source going forward, but it is the M7-B path's job |
| **Session transcripts** | Yes [ASSUMED field names] | Yes, until Claude Code's transcript cleanup removes them [ASSUMED 30 days by default] | **High**: prompts, tool inputs and outputs, file contents | The only source for sessions already run. This plan |

### 2.2 Transcript files

- Main session: `~/.claude/projects/<project-dir>/<session_id>.jsonl`. [DOC] hook examples show `transcript_path` ending in `<uuid>.jsonl`.
- Subagents: `<session_id>/subagents/agent-<agent_id>.jsonl` next to the main file. [DOC] "`agent_transcript_path` is the subagent's own transcript stored in a nested `subagents/` folder", example `.../abc123/subagents/agent-def456.jsonl`.
- Older Claude Code versions may have written subagent records into the main file marked `isSidechain: true`. [ASSUMED]
- [DOC] "The transcript file is written asynchronously and may lag the in-memory conversation." A live session's last turn can be incomplete.
- The format is not documented as stable. The docs give example paths only. [DOC: no format statement found]

### 2.3 Records and fields that carry usage

One JSON object per line. Usage is on records with `type: "assistant"`. All names below are [ASSUMED] unless marked.

| Field (JSON path) | Meaning | Used for |
|---|---|---|
| `type` | Record kind (`assistant`, `user`, `system`, `summary`, ...) | Select assistant records; find prompt boundaries |
| `sessionId` | Session UUID | Session join, and filtering copied history |
| `agentId` | Subagent id on sidechain records | Cross-check against the file name |
| `isSidechain` | True on subagent records | Keep subagent usage out of the main thread |
| `timestamp` | ISO time of the record | Derived start and end of a usage span |
| `requestId` | API request id (`req_...`) | Fallback dedupe key |
| `promptId` | Prompt UUID. **Existence unconfirmed.** [DOC] hooks and OTel events both have a prompt id; nothing says the transcript does | Exact turn join if present |
| `message.id` | API message id (`msg_...`) | Primary dedupe key |
| `message.model` | Model id | `gen_ai.request.model`; price lookup |
| `message.usage.input_tokens` | Uncached input tokens | `gen_ai.usage.input_tokens` |
| `message.usage.output_tokens` | Output tokens | `gen_ai.usage.output_tokens` |
| `message.usage.cache_read_input_tokens` | Cache-read tokens | `gen_ai.usage.cache_read.input_tokens` |
| `message.usage.cache_creation_input_tokens` | Cache-write tokens, both lifetimes | `gen_ai.usage.cache_creation.input_tokens` |
| `message.usage.cache_creation.ephemeral_5m_input_tokens`, `.ephemeral_1h_input_tokens` | Cache-write split by lifetime | Cost only (the two lifetimes have different prices) |
| `message.content[].type` | Block kind (`text`, `thinking`, `tool_use`, `tool_result`) | Find `tool_use` blocks; tell a real prompt from a tool result |
| `message.content[].id` (only where `type == "tool_use"`) | `tool_use_id` (`toolu_...`) | Exact join to hook-log tool spans |

Everything else in a record is content or irrelevant, and is never read (section 3).

### 2.4 Joins to the hook log

| Join | Keys | Kind | Notes |
|---|---|---|---|
| Transcript to session | Main file name `<session_id>.jsonl`, and each record's `sessionId` | **Exact** | A record whose `sessionId` differs from the requested session is dropped and counted. This handles history copied into a resumed or forked session file [ASSUMED behaviour] |
| Subagent transcript to `agent_id` | File name `agent-<agent_id>.jsonl`; cross-checked against `agentId` in the records when present | **Exact** | The id comes from the file name the user's directory holds, never from `agent_transcript_path` in the hook log |
| Request to tool span | `message.content[].id` of a `tool_use` block equals hook-log `tool_use_id` | **Exact** | Native id on both sides. This is the anchor for everything below |
| Request to turn, anchored | The request issued a tool call; that tool span's turn (`prompt_id`) is the request's turn | **Exact** (two exact hops) | A request whose tool calls map to two different turns is counted and left unattributed |
| Request to turn, by `promptId` | Transcript `promptId` equals hook-log `prompt_id` | **Exact, if the field exists** [ASSUMED] | M0 decides whether this join exists |
| Request to turn, by position | A request with no tool call (final text answer, thinking-only reply) sits in file order between anchored requests | **Inferred** | Rule in section 5.2: assign only when unambiguous, otherwise unattributed. Labelled |
| Request to subagent | Every assistant record in `agent-<id>.jsonl` belongs to that subagent | **Exact** | No turn-level inference needed inside a subagent file |

### 2.5 Retries, streaming duplicates, compaction and sidechains

| Case | What the transcript does [ASSUMED] | Rule |
|---|---|---|
| Streaming duplicates | One API response is written as several lines (one per content block) sharing `message.id` and `requestId`, each repeating `usage`. Early lines can hold placeholder counts | Group by `message.id` (fallback `requestId`). Per token field take the **maximum** over the group. Max is order-independent, so shuffled input gives identical output. M0 verifies max equals the final value |
| Record with neither id | Unknown | Dropped and counted (`usage_rows_no_id`). The owner's usage span gets `usage-partial`. Never summed blind, because that risks double counting |
| Failed attempts and retries | A failed attempt writes a synthetic error record (model `<synthetic>`, zero usage). A successful retry has its own `message.id` | Synthetic-model records are skipped and counted. Each successful request counts once |
| Compaction | A summary record is appended; older records stay in the file. Whether the compaction request's own usage is recorded is unknown | Records before and after the boundary are all counted once (dedupe by `message.id`). If the compaction call is not recorded, totals undercount. Documented as a known gap |
| Resume or fork | A new file may repeat earlier records, carrying the earlier `sessionId` | Filter by `sessionId`; dedupe by `message.id` across every input file |
| Sidechain records in the main file | `isSidechain: true`, with `agentId` | Attributed to that `agent_id` if present and valid; otherwise unattributed. Never added to the main thread |
| Calls the transcript never records | Title generation, small-model summaries, classifiers | Not recoverable from transcripts. **Transcript usage is a lower bound of billed usage.** Stated in the README and CONTRACT |
| Live session | The last turn may be incomplete | Same rule as today: import only closed sessions |

---

## 3. Privacy boundary

### 3.1 The boundary in one sentence

One small module, `claude_transcript_usage/reader.py`, is the only code in the repo allowed to open a transcript, and the only thing it can return is a fixed-shape row of bounded integers and pattern-checked short identifiers.

### 3.2 Allow-list (not a deny-list)

Read from a transcript record. Anything not in this table is dropped before the per-line function returns.

| Path | Type check | May leave the reader as |
|---|---|---|
| `type` | one of a fixed set of strings | not emitted; used for selection |
| `sessionId` | UUID regex | `session_id` in the sidecar |
| `agentId` | `^[A-Za-z0-9_-]{1,64}$` | `agent_id` |
| `isSidechain` | bool | not emitted; used for routing |
| `timestamp` | ISO time, parsed to integer ns | `ts_ns` |
| `requestId`, `message.id` | `^[A-Za-z0-9_-]{1,128}$` | not emitted. Hashed into `row_key` (first 16 hex of sha256) |
| `promptId` | UUID regex | `prompt_id` |
| `message.model` | `^[a-z0-9][a-z0-9.\-\[\]]{0,63}$` | `model` |
| `message.usage.<the six token fields>` | int, not bool, 0 to 10^12 | token integers |
| `message.content[].type` | fixed set | not emitted |
| `message.content[].id` where the block type is `tool_use` | the converter's safe-text check, up to 256 chars | `tool_use_ids` |

A value that fails its check is treated as absent and counted. It is never echoed.

**Must never leave the reader:** `message.content[].text`, `.thinking`, `.signature`, `.input`, `.content`, `.name`; `message.content` when it is a string; `toolUseResult`; `cwd`; `gitBranch`; `version`; `userType`; `uuid` and `parentUuid`; `summary`; attachment and snapshot records; every key not in the table; and the file path itself.

### 3.3 How content is skipped without being kept

1. The file is read in binary, one line at a time. No whole-file read.
2. Each line is decoded with `json.loads(line, object_pairs_hook=_project)`. `_project` runs on every JSON object as the decoder closes it, innermost first, and returns a dict with only allow-listed key names. A content string is therefore discarded at the moment its enclosing object is built. It is never placed in any structure that outlives the decode call.
3. Stage two picks exact paths out of the projected skeleton and applies the type checks above. A `content` value that is a string, not a list, is dropped in stage one.
4. The per-line function returns either a row tuple or `None`. Its return type holds only ints, bools and checked short strings.
5. `json.JSONDecodeError` keeps the whole document in `exc.doc`. Every exception inside the reader is caught at the per-line function and replaced by a counter increment. No exception object, message or traceback crosses the reader's boundary. The CLI prints fixed error codes only, as `claude_hook_log/cli.py` does today [REPO].

Stated plainly: the raw line bytes do sit in process memory for the duration of one line's decode. "Not held" means no reference to content survives the per-line function, and nothing derived from content appears in a return value, exception, log, counter name, file or output. A hand-written byte scanner that never decodes content was considered and is not recommended (section 10.2, Q7).

### 3.4 The sidecar is the only thing that crosses

`claude_transcript_usage extract` writes one JSON file, schema `claude-usage/1`. One row per deduplicated API request:

```
{"schema": "claude-usage/1",
 "session_id": "<uuid>",
 "price_table": "<version or null>",
 "counters": {...ints...},
 "rows": [{"row_key": "<16 hex>", "agent_id": "<id or null>", "prompt_id": "<uuid or null>",
           "seq": <int file order>, "boundary": <int prompt-boundary ordinal>, "ts_ns": <int or null>,
           "model": "<id or null>", "tool_use_ids": ["toolu_..."],
           "input": <int or null>, "output": <int or null>, "cache_read": <int or null>,
           "cache_write": <int or null>, "cache_write_5m": <int or null>, "cache_write_1h": <int or null>,
           "cost_micro_usd": <int or null>, "cost_basis": "<enum or null>"}]}
```

The sidecar is small, human-readable and greppable. A reviewer can inspect exactly what crossed the boundary. `claude_hook_log convert --usage <sidecar>` validates every key and value again (closed key set, same type checks) and refuses an unknown key. The converter still opens only hook logs and the sidecar.

### 3.5 Path handling

- `agent_transcript_path` in the hook log stays unread and uncarried. Nothing in this plan changes `claude_hook_log`'s "never carried" list.
- The user passes paths to `extract`: `--session <uuid>`, `--transcript <main.jsonl>`, optional `--subagents-dir <dir>`.
- The main file's base name must equal `<session>.jsonl`. Subagent files must match `^agent-[A-Za-z0-9_-]{1,64}\.jsonl$`. Other names are ignored and counted.
- Regular files only. A symlink, junction or other reparse point is refused (`lstat`, no following). No recursion below `--subagents-dir`.
- Caps: 256 MiB per file, 2,000 subagent files, 1 GiB total, 200,000 rows. A breach is a fixed refusal code with no partial output.
- Paths are never printed, never written to the sidecar and never put in an error. `--out` must not exist; the write is atomic (temp file, fsync, `os.replace`), as in the existing CLIs [REPO].

### 3.6 How SEC verifies it

- **Runtime markers in every content field.** A fixture generator builds synthetic transcripts in which every non-allow-listed field, at every depth, holds a unique marker naming its own path (for example `CANARY/message/content/0/input/command`). Markers also go into: unknown key *names*, a string-typed `message.content`, allow-listed fields with wrong types (`model` holding a sentence, `input_tokens` holding a string), over-long ids, a `tool_use` id with spaces, the directory name and a non-matching file name.
- The suite asserts that the substring `CANARY` is absent from: sidecar bytes, span-array bytes, CLI stdout and stderr on success and on every refusal, the text of every exception a test can force, and the ledger SQLite file after an end-to-end delivery.
- **Projection property test:** for generated records, the set of key names in the stage-one skeleton is a subset of the allow-list.
- **Pins:** the allow-list constants equal literal sets in the test file, so widening the list needs a visible test change.
- **Structure tests (AST):** `reader.py` imports only the stdlib modules it needs; has no `print`, `logging`, `traceback`, `repr` of record data or f-string over record data; `claude_hook_log` does not import `claude_transcript_usage`; no module outside `reader.py` opens a file whose name comes from a transcript or hook-log value.
- SEC's standing probe for each round: add one new content field to a copy of the fixture, with a marker, and show it does not appear anywhere.

---

## 4. Design options

| | A. `claude_hook_log` reads transcripts | B. Separate extractor, sidecar, converter merges | C. Bridge enriches at delivery | D. OTel `api_request` events only |
|---|---|---|---|---|
| What changes | `convert` follows `agent_transcript_path` and opens transcripts | New package writes a usage sidecar; `convert --usage` merges numbers | `deliver` takes transcripts or a sidecar and adds usage | Turn on telemetry; M7-B path carries `llm.call` |
| "Converter never reads transcripts" | **Broken** | Kept | Kept | Kept |
| Code that touches content | The 686-line converter | One small reader module | The 2,141-line bridge, which also holds the server token and does HTTP | None |
| What crosses the boundary is inspectable | No, it is internal state | **Yes, the sidecar file** | Only if a sidecar is used | n/a |
| Uses `agent_transcript_path` from untrusted log lines | Yes: a path from a log line decides which file is opened | No | No | No |
| Covers sessions already run | Yes | Yes | Yes | **No** |
| Works when the transcript is gone | Converter must degrade | Convert without `--usage`, as today | Same | n/a |
| Join quality | Same data | Same data | Bridge would need hook-log knowledge it does not have | Exact (`session.id`, `prompt.id`, `agent_id`) |
| Review cost | Re-opens six clean rounds on the converter | New G3 on a small module; one G3 on a narrow merge and gate change | G3 on the most sensitive module | None new |

A fifth shape, **delivering usage as its own upload**, does not work: AgentScope has no cross-import merge, so a second upload for the same session is a second run [REPO: CONTRACT §2]. Usage has to be in the same document as the spans.

### Recommendation: B

Build a separate package `observability/claude_transcript_usage/` that reads transcripts through the allow-list and writes the sidecar. Add `--usage <sidecar>` to `claude_hook_log convert`, which joins sidecar rows to its spans and emits usage as `llm.call` child spans with their own `observation.source`.

Reasons:

1. The existing guarantee stays true and stays cheap to check. SEC's current probe for `claude_hook_log` is unchanged.
2. The new trust boundary is one module with one output file. That is a small target for a G3.
3. Option A makes a log-supplied path choose which file is opened. That is the weakest link in A and it disappears in B.
4. Option C puts a content reader in the process that holds the AgentScope token and makes network calls.
5. Option D is the better source for future sessions and is already covered by M7-B. It cannot recover sessions that have already run.

Full command sequence after this plan:

```
python -m claude_transcript_usage extract --session <uuid> --transcript <main.jsonl> [--subagents-dir <dir>] [--prices <table.json>] --out <usage.json>
python -m claude_hook_log convert <day1.jsonl> [...] --session <uuid> --usage <usage.json> --out <out.json>
python -m agentscope_importer deliver <out.json> --live --producer claude-code --data-dir <dir> --server http://127.0.0.1:<port>
```

`--usage` requires `--session`, because a sidecar describes one session.

---

## 5. Span mapping

### 5.1 Which span gets which numbers

Constraints found in the repo [REPO]:

- The mapper carries model and tokens only on kind `llm`, that is on `llm.call` spans (`mapper.py` lines 219-234). Tokens on an `agent.run` span would be ignored or need a mapper change.
- Hook-log spans may not use `llm.call` or any token or model key (CONTRACT §9, bridge `LIVE_HOOK_LOG_*`).
- One snapshot must have one `observation.source`.
- There is no cost carrier. `SOURCE.capabilities.supports_cost` is false, and the bridge readback fails if `cost_micro_usd` or `cost_basis` comes back non-null (`bridge.py` line 1575).

Mapping:

| Span | Gets | Why |
|---|---|---|
| Turn `agent.run` | **Nothing directly** | Numbers on both a parent and its children would be double counted by any tree sum |
| Subagent `agent.run` | **Nothing directly** | Same |
| `tool.exec` | **Nothing** | A tool call is not an API request |
| **New: usage span `llm.call`**, one per (owner span, model) | `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_creation.input_tokens`; later the cost keys | The mapper already turns this into a canonical `llm` block and the receipt already sums it |

A usage span:

- `name`: `llm.call`. `parentSpanId`: the owner (turn span or subagent span). Absent for unattributed usage.
- `spanId`: first 16 hex of `sha256(session_id | "usage" | owner native key | model)`. Same scheme as today, new kind. The existing pre-emit collision check covers it.
- `attributes`: `agent.name=claude-code`, `agent.role` and `turn.id` copied from the owner, `session.id`, `observation.source=transcript-usage`, `observation.completeness`, and the model and token keys.
- Times: start is the earliest and end the latest member-record timestamp. Status `ok`.
- `observation.completeness` always includes `aggregated` and `derived`. It adds `usage-inferred` if any member was joined by position, `usage-partial` if any member row was dropped or had a missing field, and `parent-unmatched` for unattributed usage.

A turn's total is the sum over its subtree. A subagent's usage sits under the subagent span, which sits under its turn (or its Agent tool call), so the roll-up is by tree and nothing is counted twice.

### 5.2 Aggregation rules

1. Dedupe rows (section 2.5). The sidecar already holds one row per request.
2. Owner of a row:
   - `agent_id` set and a subagent span exists for it: that subagent span. Exact.
   - `agent_id` set and no such span: unattributed, counted (`usage_agent_unknown`).
   - Main thread, `prompt_id` present and a turn span exists for it: that turn. Exact.
   - Main thread, the row's `tool_use_ids` map to tool spans that all share one turn: that turn. Exact.
   - Main thread, no anchor: look at the nearest anchored main-thread rows before and after it **within the same prompt-boundary segment** (the sidecar's `boundary` ordinal changes at each real user prompt). If every anchored row in the segment names the same turn, use it and mark `usage-inferred`. If the segment has no anchored row, or they disagree: unattributed.
3. Group by (owner, model). Sum each token field over rows where it is present.
4. A field absent on **every** row of a group is omitted from the span (unknown). A field absent on some rows is summed over the rest and the span gets `usage-partial`.
5. Rows with no usable `model` group under a model-less usage span: tokens carried, `gen_ai.request.model` omitted, no cost.

A wrong edge is P1 (ENGINEERING_STANDARDS §7). Rule 2 never picks between two candidate turns, the same stance as SPEC §4.

### 5.3 Unattributed usage

Turns with no tool calls have no hook events, so they have no turn span. Their usage is real and must not vanish. It is emitted as root `llm.call` usage spans (no parent), one per (`prompt_id` if known, else the session; model), labelled `parent-unmatched`. The run total is then complete, and the viewer shows honestly that this usage could not be tied to a hook-log turn.

### 5.4 Token semantics

- `gen_ai.usage.input_tokens` is **uncached input only**, the same as the OTel path ([DOC] "`input_tokens` (excludes cache tokens)"). Cache-read and cache-creation tokens are separate attributes.
- The fleet receipt's `tokens_in` therefore counts uncached input only. This is already true for M7-B. It is restated in CONTRACT §9 so nobody reads `tokens_in` as "total prompt size".
- [ASSUMED, verify in M0] the mapper passes the two cache keys through as plain attributes. They are in the bridge allow-list [REPO], but I did not trace them through `mapper.py`.

### 5.5 Cost

| Topic | Decision |
|---|---|
| Unit | Integer `cost_micro_usd` (millionths of a US dollar) |
| Where computed | In `claude_transcript_usage` (`pricing.py`), per sidecar row, because only the sidecar has the 5-minute and 1-hour cache-write split. The converter only sums |
| Formula | Per row: `round_half_even(sum(tokens_bucket * price_micro_usd_per_million[bucket]) / 1_000_000)` in integer arithmetic. Span cost is the sum of its rows' costs |
| Price table source | Anthropic's public pricing page, transcribed by hand into `claude_transcript_usage/prices/<version>.json`. The builder reads the page (and loads the `claude-api` skill) at build time. **No price is taken from model memory** |
| Table contents | `version` (a date), `source_url`, `retrieved` date, and per model id: input, output, cache-read, cache-write-5m, cache-write-1h, as integer micro-USD per million tokens |
| Versioning | The table is passed explicitly with `--prices`. Its `version` is written to the sidecar and becomes part of `cost_basis` (for example `list-price-estimate:2026-12-01`). A new table is a new file, never an edit |
| Model match | Exact id, plus an explicit alias list in the table (for dated ids). No prefix or fuzzy matching |
| Unknown model | `cost_micro_usd` null, tokens still carried, counted (`models_unpriced`). A span with any unpriced row has no cost at all, and `usage-partial` |
| Missing split | If the 5m/1h split is absent, cost is null unless the table marks one lifetime as the default for that model |
| What it is not | It ignores fast-mode, long-context, batch and server-tool charges, and any discount or subscription. [DOC] Claude Code's own figure is also a client-side list-price estimate that "may differ from your actual bill". The basis string says "estimate" |
| Carrier | **Open until M0.** AgentScope stores `cost_micro_usd` and `cost_basis` per span [REPO: readback], but whether canonical 0.1 input accepts them is [ASSUMED]. Default: two new allow-listed attributes on usage spans, `fleet.cost_micro_usd` (int >= 0) and `fleet.cost_basis` (pinned enum prefix plus table version). If the canonical adapter has native fields, map to those and relax the readback check for exactly those two fields on `transcript-usage` spans |

Cost is the last build milestone and can be dropped without affecting tokens and model.

### 5.6 Unknown is not zero

- No transcript, or no usage rows for an owner: **no usage span**. Nothing is emitted with zeros.
- A token key is present only when at least one row supplied it. `0` appears only when the transcript said `0`.
- Cost is null unless every row of the span was priced.
- `convert` prints counters so the operator can tell unknown from none: `usage_rows_read`, `usage_rows_used`, `usage_rows_unattributed`, `usage_rows_inferred`, `usage_agent_unknown`, `usage_spans_written`, `owners_without_usage`, `models_unpriced`.
- Existing limitation to state in the README: the ledger's `tokens_in`/`tokens_out` columns are `NOT NULL` and show 0 for a hook-log import with no usage [REPO: `ledger.py` lines 26-27]. For this source, receipt 0 with `owners_without_usage > 0` means unknown.

### 5.7 Bridge live-gate change

- `LIVE_CLAUDE_CODE_SOURCES` gains `transcript-usage`.
- Per-source subset for `transcript-usage`: span name only `llm.call`; attribute keys only `agent.name`, `agent.role`, `session.id`, `turn.id`, `observation.source`, `observation.completeness`, `gen_ai.request.model` and the four `gen_ai.usage.*` keys above (plus the two cost keys in M4).
- The no-mixed rule becomes: one source, **or** exactly the pair `hook-log` + `transcript-usage`. In that pair every `transcript-usage` span's parent is absent or is a `hook-log` span in the same array, and at least one `hook-log` span exists. A usage-only array is refused.
- `otel-export` still mixes with nothing. Hook-log spans still cannot carry a token or model key.
- Only with `--producer claude-code`, as today. The raw-bytes pre-check (`_carries_hook_log_source`) gets a sibling for the new source.
- New completeness labels `aggregated`, `usage-inferred`, `usage-partial` are pinned in vocabulary on both sides, with the existing kind of pin test.

---

## 6. Re-import and idempotency

| Situation | Fleet ledger | AgentScope | Guidance |
|---|---|---|---|
| Same inputs, delivered twice | Same bytes, so `already_imported` on both sides | `already_imported` | Works as today. Needs `extract` and `convert` to be deterministic (pinned by shuffled-input tests) |
| Session already imported **without** usage, now delivered **with** usage | New import (different content hash). Every hook-log span is byte-identical (D4), so each records `duplicate_span`. Usage spans are new and stored. **No `span_conflict`** | A **second run** for the same session. AgentScope has no cross-import merge | Use a fresh `--data-dir` and AgentScope data directory, or accept two runs. Removing the old run depends on AgentScope features I could not check [ASSUMED] |
| Closed session re-extracted later, transcript unchanged | Identical sidecar, identical output | `already_imported` | Fine |
| Session grew between imports | Old turns' usage spans unchanged: `duplicate_span`. The last turn's usage span changed: `span_conflict`, and the ledger keeps the **older, smaller** numbers | Second run | Same rule as CONTRACT §9: import only closed sessions. The stale-number risk is added to that paragraph |
| Price table changed | Cost attributes differ: `span_conflict` on every priced usage span; first write wins | Second run | Re-pricing needs a fresh data dir. Stated in the README |
| Transcript cleaned up before import | No sidecar; `convert` without `--usage` | Run without usage | Usage stays unknown, not zero |

Design choices that follow:

- Usage is **additive**: `--usage` never changes a hook-log span's bytes. This is what keeps a with-usage re-import free of conflicts. Pinned by D4.
- Skew guard: `convert --usage` compares the sidecar's latest `ts_ns` with the session's latest hook event. If they differ by more than a set tolerance it prints the counter `usage_skew_detected: 1`. It does not refuse, because a turn with no tools legitimately extends past the last hook event.
- `convert` refuses (`usage_session_mismatch`) when the sidecar's `session_id` is not the `--session` value, and (`usage_invalid`) when the sidecar fails validation.
- Considered and not chosen: one `llm.call` span per API request. Those spans would never change once written, which is better for growth. But a long session can exceed the 10,000-span cap [REPO], and each request would need its own turn join. See Q2.

---

## 7. Milestones

All test commands run from `observability/`. "Full suite" means `python scripts/run_offline_tests.py` plus `python -m agentscope_importer verify` (expected: exit 0, 15 checks pass) [REPO: CONTRACT §7].

### M0. Facts and spec

- **Scope:** verify every [ASSUMED] item in section 10.3; write `reviews/claude-usage/SPEC.md` (rev 1), have it reviewed, resolve to rev 2, get Kyle's approval. Includes the allowed-scope file list for every later milestone, written before any build.
- **Files:** `reviews/claude-usage/SPEC.md` only.
- **Acceptance:** each assumption is marked confirmed, corrected or still open with a decided fallback. The schema probe's evidence (key names, types and counts only) is in Hivemind. No real data in the repo.
- **Gate:** Low (docs only): G1 plus one fresh spec review, then Kyle's approval. No lens round.
- **Size:** S.

### M1. Transcript reader and sidecar (the new trust boundary)

- **Scope:** `claude_transcript_usage` package: `_vocab.py` (allow-list, caps, schema id), `reader.py`, `cli.py` (`extract`), `__main__.py`, `README.md`; synthetic fixtures and the canary generator; tests. No pricing yet; `cost_*` fields are always null.
- **Files:** `observability/claude_transcript_usage/*`, `observability/tests/test_claude_transcript_usage.py`, `observability/tests/fixtures/claude_transcript_synthetic/*`, one line in `observability/README.md`'s layout list.
- **Acceptance:**
  - `python -m unittest tests.test_claude_transcript_usage -v` passes, 0 skipped.
  - Canary suite: zero `CANARY` hits in sidecar, stdout, stderr and forced exceptions.
  - Shuffled-line and shuffled-file determinism: byte-identical sidecar.
  - Streaming-duplicate fixture gives the hand-computed totals.
  - Each cap tested at exactly the cap and one over.
  - Full suite: no new failures against the known-failure list.
- **Gate:** **G3** (new trust boundary; first code that opens transcripts). Six lenses; APP runs the CLI on synthetic input.
- **Size:** M.

### M2. Converter merge

- **Scope:** `convert --usage`: sidecar validation, joins, aggregation, usage spans, counters, new vocabulary. No bridge change yet, so the output is not deliverable live until M3.
- **Files:** `observability/claude_hook_log/convert.py`, `cli.py`, `_vocab.py`, `README.md`; `observability/tests/test_claude_hook_log.py`; a synthetic sidecar fixture paired with the existing hook-log fixture.
- **Acceptance:**
  - `python -m unittest tests.test_claude_hook_log -v` passes.
  - D3 and D4 byte-identity pins pass.
  - Join tests: anchored, by `prompt_id`, inferred, ambiguous (unattributed), unknown agent, turn with no tools, subagent usage.
  - Unknown-versus-zero tests (section 5.6).
  - Span-id collision refusal still works with the new kind.
- **Gate:** reviewed together with M3 (the pair is one deliverable change).
- **Size:** M.

### M3. Bridge gate and end-to-end

- **Scope:** section 5.7; pin tests; end-to-end delivery and re-delivery; real `import_bytes` acceptance (skips cleanly without AgentScope and pydantic); CONTRACT §9 revision.
- **Files:** `observability/agentscope_importer/bridge.py`, `CONTRACT.md`, `README.md`; `observability/tests/test_agentscope_bridge_live.py`, `test_claude_hook_log_delivery.py`.
- **Acceptance:**
  - `python -m unittest tests.test_agentscope_bridge_live tests.test_claude_hook_log_delivery tests.test_agentscope_bridge tests.test_agentscope_importer -v` passes.
  - Gate refusals in D6, each with a test that fails on the parent commit.
  - End to end: first delivery receipt has `tokens_in` and `tokens_out` equal to the fixture totals; second delivery has `already_imported` true on the receipt and on every delivery.
  - With-usage after without-usage: only `duplicate_span` notes, no `span_conflict`.
  - Full suite: no new failures.
- **Gate:** **G3** over the M2 + M3 diff (trust-boundary change in the live gate; parentage rules are P1 territory). APP delivers the synthetic fixture to a loopback AgentScope with a fresh data dir.
- **Size:** M.

### M4. Cost

- **Scope:** `pricing.py`, the first price table, `--prices`, cost in the sidecar, cost on usage spans, the carrier decided in M0, CONTRACT revision (`supports_cost`, readback rule).
- **Files:** `observability/claude_transcript_usage/pricing.py`, `prices/<version>.json`, `cli.py`, `README.md`; `claude_hook_log/convert.py`, `_vocab.py`; `agentscope_importer/bridge.py`, `mapper.py` and `contract.py` only if the native carrier is chosen; `CONTRACT.md`; the matching test files.
- **Acceptance:**
  - Hand-computed cost fixtures match to the micro-dollar, including rounding at exactly half.
  - Unknown model gives null cost and carried tokens.
  - A table with a non-integer or negative price is refused.
  - Other producers' deliveries are unchanged: `tests.test_agentscope_bridge` and `tests.test_agentscope_bridge_real_exporter` pass untouched.
- **Gate:** **G2** (CON, SEC, HON) if cost travels as attributes. **G3** if the canonical document's source block or the readback rules change for other producers. HON owns "the estimate is labelled an estimate everywhere a user sees it".
- **Size:** S if attributes, M if native carrier.

### M5. Guide and real-data verification

- **Scope:** operator guide (how to find the transcript for a session, the three commands, what the labels mean, lower-bound and estimate caveats, retention); the coordinator's real-data check (section 9.5); Hivemind decision and episode records.
- **Files:** `observability/claude_transcript_usage/README.md`, `observability/claude_hook_log/README.md`, `observability/README.md`.
- **Acceptance:** D8 recorded in Hivemind as ids, hashes and counts; `git status` shows no real data; guide commands run as written on the synthetic fixture.
- **Gate:** Low: G1 plus a coordinator spot-check of the docs diff.
- **Size:** S.

---

## 8. Tool and agent usage per milestone

| Milestone | Part | Agent and effort | Tools | Size |
|---|---|---|---|---|
| M0 | Schema probe on one real transcript; AgentScope cost-carrier check | Coordinator, alone | Local shell; evidence to Hivemind (`memory_write`), names and counts only | S |
| M0 | Write SPEC rev 1 and rev 2 | Fable, high | Read-only repo tools; public docs fetch | S |
| M0 | Spec review | Fable or Sonnet, high, fresh context (not the author) | Read-only | S |
| M1 | Build reader, CLI, fixtures, tests | Sonnet, high | Hivemind `handoff_create` from the coordinator with SPEC section refs; GitKraken MCP for commits | M |
| M1 | G1 checks; packet; triage | Coordinator (reviews nothing) | Full suite; GitKraken MCP to freeze SHAs | S |
| M1 | G3 lenses CON, SEC, HON, APP, TST, ZOO | Sonnet, high (SEC and TST), or another vendor via Hivemind handoff (preferred for SEC) | Each reviewer in its own copy; targeted tests only | L (review cost dominates) |
| M2 | Build merge and joins | Sonnet, high. The join rule in 5.2 is fully decided in the SPEC first; if it is not, it goes back to Fable, high | Hivemind handoff; GitKraken MCP | M |
| M3 | Build gate change and e2e tests | Sonnet, high | Same | M |
| M3 | CONTRACT §9 text | Opus, medium | Same | S |
| M2+M3 | G3 lenses | As M1. APP uses a loopback AgentScope server with a fresh data dir | AgentScope server; `AGENTSCOPE_TOKEN` supplied by Kyle or the coordinator, never typed into a packet | L |
| M4 | Decide carrier (if M0 left it open) | Fable, high | Read-only | S |
| M4 | Build pricing | Sonnet, high; loads the `claude-api` skill and reads the public pricing page for the table | Hivemind handoff; GitKraken MCP | S to M |
| M4 | G2 lenses CON, SEC, HON | Sonnet, high, or another vendor | Targeted tests | M |
| M5 | Guide | Opus, medium | Repo docs | S |
| M5 | Real-data check | Coordinator, alone | Scratchpad outside the repo; loopback AgentScope; Hivemind for evidence | S |

Standing rules for every row:

- Git through the GitKraken MCP tools. No push or PR without Kyle.
- Work moves between agents only by Hivemind handoff, never a pasted message.
- The builder never reviews its own work; the coordinator never reviews its own build.
- Review round logs record usage as reported by the harness, or "not measured". For scale only: the last hook-log G3 round reported about 0.8 million reviewer tokens [REPO: r6 summary]. Two G3 gates here mean at least four such rounds. That is the main cost of this plan.

---

## 9. Test strategy

### 9.1 Synthetic transcript fixtures

Hand-written, made-up values, shaped per the M0-verified schema. Paired with the existing `claude_hook_log_synthetic.jsonl` so ids line up. Contents:

- a main transcript and two subagent transcripts for one session; a second session in another file;
- a response split over three lines with growing `output_tokens`;
- a tool-calling request, a text-only final answer, a thinking-only reply;
- a turn with no tool calls at all;
- two models in one turn;
- a synthetic-error record; a record with neither id; a record with a foreign `sessionId`;
- a compaction boundary with records on both sides;
- sidechain records inside the main file;
- a subagent file whose `agent_id` has no hook-log span;
- missing, null, negative, boolean, float, string and over-range token values;
- a malformed line, an empty line, a 5 MB content line, a lone surrogate in an id.

### 9.2 Contract tests

- Sidecar schema: closed key set, types, sort order, canonical bytes.
- Pins: reader allow-list equals literals; converter and bridge vocabularies equal each other; `transcript-usage` subset equals literals.
- Every emitted usage span passes the bridge's `validate_artifact`.
- Real `import_bytes` acceptance with usage spans, skipped cleanly when AgentScope or pydantic is absent.
- Other producers unchanged: Copilot and OTel Claude Code suites pass without edits.

### 9.3 Mutation targets

Each must be killed by a named test. TST lens re-checks a sample every round.

| Mutation | Killed by |
|---|---|
| Add `text` or `input` to the allow-list | Canary suite |
| Remove the string-`content` drop | Canary suite |
| Let an exception message through the CLI | Forced-exception canary test |
| `max` to `sum` in streaming dedupe | Streaming-duplicate totals |
| `max` to "last line" | Shuffled-line determinism |
| Drop the `sessionId` filter | Foreign-session fixture |
| Drop the `isSidechain` routing | Main-thread total test |
| Accept `bool` as a token count | Type tests |
| `>` to `>=` at each cap | At-cap and one-over tests |
| Pick the first turn when anchors disagree | Ambiguous-join test |
| Emit zeros for an owner with no rows | Unknown-versus-zero tests |
| Unknown model priced at 0 | Null-cost test |
| Round half up instead of half even | Half-micro fixture |
| Remove the symlink refusal | Symlink test (skipped with a reason where the OS forbids creating one) |
| Hook-log span accepted with a token key | Gate test |
| Usage-only array accepted | Gate test |
| `--usage` alters a hook-log span byte | D4 pin |

### 9.4 Privacy canary suite

Section 3.6. It runs in the normal offline suite, so G1 runs it every round. It checks sidecar, span array, stdout, stderr, exception text and the ledger file after an end-to-end delivery.

### 9.5 Real-data check (coordinator alone, never committed)

1. Pick one **closed** session. Copy its hook-log files and its transcript folder to the session scratchpad, outside the repo.
2. `extract`, `convert --usage`, `deliver --live --producer claude-code` to a loopback AgentScope with a fresh data dir.
3. Independently count the same session with a throwaway script that prints only integers (rows, token sums per model). Compare with the receipt and with the usage spans read back.
4. If Kyle has the session's `/cost` or status-line figure, compare. Expect the import to be equal or lower (lower bound).
5. Re-deliver; expect `already_imported` on both sides.
6. Grep the sidecar and span array for a few strings Kyle knows are in that session's prompts. Expect none.
7. Record ids, hashes and counts in Hivemind. Delete the scratchpad copies. Confirm `git status` is clean of data.

No reviewer and no builder subagent receives real data at any step.

---

## 10. Risks and open questions for Kyle

### 10.1 Risks

| Risk | Effect | Mitigation |
|---|---|---|
| Transcript format is undocumented and can change with any Claude Code release | Usage silently disappears or is misread | Closed allow-list with type checks fails toward "unknown", never toward wrong content. Counters make a drop visible. M0 records the Claude Code version the schema was verified against |
| The reader is a new place where content is in memory | A bug could leak content | One small module, sidecar inspection, canary suite, G3, pins on the allow-list |
| Totals undercount billed usage (side calls, maybe compaction) | A user reads the number as the bill | "Lower bound" and "estimate" wording in README, CONTRACT and the cost basis. HON lens owns it |
| Inferred turn joins | A wrong edge is P1 | Never pick between candidates; label `usage-inferred`; unattributed otherwise |
| Re-import with usage makes a second AgentScope run | Duplicate runs for sessions already imported | Fresh data dir (Q5) |
| Grown session keeps stale smaller numbers | Under-report after a re-import | "Closed sessions only", plus the skew counter |
| Review cost | Two G3 gates | M2 and M3 share one gate; M4 is G2 when cost is attribute-only |
| Cost has no carrier in the contract today | M4 may need a wider contract change | Decide in M0; M4 is separable |

### 10.2 Open questions, each with a recommended default

| # | Question | Recommended default |
|---|---|---|
| Q1 | Is reading transcripts acceptable at all, given the boundary so far has been "never"? | Yes, in a separate package under a G3, with the converter's guarantee unchanged. If no: stop here and rely on the OTel path for future sessions only |
| Q2 | One usage span per (owner, model), or one per API request? | Per (owner, model). Fewer spans, simpler joins, fits the 10,000-span cap. Revisit if per-request timing is wanted |
| Q3 | Do you want cost at all, given it is a list-price estimate and you may be on a subscription? | Yes, as M4, clearly labelled, null for unknown models. Tokens and model ship without it |
| Q4 | Usage for turns with no tool calls: unattributed root usage spans, or new turn spans built from the transcript? | Unattributed root spans. New turn spans would renumber `turn.id` ordinals and change existing span bytes |
| Q5 | Sessions already imported without usage: accept a second run, or start a fresh data dir? | Fresh data dir. It is local loopback data |
| Q6 | Should `extract` find transcripts itself from a session id (search under the Claude projects folder)? | Not in v1. Explicit paths only. Add a `--projects-root` lookup later if the manual step is annoying |
| Q7 | Is "content is discarded during decode" strong enough, or do you want a byte scanner that never decodes content strings? | Decode-time projection. A hand-written JSON scanner is security-sensitive parsing with more ways to be wrong; adopt it only if SEC raises a concrete finding |
| Q8 | Extend the job-search hook to log `UserPromptSubmit` and `Stop` (and the Agent tool's spawned id)? It would make turn joins exact and give tool-less turns a span | Separate follow-up, as SPEC §2 already proposes. Not blocking |
| Q9 | Other-vendor reviewer for SEC on M1? | Yes, by Hivemind handoff, with a same-vendor fallback if unclaimed (as happened in r6) |
| Q10 | Should the M7-B OTel path be switched on for future sessions so those get exact usage without transcripts? | Worth doing, outside this plan |
| Q11 (new in M0) | Should the transcript `cost-state` record (Claude Code's own cumulative per-model tokens and list-price `costUSD`) be read in v1? | No. Allow-list stays minimal. Can be revisited as a cross-check later |
| Q12 (new in M0) | Should workflow subagent transcripts (`subagents/workflows/<run>/` files) be read, and at what depth? | Only at the fixed depth `<subagents-dir>/workflows/<run>/agent-<id>.jsonl`. No general recursion; other names there are ignored and counted |

### 10.2a Decisions (Kyle, 2026-12-06)

- **Q1: yes.** Reading transcripts is acceptable, in the separate `claude_transcript_usage` package under a G3, with the hook-log converter's guarantee unchanged.
- **Q3: yes, cost wanted.** Kyle is on a Claude Max subscription, so the cost figure is never his bill: label it everywhere (README, CONTRACT, `cost_basis`, HON lens) as an API list-price equivalent estimate, not money spent. Null for unknown models. M4 stays separable from tokens and model.
- **Q5: yes, fresh data dir** for sessions already imported without usage.
- **Q2: accepted (recommended default).** One usage `llm.call` span per (owner span, model), not per API request.
- **Q4: accepted (recommended default).** Usage from turns with no hook-log turn span becomes unattributed ROOT `llm.call` spans, one per (`prompt_id`, model), labelled `parent-unmatched`. No new turn spans; no existing span bytes change.
- **Q6: accepted (recommended default).** `extract` takes explicit paths only (`--session`, `--transcript`, `--subagents-dir`). No search of the projects folder in v1.
- **Q7: accepted (recommended default).** Decode-time projection (`object_pairs_hook`), not a hand-written byte scanner, unless SEC raises a concrete finding.
- **Q8: accepted (recommended default).** Extending the job-search hook (`UserPromptSubmit`, `Stop`, Agent spawned id) stays a separate follow-up; not blocking.
- **Q9: accepted (recommended default).** Other-vendor SEC reviewer for M1 by Hivemind handoff, same-vendor fallback if unclaimed.
- **Q10: accepted (recommended default).** Switching on the M7-B OTel path for future sessions is worth doing, outside this plan.
- **Q11 (new in M0): accepted (recommended default).** The transcript `cost-state` record is NOT read in v1. Allow-list stays minimal. Can be revisited as a cross-check later.
- **Q12 (new in M0): accepted (recommended default).** Workflow subagent transcripts are read only at the fixed depth `<subagents-dir>/workflows/<run>/agent-<id>.jsonl` (no general recursion). Other names there are ignored and counted.

- **SPEC rev 2 approved (Kyle, 2026-12-06)** at `reviews/claude-usage/SPEC.md`, with its open items O2-O8 at their defaults and the four review r1 judgment calls confirmed. **O1:** cost is read from the span API and a labelled `convert` total, and Kyle also wants it in the AgentScope UI, as a separate AgentScope-repo task outside this plan. M1 waits for Kyle's go-ahead.

### 10.3 Assumptions and M0 results

Verified 2026-12-06 in M0 against Claude Code 2.1.309-2.1.335. Evidence: key names, types and counts only; full table in reviews/claude-usage/SPEC.md §2 and Hivemind memory mem_01M974WADWHB942MKQ.

Transcript schema (none confirmed from official documentation):

1. Assistant records carry `message.usage` with `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`. **Confirmed.** All four are `int` on every assistant record (26,185 of 26,185); other usage keys (`cache_creation`, `server_tool_use`, `speed`, `iterations`) exist and are not read.
2. `message.usage.cache_creation.ephemeral_5m_input_tokens` and `.ephemeral_1h_input_tokens` exist. **Confirmed.** Both are `int` on 26,185 of 26,185 assistant records.
3. `message.id`, `message.model`, `requestId`, `sessionId`, `timestamp`, `type` exist with these names. **Confirmed.** `message.id` is a string on all records; the 62 non-`msg_` ids are the synthetic records; `sessionId` and `timestamp` are present on every record that carries them.
4. `agentId` and `isSidechain` exist on subagent records; current versions keep subagent records only in the `subagents/` files. **Confirmed (with change).** `isSidechain` is true on every subagent-file record and `agentId` equals the file-name id (31,181 of 31,181); main files have no `agentId`. New layout: workflow subagents sit at `<uuid>/subagents/workflows/<run>/agent-<id>.jsonl` (153 files, plus 13 other names).
5. Whether a `promptId` (or similar) exists on any transcript record, and whether it equals the hook's `prompt_id`. **Confirmed (with change).** `promptId` exists only on user records (17,491 of 17,491), never on assistant records; the hook's `prompt_id` equals the `promptId` of the user record holding each tool call's `tool_result` (6 of 6). `turnPromptId` also appears on 947 main user records.
6. `tool_use` blocks sit at `message.content[]` with `type` and `id`, and that `id` equals the hook's `tool_use_id`. **Confirmed.** 15,211 `tool_use` blocks carry `id`; the child test matched 3 of 3 hook `tool_use_id` values.
7. One API response is written as several lines sharing `message.id`, and the per-field maximum equals the final usage. **Confirmed.** Max is correct and last-line is not: usage is identical on every line in 8,761 of 8,762 multi-line groups, and the one exception is a response written twice whose second copy has all-zero usage.
8. Failed attempts appear as synthetic records (model `<synthetic>`, zero usage) and add no real usage. **Confirmed.** 62 records with model `<synthetic>` have zero usage; 57 carry `isApiErrorMessage: true`. Retries also leave 78 `system` records with subtype `api_error`, with no usage.
9. Compaction appends and does not rewrite; whether the compaction request's usage is recorded. **Partly confirmed.** Compaction appends: 143 `compact_boundary` `system` records, with earlier assistant records kept in 45 of 46 files. No assistant record or `api-request` for the compaction call was found, so its usage is treated as unrecorded.
10. Resume and fork behaviour: whether earlier records are copied into a new file and which `sessionId` they carry. **Confirmed.** Copies keep the old `sessionId` (610 records in 2 main files, 221 in 1 subagent file); all 141 affected message ids also appear in another file. New record type `derived-from` (220) lists source sessions.
11. Which API calls are never written to a transcript. **Partly confirmed.** Transcripts are a lower bound: in 18 of 74 sessions, transcript output tokens are more than 10% below the `cost-state` totals. `api-request` ids (11,807) carry no usage, and title generation and compaction have no assistant record.
12. A real user prompt can be told from a tool result using `message.content[].type` alone. **Wrong.** Tool results differ from the last real prompt's `promptId` in 1,640 of 9,115 main-thread cases, so content type does not separate them; use the `promptId` change as the prompt boundary (the nearest preceding user record matches 9,102 of 9,115 tool-calling requests).
13. Model id forms seen in practice (dated ids, bracket suffixes) and whether the model regex in 3.2 fits them. **Confirmed.** `message.model` shapes are opus, sonnet, haiku, fable and `<synthetic>`; all non-synthetic ids fit the 3.2 regex. `requestedModel` carries a bracket suffix on 130 records, so use `message.model`.
14. Transcript retention period on this machine. **Confirmed.** No `cleanupPeriodDays` is set, so the default of about 30 days applies [DOC]; the oldest file is 32 days old and 9 files are 30-59 days old.

Repo and AgentScope:

15. The mapper passes `gen_ai.usage.cache_read.input_tokens` and `gen_ai.usage.cache_creation.input_tokens` through as attributes on `llm` spans. **Confirmed (with change).** The keys pass through as plain attributes (`mapper.py:183-188`), but they are not in the `llm` block (`mapper.py:219-236`), so cache tokens are not in receipt `tokens_in` / `tokens_out`.
16. AgentScope accepts `llm.call` spans with a null-free derived time range as children of `run`-kind spans, and root `llm.call` spans, in tree mode. **Confirmed.** `contracts/trace.py:127-134,293-299` has no kind-versus-parent rule, and `ingest/validate.py:92-105` makes only duplicate ids and parent cycles fatal; multiple roots are allowed. Our `CONTRACT.md:316` and `:378` still need revising in M3.
17. Whether AgentScope canonical 0.1 accepts `cost_micro_usd` and `cost_basis` on input, and what `cost_basis` values it allows. No AgentScope checkout was available to me. **Wrong as phrased.** The native carrier is `span.cost {amount_micro_usd, basis}` (`contracts/trace.py:258-263,309`), where `basis` is the closed enum `reported` / `estimated` (`trace.py:150-152`). Our `supports_cost` is false, so cost is dropped with a `capability.data_ignored` warning (`validate.py:135-137`).
18. Whether AgentScope can delete or replace a run. **Answered: no, not in the product.** There is no API or CLI delete (routers are GET/POST only; the CLI has no delete command). Only the library function `delete_run` (`store/repos/runs.py:133-184`) exists, and nothing calls it.
19. `scripts/run_offline_tests.py` picks up a new test module without edits. **Confirmed.** `run_offline_tests.py:37-50` runs `unittest discover` with the default `test*.py` pattern and no hard-coded list, so a new module is found automatically.

Confirmed from documentation, for contrast: hooks receive `session_id`, `prompt_id` and `transcript_path`; `SubagentStop` receives `agent_transcript_path`, stored under a nested `subagents/` folder; no listed hook event carries tokens or cost; the Agent tool response's `usage` covers only the final request; the transcript can lag; Claude Code's own cost figure is a client-side list-price estimate; the OTel `api_request` event carries tokens, `cost_usd_micros`, `model`, `request_id`, `session.id`, `prompt.id` and `agent_id`.
