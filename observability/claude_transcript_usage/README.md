# claude_transcript_usage: token usage from Claude Code transcripts

Reads one Claude Code session's transcript files and writes a `claude-usage/1`
sidecar: one row per model response, with token counts, a turn (prompt) id and a
few safe labels. Stdlib only. Nothing is priced in M1: `price_table`,
`cost_basis` and every `cost_micro_usd` are `null`.

Design: `reviews/claude-usage/SPEC.md` rev 2 (sections 3 to 6.1 and 11).
`reader.py` is the only code in the repo allowed to open a transcript.

## Usage

Run from `observability/`:

```
python -m claude_transcript_usage extract --session <uuid> --transcript <main.jsonl> [--subagents-dir <dir>] --out <usage.json>
```

- The transcript base name must be `<session>.jsonl` (the UUID is compared lower-cased; the extension is exact).
- `--subagents-dir` is optional. Two shapes are read: `<dir>/agent-<id>.jsonl` and `<dir>/workflows/<run>/agent-<id>.jsonl`. `<id>` and `<run>` match `[A-Za-z0-9_-]{1,64}`. Any other name, or a deeper path, is ignored and counted in `files_ignored_name`. There is no other recursion.
- `--out` must not exist. The write uses a sibling temp file and fsync, then publishes atomically without overwriting an existing destination. Unsupported publication filesystems are refused.
- The reader refuses symlinks, junctions and reparse points. If the final POSIX no-follow open fails, the reader reports `input_not_regular` when it can confirm a symlink or other nonregular entry and `input_unreadable` otherwise.
- If a supplied input path contains a symlink or junction, pass the fully resolved path.

## Exit statuses and refusals

Success prints the counters (all ints) as sorted JSON and exits 0. A refusal
prints `{"error": "<code>"}`, writes no file and exits 2, except `no_rows`
(exit 1). Bad arguments print `error: invalid arguments` (exit 2). Nothing
printed contains a path, an input value, an exception message or a traceback.

| Code | Meaning |
|---|---|
| `session_invalid` | `--session` is not a UUID. |
| `input_name_invalid` | The transcript base name is not `<session>.jsonl`. |
| `input_unreadable` | An input cannot be opened, listed or read. |
| `input_not_regular` | An input is a symlink, junction, reparse point, or the wrong kind of object. |
| `file_too_large` | A file is more than 256 MiB. |
| `too_many_files` | More than 2000 subagent files. |
| `input_too_large` | The files together are more than 1 GiB. |
| `too_many_rows` | More than 40000 rows. |
| `output_exists` | `--out` already exists (checked before any input is read). |
| `output_too_large` | The sidecar is more than 16 MiB. |
| `output_unwritable` | The temp file cannot be written or moved. |
| `internal_error` | Unexpected failure; no detail is printed. |
| `no_rows` | Zero rows were kept (exit 1). |

A line over 32 MiB is not a refusal: it is skipped and counted in `records_oversize`.
For the other caps, at the cap passes and one over refuses.

## Counters

All counters are always present, are ints, and come from fixed tables (never from
a type string in the input). `records_read` equals the sum of every other
`records_*` bucket plus the lines that were kept.

- Files: `files_read`, `files_subagent`, `files_workflow`, `files_ignored_name`.
- Lines: `records_read`, `records_bad_json`, `records_oversize`, `records_foreign_session`, `records_sidechain_in_main`, `records_agent_mismatch`.
- Skipped types: `records_skipped_{system,attachment,cost_state,api_request,api_request_blob,derived_from,ai_title,queue_operation,last_prompt,file_history,other}`. A type not in the table (or not matching `[a-z][a-z0-9_-]{0,39}`) is `other`. Types starting `file-history-` are `file_history`.
- Rows: `rows_written`, `rows_synthetic_dropped`, `rows_no_id`, `rows_field_invalid`, `group_zero_copies`.
- Turn join: `rows_prompt_tool_result`, `rows_prompt_position`, `rows_prompt_none`, `rows_prompt_conflict`, `rows_owner_conflict`.
- Cross-file: `rows_model_conflict`, `rows_speed_conflict`.

## What the reader keeps

Each line is decoded strictly as UTF-8, then parsed with a projection that keeps
only 22 allow-listed key names at every depth (a string-typed `content` is
dropped at decode time). Stage two reads exact paths only. Message text, tool
inputs, tool names, thinking and paths are never read. A response is identified
by `message.id`, falling back to `requestId`; `row_key` is the first 16 hex
characters of sha256 of the kind (`msg` or `req`), a NUL byte and the id. The raw
id is not stored. Token fields take the maximum over the lines of one response
(and over files); a missing, bool, negative, non-int or over-10^12 value is
absent (`null`), never zero.

## Edge rules

Coordinator rulings (each has a test):

1. `apiBlockIndex` is never read. A response written twice is handled by the max rule over its usage values under one `message.id`.
2. `isMeta` and `isCompactSummary` are never read. Turn boundaries come from `promptId` changes.
3. An empty or whitespace-only line is `records_bad_json` and counts in `records_read`.
4. Each line is decoded with strict `utf-8` before `json.loads`. Invalid UTF-8 is `records_bad_json`. A `\ud800` JSON escape decodes, but that string field is invalid (`rows_field_invalid`); `rows_no_id` follows if no other id remains.
5. A non-bool `isSidechain` is treated as absent: the record stays in the main file, and in a subagent file it is `records_agent_mismatch`.
6. `_vocab.py` holds its own copy of the `safe_text(value, 256)` rules used for tool-use ids. `reader.py` does not import `claude_hook_log`. A test pins the same verdict on a 40-string corpus against `claude_hook_log.convert.safe_text`.
7. A `sessionId` that is absent or not a UUID is `records_foreign_session`.
8. The long-path test builds a path over 260 characters at test time and skips, with a printed reason naming the OS limit, only where the OS cannot create one. The reader supports long Windows paths through its native handle-based traversal.

Mechanical choices where the SPEC is silent (small, listed in the done note):

- A `null` field is absent, not invalid. A wrong-typed field is invalid (`rows_field_invalid`) and treated as absent.
- The reader checks line size before decoding UTF-8 and parsing JSON. It then checks the object and record type, counts skipped types, and checks `sessionId`, `isSidechain` and, for subagent files, `agentId`, in that order.
- Timestamps need `T`, a zone (`Z` or `+hh:mm`), at most 9 fractional digits, and a date from 1970; anything else gives `ts_ns` null. The earliest valid timestamp over a group wins.
- `speed`: `standard` stays; any other string is `other`; non-string is null. Two files that disagree on model or speed give null plus `rows_model_conflict` or `rows_speed_conflict`.
- `model` must match `[a-z0-9][a-z0-9._:@+-]{0,63}`; a `[1m]` suffix appears only on `requestedModel` and sets `model_bracket`. The sidecar carries accepted model labels and matching subagent file IDs as metadata, including novel labels that meet these rules.
- Ids match `[A-Za-z0-9_-]{1,128}`; a tool-use id that fails the safe-text rules is dropped and counts once in `rows_field_invalid`.
- `<synthetic>` responses are dropped before any field or id check.
- The projection and the stage-two classifier never bind or format an exception: any `Exception` in the per-line function is `records_bad_json`.
- Duplicate JSON keys: last wins. A leading BOM is `records_bad_json`. CRLF line endings and a last line without a newline are read normally.
- A line is cut off at `MAX_LINE_BYTES` and the rest of it is skipped in 1 MiB chunks, so the next line is still read.
- A session id given in upper case is accepted and lower-cased.

## Determinism

The same input gives the same bytes on every run, whatever the file listing
order or the order of the lines inside a response group. Sidecar bytes: sorted
keys, compact separators, ASCII, one trailing newline, rows sorted by
`(ts_ns, row_key)` with null timestamps last.

## Tests

```
python -m unittest tests.test_claude_transcript_usage -v
```

Fixtures are synthetic (`tests/fixtures/claude_transcript_synthetic/`, built by
`tests/claude_transcript_fixtures.py`). `expected_sidecar.json` is the golden
output for the committed tree.

### Input path trust boundary

The reader anchors each supplied path at a validated filesystem root and opens each
component relative to its already opened parent. Directory entries are enumerated
from that directory handle; selected files are checked and read from the same pinned
object. Symbolic links and Windows reparse points in selected paths are refused.
An open handle pins an object, not its contents: another writer can still alter its
bytes during reading. The streaming limits remain enforced as bytes are read.

The reader makes a metadata-only advisory pass, followed by an independent
pass that re-enumerates and revalidates selections and reads each checked file
handle immediately. It keeps the checked main parent and subagent root open,
with transient directory and file handles. Path traversal retains checked
ancestors until their last use. Simple path depth and sequential detours do not
by themselves increase the peak. Nested returns to distinct ancestors can
require additional simultaneous directory handles. The advisory pass does not
establish file identity across passes; streaming limits also cover growth.
Resource exhaustion fails closed with `input_unreadable`. POSIX no-follow,
directory-relative open and descriptor-based enumeration support are required.
