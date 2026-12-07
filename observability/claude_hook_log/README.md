# claude_hook_log: Claude Code hook logs to fleet spans

Converts the async tool-call hook logs that Claude Code writes into the
flat fleet span array that the AgentScope importer accepts. Stdlib only.

Design: `reviews/claude-hook-log/SPEC.md`. Importer side:
`agentscope_importer/CONTRACT.md` §9.

## Usage

Run from `observability/`:

```
python -m claude_hook_log convert <in.jsonl> [<in2.jsonl> ...] [--session <uuid>] --out <out.json>
python -m agentscope_importer deliver <out.json> --live --producer claude-code --data-dir <dir> --server http://127.0.0.1:<port>
```

- Pass every date file a session touches in one call (sessions can cross midnight).
- `--session` keeps one session. `--out` must not exist yet; the write is atomic.
- Before conversion, confirm that you have exited or finished the relevant Claude Code session and check that pending async logging has settled. If unsure the session has ended, defer delivery. File dates or a quiet file alone do not signal session end. Re-importing a grown session makes a second AgentScope run. See `agentscope_importer/CONTRACT.md` §9.

## Exit statuses and refusals

Success prints the counters and `spans_written` as sorted JSON, exit 0.
A refusal prints `{"error": "<code>"}`, writes no file and exits 2,
except `no_spans` (exit 1). Bad arguments print `error: invalid arguments` (exit 2).

| Code | Meaning |
|---|---|
| `no_spans` | Zero spans kept (exit 1). |
| `input_too_large` | Inputs total more than 16 MiB. |
| `input_unreadable` | An input cannot be read. |
| `internal_error` | Unexpected failure while converting or writing; no detail is printed. |
| `output_exists` | `--out` already exists. |
| `output_too_large` | Output is more than 16 MiB. |
| `output_unwritable` | Temp file cannot be written or moved. |
| `session_invalid` | `--session` is not a UUID. |
| `span_id_collision` | Two distinct spans share a span id. |
| `too_many_spans` | More than 10,000 spans. |

## Counters

All integers, printed on success. Each counter is **line-level** (it counts
input lines), **field-level** (it counts lines that have a given field value;
it looks at every readable line of a mapped event that is in the requested
session and is not an exact duplicate, so it also counts a line that later
becomes a `conflicting_duplicates`, and it never counts an unreadable,
ignored, other-session or exact-duplicate line), or **span-level** (it counts
spans or subagents, not lines).

Line-level counters put every physical input line in exactly one bucket, blank
lines included:

```
lines_read == lines_unreadable + events_ignored + duplicate_lines
              + conflicting_duplicates + lines_other_sessions + lines_used
```

A line is tested in this order and takes the first bucket that fits:
unreadable, ignored event, other session (only with `--session`), exact
duplicate, then used or conflicting duplicate.

- `lines_read` (line-level): every physical line of every input, blank ones too.
- `lines_unreadable` (line-level): not a JSON object, a non-string `event`, non-UUID `session_id`, bad timestamp, a missing `tool_use_id` (tool events) or `agent_id` (Start and Stop), or a lone surrogate in `tool_use_id`, `prompt_id`, `agent_id`, `tool_name`, `agent_type` or `input.subagent_type`.
- `events_ignored` (line-level): string events outside the five mapped hook events.
- `lines_other_sessions` (line-level): readable, mapped lines dropped by `--session`.
- `duplicate_lines` (line-level): byte-identical lines collapsed.
- `conflicting_duplicates` (line-level): extra differing Pre, Post, Start or Stop lines for one id; the earliest is kept.
- `lines_used` (line-level): lines that fed a span, one per kept Pre, Post, Start or Stop.
- `durations_ignored` (field-level): a `duration_ms` that is not a number from 0 to 1e10 (negative, string, bool, list, dict, NaN, infinity, too big). The line stays readable and is handled as if `duration_ms` were absent: a Post starts at its Pre, or has `start-missing` with no Pre. `null` or absent is not counted. Counts Pre, Post and PostToolUseFailure lines only, and counts such a line even when it ends up as a `conflicting_duplicates`.
- `inputs_not_carried` (field-level): used or conflicting lines of any of the five events that have an `input` key, even a `null` one (dropped).
- `null_prompt_lines` (field-level): a line of any of the five events whose `prompt_id` is null, absent, empty or not a string. It counts the line even when the other line of its pair supplies the turn, and even when the line ends up as a `conflicting_duplicates`. Which turn a span gets is decided per span kind, not by "any line has a `prompt_id`": a tool span takes the Pre's `prompt_id`, else the Post's; a subagent with a Start takes only its Start's `prompt_id` (its Stop's is ignored); a subagent with no Start (a stop with no Start, or one seen only through its tools, with no Stop either) takes the turn of its earliest tool (by first timestamp, then `tool_use_id`), even if that tool's turn is null, or its Stop's `prompt_id` when it ran no tools. A span left with no turn by that rule joins `turn.id="0"`. A `parent-inferred` subagent hangs under its Agent tool call, not under a turn (its `turn.id` attribute still follows the rule above).
- `parent_ambiguous`, `parent_inferred`, `parent_unmatched` (span-level, one per subagent with a Start): parent outcomes (SPEC §4). A parent is inferred only when one Agent call and one Start match each other and nothing else.
- `role_fallbacks` (span-level): counts a `SubagentStart` whose `agent_type` is missing or unsafe, or whose composed `subagent:<type>` role exceeds 128 characters, causing fallback to `subagent`. A type of 120–128 characters can pass its own 128-character check while the composed role exceeds the cap. A typed `SubagentStop` with no Start is not counted here; it is counted under `trailing_stops`.
- `tool_name_missing` (span-level, one per tool span): neither the Pre nor the Post has a `tool_name` (absent, null, empty or not a string); `gen_ai.tool.name` omitted. A tool span whose Pre or Post has one is not counted.
- `tool_name_unsafe` (span-level, one per tool span): the tool name used (the Pre's, or the Post's when the Pre has none) failed the safe-text check; `gen_ai.tool.name` omitted.
- `tool_use_id_unsafe` (span-level): the `tool_use_id` failed the safe-text check (up to 256 characters); `gen_ai.tool.call.id` omitted. The span is still written.
- `trailing_stops` (span-level): any SubagentStop with no Start, typed or not. A typed one loses its type: its role is `subagent`.

## Privacy

Metadata only. `input`, error text, `response_chars`,
`agent_transcript_path` and `last_message_chars` are never carried.
The only `input` value read is `subagent_type`, for matching. Output and
CLI messages contain no paths, input values or tracebacks.

## Files

- `_vocab.py`: constants, pinned by tests against the bridge.
- `convert.py`: grouping, pairing, mapping, span ids, counters.
- `cli.py`: the `convert` command, refusals, atomic write.
