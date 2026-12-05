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
input lines), or **field-level** (it counts a field or a span on a line that
was otherwise used).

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
- `durations_ignored` (field-level): a `duration_ms` that is not a number from 0 to 1e10 (negative, string, bool, list, dict, NaN, infinity, too big). The line stays readable and is handled as if `duration_ms` were absent: a Post starts at its Pre, or has `start-missing` with no Pre. `null` or absent is not counted.
- `inputs_not_carried` (field-level): used or conflicting lines with an `input` field (dropped).
- `null_prompt_lines` (field-level): null `prompt_id`; joins turn `turn.id="0"`.
- `parent_ambiguous`, `parent_inferred`, `parent_unmatched` (span-level, one per subagent with a Start): parent outcomes (SPEC §4). A parent is inferred only when one Agent call and one Start match each other and nothing else.
- `role_fallbacks` (span-level): subagent role reduced to `subagent`.
- `tool_name_missing` (span-level): no `tool_name` (absent, null, empty or not a string) on the Pre or the Post; `gen_ai.tool.name` omitted.
- `tool_name_unsafe` (span-level): a tool name was present but failed the safe-text check; `gen_ai.tool.name` omitted.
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
